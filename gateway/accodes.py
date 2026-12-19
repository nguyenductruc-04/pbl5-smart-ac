"""
Bang ma dieu hoa da hoc (v0.11.0, ADR 0013).

Dung cho dieu hoa ma khong giao thuc nao trong thu vien khop (vd. mot so may Casper).
Quan tri vien hoc lan luot tung trang thai tu remote goc (Tat, Mat 16..30 do, ...); moi trang thai
la mot khung tho. Khi bat "dung ma da hoc", lenh van di qua Safety Layer nhu binh thuong, chi khac
o buoc cuoi: gateway phat lai khung da hoc thay vi de node tu ma hoa theo giao thuc.

Khoa cua mot trang thai: "off" khi tat, con lai "<mode>-<temp>-<fan>" (vd. "cool-26-auto").
Tra cuu: dung khoa; neu chua hoc dung muc quat thi dung muc quat "auto" cung che do va nhiet do.
"""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS ac_codes (
    room     TEXT NOT NULL,
    key      TEXT NOT NULL,
    code     TEXT NOT NULL,        -- JSON {"type":"raw","freq":38,"raw":[...]}
    ts       REAL NOT NULL,
    by_user  TEXT,
    PRIMARY KEY (room, key)
);
CREATE TABLE IF NOT EXISTS ac_codes_mode (
    room     TEXT PRIMARY KEY,
    enabled  INTEGER NOT NULL DEFAULT 0
);
"""

MODES = ("cool", "dry", "fan", "auto", "heat")
FANS = ("auto", "low", "mid", "high")
MAX_CODES = 300


class CodeError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def key_of(power: str, mode: str | None = None, temp: int | None = None, fan: str | None = None) -> str:
    if power == "off":
        return "off"
    if mode not in MODES:
        raise CodeError("BAD_STATE", "Che do khong hop le")
    if not isinstance(temp, int) or not 16 <= temp <= 30:
        raise CodeError("BAD_STATE", "Nhiet do phai trong khoang 16-30")
    if fan not in FANS:
        raise CodeError("BAD_STATE", "Toc do quat khong hop le")
    return f"{mode}-{temp}-{fan}"


def save(conn: sqlite3.Connection, room: str, key: str, code: dict, ts: float, by: str | None) -> None:
    if not isinstance(code, dict) or code.get("type") not in ("raw", "proto"):
        raise CodeError("BAD_CODE", "Ma hoc duoc khong hop le", 502)
    n = conn.execute("SELECT COUNT(*) FROM ac_codes WHERE room=? AND key<>?", (room, key)).fetchone()[0]
    if n >= MAX_CODES:
        raise CodeError("TOO_MANY", "Da hoc toi da so trang thai", 409)
    conn.execute(
        "INSERT INTO ac_codes(room, key, code, ts, by_user) VALUES (?,?,?,?,?)"
        " ON CONFLICT(room, key) DO UPDATE SET code=excluded.code, ts=excluded.ts, by_user=excluded.by_user",
        (room, key, json.dumps(code), ts, by),
    )
    conn.commit()


def learned_keys(conn: sqlite3.Connection, room: str) -> list[str]:
    return [r[0] for r in conn.execute("SELECT key FROM ac_codes WHERE room=? ORDER BY key", (room,))]


def delete(conn: sqlite3.Connection, room: str, key: str | None = None) -> int:
    if key is None:
        cur = conn.execute("DELETE FROM ac_codes WHERE room=?", (room,))
        conn.execute("DELETE FROM ac_codes_mode WHERE room=?", (room,))
    else:
        cur = conn.execute("DELETE FROM ac_codes WHERE room=? AND key=?", (room, key))
    conn.commit()
    return cur.rowcount


def enabled(conn: sqlite3.Connection, room: str) -> bool:
    row = conn.execute("SELECT enabled FROM ac_codes_mode WHERE room=?", (room,)).fetchone()
    return bool(row and row[0])


def set_enabled(conn: sqlite3.Connection, room: str, on: bool) -> None:
    if on and not learned_keys(conn, room):
        raise CodeError("NO_CODES", "Chua hoc trang thai nao", 409)
    conn.execute("INSERT INTO ac_codes_mode(room, enabled) VALUES (?,?)"
                 " ON CONFLICT(room) DO UPDATE SET enabled=excluded.enabled", (room, int(on)))
    conn.commit()


def lookup(conn: sqlite3.Connection, room: str, state) -> dict | None:
    """Khung da hoc cho trang thai `state` (safety.AcState), hoac None neu chua hoc."""
    keys = ["off"] if state.power == "off" else [f"{state.mode}-{state.temp}-{state.fan}",
                                                 f"{state.mode}-{state.temp}-auto"]
    for k in keys:
        row = conn.execute("SELECT code FROM ac_codes WHERE room=? AND key=?", (room, k)).fetchone()
        if row:
            return json.loads(row[0])
    return None


def copy(conn: sqlite3.Connection, src: str, dst: str) -> int:
    """Chep bang ma va che do dung bang ma tu phong `src` sang `dst` (ghi de bang ma cua `dst`)."""
    conn.execute("DELETE FROM ac_codes WHERE room=?", (dst,))
    conn.execute("INSERT INTO ac_codes(room, key, code, ts, by_user) SELECT ?, key, code, ts, by_user"
                 " FROM ac_codes WHERE room=?", (dst, src))
    conn.execute("INSERT INTO ac_codes_mode(room, enabled) VALUES (?, ?)"
                 " ON CONFLICT(room) DO UPDATE SET enabled=excluded.enabled", (dst, int(enabled(conn, src))))
    conn.commit()
    return len(learned_keys(conn, dst))


def describe(state) -> str:
    if state.power == "off":
        return "Tat"
    names = {"cool": "Mat", "dry": "Kho", "fan": "Quat", "auto": "Tu dong", "heat": "Suoi"}
    return f"{names.get(state.mode, state.mode)} {state.temp} do, quat {state.fan}"
