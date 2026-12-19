"""Hen gio dieu hoa (v0.11.0, ADR 0011).

Ba kieu, cung mot bang:
  - "once":   mot lan, vao thoi diem `at_ts` (app gui gio; dem nguoc "sau 2 gio" cung la once,
              kem `countdown_min` de hien thi lai cho dung).
  - "repeat": lap lai luc HH:MM vao cac thu trong tuan (bitmask, bit 0 = thu Hai ... bit 6 = Chu nhat).

Hanh dong (`action`) la mot phan trang thai dieu hoa: power, mode, fan, va NHIET DO tuyet doi (`temp`)
HOAC tang giam (`temp_delta`, tinh tu nhiet do du kien luc chay). Truong khong neu = giu nguyen.

Lenh hen gio la y cua nguoi dat, nen di qua Safety Layer voi nguon "schedule" (nhom THU CONG):
dai 16-30 do, van bat khi phong trong, van bao ve may nen. Bi chan vi may nen vua tat / gui qua nhanh /
node mat ket noi thi THU LAI trong 10 phut; qua 10 phut thi bao that bai. Pi tat luc den gio ma bat lai
tre qua 10 phut thi bo lan do (khong bat dieu hoa luc 3 gio chieu cho lich 6 gio sang).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import control
import safety
import settings
import store

log = logging.getLogger("schedules")

GRACE_S = 600                 # den gio ma chua chay duoc: thu lai toi da bao lau
OFFLINE_RETRY_S = 30          # node mat ket noi: bao lau thu lai mot lan
MAX_PER_ROOM = 30
TEMP_DELTA_MAX = 5
DAY_NAMES = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
RETRY_CODES = {safety.COMPRESSOR_MIN_OFF, safety.RATE_LIMIT, safety.NODE_OFFLINE}

SCHEMA = """
CREATE TABLE IF NOT EXISTS schedules (
    id            INTEGER PRIMARY KEY,
    room          TEXT NOT NULL,
    kind          TEXT NOT NULL,            -- once / repeat
    at_ts         REAL,                     -- once: thoi diem chay
    countdown_min INTEGER,                  -- once dat bang dem nguoc (chi de hien thi)
    time_hm       TEXT,                     -- repeat: "HH:MM" gio dia phuong cua Pi
    days          INTEGER,                  -- repeat: bitmask thu (bit 0 = thu Hai)
    action        TEXT NOT NULL,            -- JSON
    enabled       INTEGER NOT NULL DEFAULT 1,
    next_run_ts   REAL,                     -- lan chay sap toi (NULL = khong con)
    retry_ts      REAL,                     -- dang cho thu lai lan chay next_run_ts
    created_by    TEXT,
    created_ts    REAL NOT NULL,
    last_run_ts   REAL,
    last_status   TEXT,                     -- done / failed / missed / skipped
    last_detail   TEXT
);
CREATE INDEX IF NOT EXISTS idx_schedules_room ON schedules(room);
"""


class ScheduleError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def tz() -> ZoneInfo:
    return ZoneInfo(settings.TIMEZONE)


# ------------------------------------------------------------------ kiem tra dau vao
def normalize_action(action: dict) -> dict:
    if not isinstance(action, dict):
        raise ScheduleError("BAD_ACTION", "Hanh dong khong hop le")
    out = {}
    if (p := action.get("power")) is not None:
        if p not in ("on", "off"):
            raise ScheduleError("BAD_ACTION", "power phai la on hoac off")
        out["power"] = p
    if (m := action.get("mode")) is not None:
        if m not in safety.MODES:
            raise ScheduleError("BAD_ACTION", "Che do khong hop le")
        out["mode"] = m
    if (f := action.get("fan")) is not None:
        if f not in safety.FANS:
            raise ScheduleError("BAD_ACTION", "Toc do quat khong hop le")
        out["fan"] = f
    t, d = action.get("temp"), action.get("temp_delta")
    if t is not None and d is not None:
        raise ScheduleError("BAD_ACTION", "Chi chon dat nhiet do HOAC tang giam, khong ca hai")
    if t is not None:
        if isinstance(t, bool) or not isinstance(t, int) or not 16 <= t <= 30:
            raise ScheduleError("BAD_ACTION", "Nhiet do phai la so nguyen 16-30")
        out["temp"] = t
    if d is not None:
        if isinstance(d, bool) or not isinstance(d, int) or d == 0 or abs(d) > TEMP_DELTA_MAX:
            raise ScheduleError("BAD_ACTION", f"Tang giam 1-{TEMP_DELTA_MAX} do")
        out["temp_delta"] = d
    if not out:
        raise ScheduleError("BAD_ACTION", "Hen gio can it nhat mot thay doi")
    if out.get("power") == "off" and len(out) > 1:
        raise ScheduleError("BAD_ACTION", "Lenh tat khong kem cai dat khac")
    return out


def parse_hm(hm: str) -> tuple[int, int]:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", hm or "")
    if not m:
        raise ScheduleError("BAD_TIME", "Gio phai dang HH:MM")
    return int(m.group(1)), int(m.group(2))


def days_mask(days: list[int]) -> int:
    if not days or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in days):
        raise ScheduleError("BAD_DAYS", "Chon it nhat mot thu (0 = thu Hai ... 6 = Chu nhat)")
    mask = 0
    for d in days:
        mask |= 1 << d
    return mask


def next_repeat(time_hm: str, mask: int, after_ts: float) -> float:
    """Lan chay dau tien SAU `after_ts` cua lich lap (gio dia phuong, tinh ca doi gio mua neu co)."""
    h, m = parse_hm(time_hm)
    zone = tz()
    base = datetime.fromtimestamp(after_ts, zone)
    for add in range(8):
        day = (base + timedelta(days=add)).date()
        if mask & (1 << day.weekday()):
            cand = datetime(day.year, day.month, day.day, h, m, tzinfo=zone).timestamp()
            if cand > after_ts:
                return cand
    raise ScheduleError("BAD_DAYS", "Khong tim duoc ngay chay")


# ------------------------------------------------------------------ mo ta cho giao dien
MODE_VI = {"cool": "mát", "dry": "khô", "fan": "quạt", "auto": "tự động", "heat": "sưởi"}
FAN_VI = {"auto": "quạt tự động", "low": "quạt thấp", "mid": "quạt vừa", "high": "quạt cao"}


def describe_action(a: dict) -> str:
    if a.get("power") == "off":
        return "Tắt điều hòa"
    parts = ["Bật" if a.get("power") == "on" else "Đổi"]
    if "mode" in a:
        parts.append(f"chế độ {MODE_VI[a['mode']]}")
    if "temp" in a:
        parts.append(f"đặt {a['temp']}°")
    if "temp_delta" in a:
        parts.append(f"{'tăng' if a['temp_delta'] > 0 else 'giảm'} {abs(a['temp_delta'])}°")
    if "fan" in a:
        parts.append(FAN_VI[a["fan"]])
    if len(parts) == 1:
        return "Bật điều hòa"
    return parts[0] + " " + ", ".join(parts[1:])


def describe_when(row) -> str:
    if row["kind"] == "repeat":
        mask = row["days"]
        if mask == 0b1111111:
            days = "mỗi ngày"
        elif mask == 0b0011111:
            days = "thứ 2 đến thứ 6"
        elif mask == 0b1100000:
            days = "cuối tuần"
        else:
            days = ", ".join(DAY_NAMES[i] for i in range(7) if mask & (1 << i))
        return f"{row['time_hm']}, {days}"
    when = datetime.fromtimestamp(row["at_ts"], tz())
    text = when.strftime("%H:%M %d/%m")
    if row["countdown_min"]:
        text += f" (đếm ngược {row['countdown_min']} phút)"
    return text


def _out(row) -> dict:
    return {
        "id": row["id"], "room": row["room"], "kind": row["kind"], "at_ts": row["at_ts"],
        "countdown_min": row["countdown_min"], "time": row["time_hm"],
        "days": [i for i in range(7) if (row["days"] or 0) & (1 << i)],
        "action": json.loads(row["action"]), "enabled": bool(row["enabled"]),
        "next_run_ts": row["next_run_ts"] if row["enabled"] else None,
        "waiting_retry": row["retry_ts"] is not None,
        "created_by": row["created_by"], "last_run_ts": row["last_run_ts"],
        "last_status": row["last_status"], "last_detail": row["last_detail"],
        "summary": describe_action(json.loads(row["action"])), "when": describe_when(row),
    }


def _row(conn, sid: int):
    cur = conn.execute("SELECT * FROM schedules WHERE id=?", (sid,))
    cur.row_factory = sqlite3.Row
    return cur.fetchone()


# ------------------------------------------------------------------ CRUD
def list_room(conn: sqlite3.Connection, room: str) -> list[dict]:
    cur = conn.execute("SELECT * FROM schedules WHERE room=? ORDER BY enabled DESC, next_run_ts IS NULL, "
                       "next_run_ts, id", (room,))
    cur.row_factory = sqlite3.Row
    return [_out(r) for r in cur.fetchall()]


def get(conn: sqlite3.Connection, sid: int) -> dict:
    row = _row(conn, sid)
    if row is None:
        raise ScheduleError("SCHEDULE_NOT_FOUND", "Khong co hen gio nay")
    return _out(row)


def create(conn: sqlite3.Connection, room: str, *, kind: str, action: dict, now: float, by: str | None,
           at_ts: float | None = None, in_minutes: int | None = None, time_hm: str | None = None,
           days: list[int] | None = None) -> dict:
    action = normalize_action(action)
    n = conn.execute("SELECT COUNT(*) FROM schedules WHERE room=? AND enabled=1", (room,)).fetchone()[0]
    if n >= MAX_PER_ROOM:
        raise ScheduleError("TOO_MANY", f"Moi phong toi da {MAX_PER_ROOM} hen gio dang bat")
    countdown = None
    mask = None
    if kind == "once":
        if (at_ts is None) == (in_minutes is None):
            raise ScheduleError("BAD_TIME", "Hen mot lan can 'at' HOAC 'in_minutes'")
        if in_minutes is not None:
            if not 1 <= in_minutes <= 24 * 60:
                raise ScheduleError("BAD_TIME", "Dem nguoc 1 phut den 24 gio")
            at_ts = now + in_minutes * 60
            countdown = in_minutes
        if at_ts <= now:
            raise ScheduleError("BAD_TIME", "Thoi diem da qua")
        if at_ts > now + 30 * 86400:
            raise ScheduleError("BAD_TIME", "Chi hen trong vong 30 ngay")
        next_run = at_ts
    elif kind == "repeat":
        parse_hm(time_hm)
        mask = days_mask(days or [])
        next_run = next_repeat(time_hm, mask, now)
    else:
        raise ScheduleError("BAD_KIND", "Kieu hen gio la once hoac repeat")
    cur = conn.execute(
        "INSERT INTO schedules(room, kind, at_ts, countdown_min, time_hm, days, action, enabled, next_run_ts, "
        "created_by, created_ts) VALUES (?,?,?,?,?,?,?,1,?,?,?)",
        (room, kind, at_ts if kind == "once" else None, countdown, time_hm if kind == "repeat" else None,
         mask, json.dumps(action), next_run, by, now))
    conn.commit()
    return get(conn, cur.lastrowid)


def set_enabled(conn: sqlite3.Connection, sid: int, enabled: bool, now: float) -> dict:
    row = _row(conn, sid)
    if row is None:
        raise ScheduleError("SCHEDULE_NOT_FOUND", "Khong co hen gio nay")
    if enabled:
        if row["kind"] == "repeat":
            nxt = next_repeat(row["time_hm"], row["days"], now)
        elif row["at_ts"] > now:
            nxt = row["at_ts"]
        else:
            raise ScheduleError("BAD_TIME", "Hen mot lan da qua gio; tao hen gio moi")
        conn.execute("UPDATE schedules SET enabled=1, next_run_ts=?, retry_ts=NULL WHERE id=?", (nxt, sid))
    else:
        conn.execute("UPDATE schedules SET enabled=0, retry_ts=NULL WHERE id=?", (sid,))
    conn.commit()
    return get(conn, sid)


def delete(conn: sqlite3.Connection, sid: int) -> None:
    get(conn, sid)
    conn.execute("DELETE FROM schedules WHERE id=?", (sid,))
    conn.commit()


# ------------------------------------------------------------------ chay
def _finish(conn, row, now: float, status: str, detail: str) -> None:
    """Ghi ket qua lan chay va chuyen sang lan sau (lap) hoac tat (mot lan)."""
    if row["kind"] == "repeat":
        nxt = next_repeat(row["time_hm"], row["days"], max(now, row["next_run_ts"]))
        conn.execute("UPDATE schedules SET next_run_ts=?, retry_ts=NULL, last_run_ts=?, last_status=?, "
                     "last_detail=? WHERE id=?", (nxt, now, status, detail, row["id"]))
    else:
        conn.execute("UPDATE schedules SET enabled=0, next_run_ts=NULL, retry_ts=NULL, last_run_ts=?, "
                     "last_status=?, last_detail=? WHERE id=?", (now, status, detail, row["id"]))
    conn.commit()
    log.info("[%s] hen gio #%d (%s): %s - %s", row["room"], row["id"], describe_action(json.loads(row["action"])),
             status, detail)


def _target(conn, room: str, action: dict, policy: safety.Policy) -> tuple[dict | None, str | None]:
    """Doi hanh dong thanh tham so lenh. (None, ly do) neu khong can/khong the gui."""
    view = store.load_room_view(conn, room)
    ac = view.ac
    if "power" not in action and (ac is None or ac.power == "off"):
        return None, "Điều hòa đang tắt nên không đổi cài đặt"
    args = {k: action[k] for k in ("power", "mode", "fan") if k in action}
    if "temp" in action:
        args["temp"] = action["temp"]
    if "temp_delta" in action:
        base = ac.temp if ac else policy.default_temp
        args["temp"] = max(policy.temp_min, min(policy.temp_max, base + action["temp_delta"]))
    return args, None


def run_due(service: control.CommandService, conn: sqlite3.Connection, now: float) -> int:
    """Chay cac hen gio den han. Tra ve so lan da xu ly (de test)."""
    cur = conn.execute("SELECT * FROM schedules WHERE enabled=1 AND next_run_ts IS NOT NULL AND "
                       "COALESCE(retry_ts, next_run_ts) <= ? ORDER BY next_run_ts", (now,))
    cur.row_factory = sqlite3.Row
    handled = 0
    for row in cur.fetchall():
        handled += 1
        late = now - row["next_run_ts"]
        if late > GRACE_S:
            detail = ("Không chạy được trong 10 phút: " + (row["last_detail"] or "")) if row["retry_ts"] \
                else "Pi không chạy lúc đến giờ nên bỏ qua"
            _finish(conn, row, now, "failed" if row["retry_ts"] else "missed", detail)
            store.log_decision(conn, now, row["room"], "schedule", None, safety.REJECT,
                               "SCHEDULE_FAILED" if row["retry_ts"] else "SCHEDULE_MISSED", detail,
                               json.loads(row["action"]))
            continue
        action = json.loads(row["action"])
        args, why_not = _target(conn, row["room"], action, service.policy)
        if args is None:
            _finish(conn, row, now, "skipped", why_not)
            continue
        out = service.submit(row["room"], "schedule", **args)
        if out.status == control.EXECUTED:
            _finish(conn, row, now, "done", "Đã gửi lệnh tới điều hòa")
            continue
        if out.status == control.SKIPPED:
            _finish(conn, row, now, "skipped", "Điều hòa đã ở đúng trạng thái")
            continue
        code = out.decision.code
        retryable = out.status in (control.UNAVAILABLE, control.TIMEOUT) or code in RETRY_CODES
        detail = out.decision.message if out.status == control.REJECTED else out.status
        if retryable:
            wait = out.decision.retry_after_s or OFFLINE_RETRY_S
            retry = now + max(2, min(wait + 1, OFFLINE_RETRY_S * 4))
            conn.execute("UPDATE schedules SET retry_ts=?, last_detail=? WHERE id=?", (retry, detail, row["id"]))
            conn.commit()
            log.info("[%s] hen gio #%d bi chan (%s), thu lai sau %.0f s", row["room"], row["id"], code, retry - now)
        else:
            _finish(conn, row, now, "failed", detail)
    return handled


def run_loop(service, connect, stop: threading.Event, interval_s: float = 5.0, clock=time.time) -> None:
    log.info("Bo hen gio chay (kiem tra moi %.0f s, mui gio %s)", interval_s, settings.TIMEZONE)
    while not stop.wait(interval_s):
        conn = connect()
        try:
            run_due(service, conn, clock())
        except Exception:
            log.exception("Loi trong bo hen gio")
        finally:
            conn.close()
