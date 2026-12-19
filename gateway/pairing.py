"""
Ghep node moi khong can cau hinh tren Pi (v0.11.0, ADR 0012).

Luong:
1. Node moi (config.h co ROOM_ID "") dang nhap broker bang tai khoan chung `pair`,
   client_id = pair-<6 so cuoi MAC>, gui pair/<client_id>/hello moi 10 s.
2. Gateway nghe pair/+/hello, giu danh sach node cho ghep trong bo nho (het han sau 60 s im lang).
3. Quan tri vien bam "Them" trong app -> gateway chon ten phong (node da tung ghep thi giu phong cu,
   khong thi roomNN tiep theo), tao mat khau ngau nhien, them tai khoan MQTT (mosquitto_passwd qua sudo),
   khoi dong lai Mosquitto (cac client tu noi lai sau vai giay), roi gui pair/<client_id>/assign =
   {room, user, pass}. Ban tin KHONG retained (co mat khau); node chao lai thi gui lai, toi khi node
   dang nhap bang tai khoan moi va thoi chao (toi da 10 phut).
4. Node luu vao NVS, khoi dong lai va dang nhap bang tai khoan rieng cua phong (ACL %u nhu cu).
"""
import json
import logging
import re
import secrets
import sqlite3
import subprocess
import threading
import time

import settings

log = logging.getLogger("pairing")

SCHEMA = """
CREATE TABLE IF NOT EXISTS paired_nodes (
    node       TEXT PRIMARY KEY,          -- pair-a1b2c3
    room       TEXT NOT NULL UNIQUE,
    mac        TEXT,
    created_by TEXT,
    created_ts REAL NOT NULL,
    updated_ts REAL NOT NULL
);
"""

NODE_RE = re.compile(r"^pair-[0-9a-f]{6}$")
ROOM_RE = re.compile(r"^room\d{2,3}$")
PENDING_TTL_S = 60
ASSIGN_TTL_S = 600


class PairError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# ------------------------------------------------------------------ tai khoan broker
def _run(args: list[str]) -> None:
    res = subprocess.run(args, capture_output=True, text=True, timeout=15)
    if res.returncode != 0:
        raise PairError("BROKER_ERROR", (res.stderr or res.stdout or "loi khong ro").strip()[:200], 500)


def broker_add_user(user: str, password: str) -> None:
    """Them / doi mat khau tai khoan MQTT roi khoi dong lai Mosquitto.
    Can mot file sudoers (SETUP.vi.md Buoc 17) de user chay gateway goi duoc 2 lenh nay.
    Dung restart (khong reload): khi reload, broker doc lai file mat khau bang user mosquitto,
    con file do mosquitto_passwd (root) ghi ra co the khong doc duoc -> moi tai khoan dang nhap that bai."""
    _run(["sudo", "-n", "/usr/bin/mosquitto_passwd", "-b", settings.MOSQUITTO_PASSWD_FILE, user, password])
    _run(["sudo", "-n", "/usr/bin/systemctl", "restart", "mosquitto"])


# ------------------------------------------------------------------ node cho ghep
class Pending:
    """Danh sach node dang xin ghep (trong bo nho: Pi khoi dong lai thi node tu chao lai sau 10 s)."""

    def __init__(self, clock=time.time):
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}
        self._assigned: dict[str, tuple[dict, float]] = {}   # node -> (ban tin assign, luc duyet)
        self.clock = clock

    def hello(self, node: str, text: str) -> dict | None:
        """Ghi nhan loi chao. Tra ve ban tin assign can gui lai neu node da duoc duyet ma chua nhan."""
        if not NODE_RE.match(node):
            return None
        with self._lock:
            got = self._assigned.get(node)
            if got and self.clock() - got[1] <= ASSIGN_TTL_S:
                return got[0]
            self._assigned.pop(node, None)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        mac = data.get("mac") if isinstance(data.get("mac"), str) else None
        fw = data.get("fw") if isinstance(data.get("fw"), str) else None
        with self._lock:
            first = node not in self._items
            self._items[node] = {"node": node, "mac": (mac or "")[:17], "fw": (fw or "")[:16],
                                 "ts": self.clock()}
        if first:
            log.info("Node moi xin ghep: %s (MAC %s, firmware %s)", node, mac, fw)
        return None

    def list(self) -> list[dict]:
        now = self.clock()
        with self._lock:
            for k in [k for k, v in self._items.items() if now - v["ts"] > PENDING_TTL_S]:
                del self._items[k]
            return [{**v, "age_s": round(now - v["ts"])} for v in sorted(self._items.values(), key=lambda v: v["node"])]

    def get(self, node: str) -> dict | None:
        return next((v for v in self.list() if v["node"] == node), None)

    def assigned(self, node: str, payload: dict) -> None:
        with self._lock:
            self._items.pop(node, None)
            self._assigned[node] = (payload, self.clock())


# ------------------------------------------------------------------ chon ten phong
def _used_rooms(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT room FROM node_status UNION SELECT room FROM telemetry UNION SELECT room FROM paired_nodes"
    ).fetchall()
    return {r[0] for r in rows}


def choose_room(conn: sqlite3.Connection, node: str) -> str:
    row = conn.execute("SELECT room FROM paired_nodes WHERE node=?", (node,)).fetchone()
    if row:                                   # node da tung ghep (vd. vua giu BOOT de ghep lai): giu phong cu
        return row[0]
    used = _used_rooms(conn)
    for i in range(1, 1000):
        room = f"room{i:02d}"
        if room not in used:
            return room
    raise PairError("TOO_MANY", "Het ten phong", 409)


def approve(conn: sqlite3.Connection, pending: Pending, gateway, node: str, by: str,
            add_user=broker_add_user, now: float | None = None) -> dict:
    item = pending.get(node)
    if item is None:
        raise PairError("NODE_NOT_FOUND", "Node khong con xin ghep (da tat nguon hoac da ghep xong)", 404)
    if not gateway.is_connected():
        raise PairError("BROKER_OFFLINE", "Gateway dang mat ket noi broker", 503)
    room = choose_room(conn, node)
    password = secrets.token_urlsafe(18)
    add_user(room, password)                  # loi -> PairError, chua doi gi trong DB
    now = time.time() if now is None else now
    conn.execute(
        "INSERT INTO paired_nodes(node, room, mac, created_by, created_ts, updated_ts) VALUES (?,?,?,?,?,?)"
        " ON CONFLICT(node) DO UPDATE SET mac=excluded.mac, updated_ts=excluded.updated_ts",
        (node, room, item["mac"], by, now, now),
    )
    conn.commit()
    payload = {"room": room, "user": room, "pass": password}
    pending.assigned(node, payload)
    gateway.publish_pair_assign(node, payload)   # broker vua khoi dong lai: co the mat, node chao lai thi gui lai
    log.warning("Da ghep %s -> %s (boi %s)", node, room, by)
    return {"node": node, "room": room}
