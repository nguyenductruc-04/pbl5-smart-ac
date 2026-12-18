"""Hoc lenh remote cua thiet bi khac va phat lai (v0.11.0, ADR 0010).

TV, quat, loa... cung dung hong ngoai. Node nghe mot lan bam nut tren remote goc va gui ve:
  - lenh giai ma duoc theo giao thuc pho bien (NEC, SONY, RC5, SAMSUNG...):
        {"type": "proto", "protocol": "NEC", "value": "0x20DF10EF", "bits": 32}
  - hoac chuoi xung tho (micro giay) neu khong giai ma duoc:
        {"type": "raw", "freq": 38, "raw": [9000, 4500, 560, ...]}
Pi luu lenh theo phong; bam nut tren app -> node phat lai dung lenh do.

Khac dieu hoa: KHONG co Safety Layer va KHONG biet thiet bi da nhan lenh hay chua (hong ngoai mot chieu,
khong co cam bien nao cho biet TV da bat). Giao dien chi noi "da phat lenh". Lenh cua remote DIEU HOA bi
tu choi o buoc hoc: dieu hoa phai di qua man hinh dieu hoa va Safety Layer.
"""
from __future__ import annotations

import json
import re
import sqlite3

KINDS = ("tv", "fan", "speaker", "light", "box", "projector", "other")
MAX_REMOTES_PER_ROOM = 30
MAX_BUTTONS_PER_REMOTE = 60
RAW_MIN, RAW_MAX = 6, 600            # so xung (mark + space)
PROTO_RE = re.compile(r"^[A-Z0-9_]{2,32}$")
HEX_RE = re.compile(r"^0x[0-9A-Fa-f]{1,16}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS remotes (
    id          INTEGER PRIMARY KEY,
    room        TEXT NOT NULL,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'other',
    created_ts  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS remote_buttons (
    id           INTEGER PRIMARY KEY,
    remote_id    INTEGER NOT NULL,
    name         TEXT NOT NULL,
    code         TEXT NOT NULL,        -- JSON, xem docstring
    created_ts   REAL NOT NULL,
    created_by   TEXT,
    last_sent_ts REAL
);
CREATE INDEX IF NOT EXISTS idx_remote_buttons ON remote_buttons(remote_id);
"""


class RemoteError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# ------------------------------------------------------------------ lenh IR
def normalize_code(code: object) -> dict:
    """Kiem tra lenh node gui ve (hoac lay tu DB). Tra ve ban da chuan hoa, sai -> RemoteError."""
    if not isinstance(code, dict):
        raise RemoteError("BAD_CODE", "Lenh IR khong hop le")
    kind = code.get("type")
    if kind == "proto":
        proto, value, bits = code.get("protocol"), code.get("value"), code.get("bits")
        if not isinstance(proto, str) or not PROTO_RE.match(proto) or proto == "UNKNOWN":
            raise RemoteError("BAD_CODE", "Ten giao thuc khong hop le")
        if not isinstance(value, str) or not HEX_RE.match(value):
            raise RemoteError("BAD_CODE", "Gia tri lenh khong hop le")
        if isinstance(bits, bool) or not isinstance(bits, int) or not 1 <= bits <= 64:
            raise RemoteError("BAD_CODE", "So bit khong hop le")
        return {"type": "proto", "protocol": proto, "value": "0x" + value[2:].upper(), "bits": bits}
    if kind == "raw":
        raw, freq = code.get("raw"), code.get("freq", 38)
        if not isinstance(raw, list) or not RAW_MIN <= len(raw) <= RAW_MAX:
            raise RemoteError("BAD_CODE", "Chuoi xung qua ngan hoac qua dai")
        if any(isinstance(x, bool) or not isinstance(x, int) or not 1 <= x <= 65535 for x in raw):
            raise RemoteError("BAD_CODE", "Do dai xung khong hop le")
        if isinstance(freq, bool) or not isinstance(freq, int) or not 30 <= freq <= 60:
            raise RemoteError("BAD_CODE", "Tan so song mang khong hop le")
        return {"type": "raw", "freq": freq, "raw": raw}
    raise RemoteError("BAD_CODE", "Lenh IR khong hop le")


def describe(code: dict) -> str:
    """Mo ta ngan cho giao dien: 'NEC 32 bit' hoac 'tin hieu tho, 67 xung'."""
    if code["type"] == "proto":
        return f"{code['protocol']} {code['bits']} bit"
    return f"tín hiệu thô, {len(code['raw'])} xung"


# ------------------------------------------------------------------ thiet bi va nut
def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 1 <= len(name) <= 40:
        raise RemoteError("BAD_NAME", "Ten can 1-40 ky tu")
    return name


def _button_out(row) -> dict:
    code = json.loads(row["code"])
    return {"id": row["id"], "name": row["name"], "kind": code["type"], "detail": describe(code),
            "created_ts": row["created_ts"], "created_by": row["created_by"], "last_sent_ts": row["last_sent_ts"]}


def _remote_out(conn: sqlite3.Connection, row) -> dict:
    buttons = _rows(conn, "SELECT * FROM remote_buttons WHERE remote_id=? ORDER BY id", (row["id"],))
    return {"id": row["id"], "room": row["room"], "name": row["name"], "kind": row["kind"],
            "buttons": [_button_out(b) for b in buttons]}


def _row(conn: sqlite3.Connection, sql: str, args: tuple):
    cur = conn.execute(sql, args)
    cur.row_factory = sqlite3.Row
    return cur.fetchone()


def _rows(conn: sqlite3.Connection, sql: str, args: tuple):
    cur = conn.execute(sql, args)
    cur.row_factory = sqlite3.Row
    return cur.fetchall()


def list_remotes(conn: sqlite3.Connection, room: str) -> list[dict]:
    return [_remote_out(conn, r) for r in _rows(conn, "SELECT * FROM remotes WHERE room=? ORDER BY id", (room,))]


def get_remote(conn: sqlite3.Connection, remote_id: int) -> dict:
    row = _row(conn, "SELECT * FROM remotes WHERE id=?", (remote_id,))
    if row is None:
        raise RemoteError("REMOTE_NOT_FOUND", "Khong co thiet bi nay")
    return _remote_out(conn, row)


def create_remote(conn: sqlite3.Connection, room: str, name: str, kind: str, now: float) -> dict:
    name = _clean_name(name)
    if kind not in KINDS:
        raise RemoteError("BAD_KIND", "Loai thiet bi khong hop le")
    n = conn.execute("SELECT COUNT(*) FROM remotes WHERE room=?", (room,)).fetchone()[0]
    if n >= MAX_REMOTES_PER_ROOM:
        raise RemoteError("TOO_MANY", f"Moi phong toi da {MAX_REMOTES_PER_ROOM} thiet bi")
    cur = conn.execute("INSERT INTO remotes(room, name, kind, created_ts) VALUES (?,?,?,?)", (room, name, kind, now))
    conn.commit()
    return get_remote(conn, cur.lastrowid)


def update_remote(conn: sqlite3.Connection, remote_id: int, name: str | None, kind: str | None) -> dict:
    get_remote(conn, remote_id)
    if name is not None:
        conn.execute("UPDATE remotes SET name=? WHERE id=?", (_clean_name(name), remote_id))
    if kind is not None:
        if kind not in KINDS:
            raise RemoteError("BAD_KIND", "Loai thiet bi khong hop le")
        conn.execute("UPDATE remotes SET kind=? WHERE id=?", (kind, remote_id))
    conn.commit()
    return get_remote(conn, remote_id)


def delete_remote(conn: sqlite3.Connection, remote_id: int) -> None:
    get_remote(conn, remote_id)
    conn.execute("DELETE FROM remote_buttons WHERE remote_id=?", (remote_id,))
    conn.execute("DELETE FROM remotes WHERE id=?", (remote_id,))
    conn.commit()


def add_button(conn: sqlite3.Connection, remote_id: int, name: str, code: dict, now: float, by: str | None) -> dict:
    name = _clean_name(name)
    code = normalize_code(code)
    get_remote(conn, remote_id)
    n = conn.execute("SELECT COUNT(*) FROM remote_buttons WHERE remote_id=?", (remote_id,)).fetchone()[0]
    if n >= MAX_BUTTONS_PER_REMOTE:
        raise RemoteError("TOO_MANY", f"Moi thiet bi toi da {MAX_BUTTONS_PER_REMOTE} nut")
    cur = conn.execute("INSERT INTO remote_buttons(remote_id, name, code, created_ts, created_by) VALUES (?,?,?,?,?)",
                       (remote_id, name, json.dumps(code), now, by))
    conn.commit()
    return _button_out(_row(conn, "SELECT * FROM remote_buttons WHERE id=?", (cur.lastrowid,)))


def button(conn: sqlite3.Connection, button_id: int) -> tuple[dict, str, dict]:
    """(nut, phong, lenh IR) - RemoteError neu khong co."""
    row = _row(conn, "SELECT b.*, r.room FROM remote_buttons b JOIN remotes r ON r.id=b.remote_id WHERE b.id=?",
               (button_id,))
    if row is None:
        raise RemoteError("BUTTON_NOT_FOUND", "Khong co nut nay")
    return _button_out(row), row["room"], normalize_code(json.loads(row["code"]))


def rename_button(conn: sqlite3.Connection, button_id: int, name: str) -> dict:
    button(conn, button_id)
    conn.execute("UPDATE remote_buttons SET name=? WHERE id=?", (_clean_name(name), button_id))
    conn.commit()
    return button(conn, button_id)[0]


def delete_button(conn: sqlite3.Connection, button_id: int) -> None:
    button(conn, button_id)
    conn.execute("DELETE FROM remote_buttons WHERE id=?", (button_id,))
    conn.commit()


def mark_sent(conn: sqlite3.Connection, button_id: int, now: float) -> None:
    conn.execute("UPDATE remote_buttons SET last_sent_ts=? WHERE id=?", (now, button_id))
    conn.commit()


