"""Hen gio bat, tat, doi che do, dat / tang giam nhiet do (v0.11.0, ADR 0011)."""
import json
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import api
import control
import schedules
import settings

KEY = "app-key-0123456789abcdef"
H = {"X-API-Key": KEY}
URL = "/api/v1/rooms/room01/schedules"
VN = ZoneInfo("Asia/Ho_Chi_Minh")
FRI_10H = datetime(2026, 12, 11, 10, 0, tzinfo=VN).timestamp()   # thu Sau 11/12/2026, 10:00


@pytest.fixture
def client(gateway, clock):
    clock.t = FRI_10H
    gateway.handle_status("room01", clock(), "online")
    service = control.CommandService(gateway, clock=clock, timeout_s=0.05)
    app = api.create_app(gateway, service, api_key=KEY, clock=clock, setup_code="ABCD-EFGH-JKMN",
                         device_id="d3v1ce00")
    with TestClient(app) as c:
        c.gateway = gateway
        c.service = service
        yield c


def run(client, clock):
    conn = sqlite3.connect(settings.DB_PATH)
    try:
        return schedules.run_due(client.service, conn, clock())
    finally:
        conn.close()


def sent(client):
    """Cac lenh node gia da nhan (trang thai day du)."""
    return [p for t, p in client.gateway.client.published if t.endswith("/command")]


def turn_on(client, temp=26):
    r = client.post("/api/v1/rooms/room01/commands", json={"power": "on", "mode": "cool", "temp": temp}, headers=H)
    assert r.json()["status"] == "executed", r.text


def code(r):
    return r.json()["error"]["code"]


def test_countdown_off_runs_once_then_disables(client, clock):
    turn_on(client)
    r = client.post(URL, json={"kind": "once", "in_minutes": 120, "action": {"power": "off"}}, headers=H)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["summary"] == "Tắt điều hòa" and s["next_run_ts"] == clock() + 7200
    assert "đếm ngược 120 phút" in s["when"]
    clock.advance(7199)
    assert run(client, clock) == 0
    clock.advance(1)
    assert run(client, clock) == 1
    assert sent(client)[-1]["power"] == "off" and sent(client)[-1]["source"] == "schedule"
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["enabled"] is False and s["last_status"] == "done" and s["next_run_ts"] is None
    log = client.get("/api/v1/rooms/room01/decisions", headers=H).json()["items"][0]
    assert log["source"] == "schedule"


def test_repeat_weekdays_moves_to_next_weekday(client, clock):
    r = client.post(URL, json={"kind": "repeat", "time": "22:00", "days": [0, 1, 2, 3, 4],
                               "action": {"temp": 27}}, headers=H)
    s = r.json()
    assert s["when"] == "22:00, thứ 2 đến thứ 6" and s["summary"] == "Đổi đặt 27°"
    assert s["next_run_ts"] == datetime(2026, 12, 11, 22, 0, tzinfo=VN).timestamp()
    turn_on(client)
    clock.t = s["next_run_ts"]
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert sent(client)[-1]["temp"] == 27 and s["last_status"] == "done"
    # thu Sau -> lan sau la thu Hai 14/12
    assert s["next_run_ts"] == datetime(2026, 12, 14, 22, 0, tzinfo=VN).timestamp()


def test_temperature_delta_counts_from_current_setting(client, clock):
    turn_on(client, temp=26)
    client.post(URL, json={"kind": "once", "in_minutes": 30, "action": {"temp_delta": -2}}, headers=H)
    clock.advance(1800)
    run(client, clock)
    assert sent(client)[-1]["temp"] == 24 and sent(client)[-1]["power"] == "on"


def test_change_without_power_is_skipped_when_ac_is_off(client, clock):
    client.post(URL, json={"kind": "once", "in_minutes": 5, "action": {"mode": "dry"}}, headers=H)
    clock.advance(300)
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["last_status"] == "skipped" and sent(client) == []


def test_turn_on_waits_for_compressor_rest_then_runs(client, clock):
    turn_on(client)
    clock.advance(10)
    client.post("/api/v1/rooms/room01/commands", json={"power": "off"}, headers=H)
    client.post(URL, json={"kind": "once", "in_minutes": 1, "action": {"power": "on"}}, headers=H)
    clock.advance(60)
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["waiting_retry"] is True and s["enabled"] is True     # may nen moi nghi 60 s / 180 s
    clock.advance(130)
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["last_status"] == "done" and sent(client)[-1]["power"] == "on"


def test_turn_on_works_even_if_room_is_empty(client, clock):
    client.gateway.handle_telemetry("room01", clock(), json.dumps({"temp": 30, "hum": 60, "presence": False}))
    client.post(URL, json={"kind": "once", "in_minutes": 10, "action": {"power": "on", "temp": 26}}, headers=H)
    clock.advance(600)
    run(client, clock)
    assert sent(client)[-1]["power"] == "on"


def test_node_offline_too_long_fails(client, clock):
    client.post(URL, json={"kind": "once", "in_minutes": 1, "action": {"power": "on"}}, headers=H)
    client.gateway.handle_status("room01", clock(), "offline")
    clock.advance(60)
    run(client, clock)
    clock.advance(schedules.GRACE_S + 1)
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["last_status"] == "failed" and s["enabled"] is False


def test_pi_off_at_due_time_skips_instead_of_running_late(client, clock):
    turn_on(client)
    client.post(URL, json={"kind": "repeat", "time": "10:30", "days": [4], "action": {"power": "off"}}, headers=H)
    clock.advance(3600 * 3)                     # Pi tat tu 10:00 toi 13:00
    run(client, clock)
    s = client.get(URL, headers=H).json()["items"][0]
    assert s["last_status"] == "missed" and sent(client)[-1]["power"] == "on"
    assert s["next_run_ts"] == datetime(2026, 12, 18, 10, 30, tzinfo=VN).timestamp()


def test_disable_enable_and_delete(client, clock):
    sid = client.post(URL, json={"kind": "repeat", "time": "06:00", "days": [0, 1, 2, 3, 4, 5, 6],
                                 "action": {"power": "on", "mode": "cool", "temp": 26}}, headers=H).json()["id"]
    r = client.patch(f"/api/v1/schedules/{sid}", json={"enabled": False}, headers=H)
    assert r.json()["enabled"] is False and r.json()["next_run_ts"] is None
    r = client.patch(f"/api/v1/schedules/{sid}", json={"enabled": True}, headers=H)
    assert r.json()["next_run_ts"] == datetime(2026, 12, 12, 6, 0, tzinfo=VN).timestamp()
    assert client.delete(f"/api/v1/schedules/{sid}", headers=H).status_code == 204
    assert client.get(URL, headers=H).json()["items"] == []


@pytest.mark.parametrize("body,err", [
    ({"kind": "once", "in_minutes": 5, "action": {}}, "BAD_ACTION"),
    ({"kind": "once", "in_minutes": 5, "action": {"temp": 25, "temp_delta": 1}}, "BAD_ACTION"),
    ({"kind": "once", "in_minutes": 5, "action": {"power": "off", "temp": 25}}, "BAD_ACTION"),
    ({"kind": "once", "at": FRI_10H - 60, "action": {"power": "off"}}, "BAD_TIME"),
    ({"kind": "repeat", "time": "25:00", "days": [0], "action": {"power": "off"}}, "BAD_TIME"),
    ({"kind": "repeat", "time": "07:00", "days": [], "action": {"power": "off"}}, "BAD_DAYS"),
])
def test_bad_schedules_are_rejected(client, body, err):
    r = client.post(URL, json=body, headers=H)
    assert r.status_code == 422 and code(r) == err


def test_unknown_source_rules_treat_schedule_as_manual():
    import safety
    assert "schedule" in safety.MANUAL_SOURCES
