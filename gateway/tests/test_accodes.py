"""Bang ma dieu hoa da hoc tu remote goc (v0.11.0, ADR 0013)."""
import json

import pytest
from fastapi.testclient import TestClient

import api
import control

KEY = "app-key-0123456789abcdef"
H = {"X-API-Key": KEY}
BASE = "/api/v1/rooms/room01/ac-codes"


def raw(n):
    return {"ok": True, "code": {"type": "raw", "freq": 38, "raw": [9000, 4500, 560, n]}}


@pytest.fixture
def client(gateway, clock):
    gateway.handle_status("room01", clock(), "online")
    service = control.CommandService(gateway, clock=clock, timeout_s=0.05)
    app = api.create_app(gateway, service, api_key=KEY, clock=clock, setup_code="ABCD-EFGH-JKMN",
                         device_id="d3v1ce00")
    with TestClient(app) as c:
        c.gateway = gateway
        yield c


def learn(client, n, **state):
    client.gateway.client.capture = raw(n)
    return client.post(f"{BASE}/learn", json={**state, "seconds": 5}, headers=H)


def teach_basic(client):
    assert learn(client, 1, power="off").json()["key"] == "off"
    assert learn(client, 26, power="on", mode="cool", temp=26).json()["key"] == "cool-26-auto"
    assert learn(client, 27, power="on", mode="cool", temp=27).json()["key"] == "cool-27-auto"


def test_learn_asks_node_to_accept_ac_frames(client):
    teach_basic(client)
    caps = [c for _, c, _ in client.gateway.client.config if c.get("remote", {}).get("op") == "capture"]
    assert caps and all(c["remote"]["ac"] is True for c in caps)
    assert client.get(BASE, headers=H).json() == {"room": "room01", "enabled": False,
                                                    "keys": ["cool-26-auto", "cool-27-auto", "off"]}


def test_commands_replay_learned_frames_through_safety_layer(client, clock):
    teach_basic(client)
    assert client.put(f"{BASE}/mode", json={"enabled": True}, headers=H).status_code == 200
    r = client.post("/api/v1/rooms/room01/commands", json={"power": "on", "mode": "cool", "temp": 26, "fan": "low"},
                    headers=H)
    assert r.json()["status"] == "executed", r.text
    sent = client.gateway.client.sent_codes
    assert sent[-1]["raw"][-1] == 26                    # quat "low" chua hoc -> dung ban quat tu dong
    assert client.gateway.client.published == []      # khong gui lenh ma hoa theo giao thuc
    room = client.get("/api/v1/rooms/room01", headers=H).json()
    assert room["ac"]["temp"] == 26 and room["ac"]["power"] == "on"

    clock.advance(3)
    r = client.post("/api/v1/rooms/room01/commands", json={"temp": 28}, headers=H)   # chua hoc 28 do
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_LEARNED"
    assert len(sent) == 1

    clock.advance(3)
    assert client.post("/api/v1/rooms/room01/commands", json={"temp": 27}, headers=H).json()["status"] == "executed"
    assert sent[-1]["raw"][-1] == 27

    clock.advance(3)
    assert client.post("/api/v1/rooms/room01/commands", json={"power": "off"}, headers=H).json()["status"] == "executed"
    clock.advance(3)
    r = client.post("/api/v1/rooms/room01/commands", json={"power": "on"}, headers=H)   # bao ve may nen van chay
    assert r.json()["error"]["code"] == "COMPRESSOR_MIN_OFF"
    assert sent[-1]["raw"][-1] == 1


def test_disabled_mode_uses_protocol_again(client):
    teach_basic(client)
    client.put(f"{BASE}/mode", json={"enabled": True}, headers=H)
    client.put(f"{BASE}/mode", json={"enabled": False}, headers=H)
    r = client.post("/api/v1/rooms/room01/commands", json={"power": "on", "temp": 26}, headers=H)
    assert r.json()["status"] == "executed"
    assert client.gateway.client.sent_codes == [] and client.gateway.client.published


def test_cannot_enable_without_codes_and_delete_all_turns_off(client):
    r = client.put(f"{BASE}/mode", json={"enabled": True}, headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "NO_CODES"
    teach_basic(client)
    client.put(f"{BASE}/mode", json={"enabled": True}, headers=H)
    assert client.delete(f"{BASE}?key=cool-27-auto", headers=H).json()["keys"] == ["cool-26-auto", "off"]
    r = client.delete(BASE, headers=H).json()
    assert r["keys"] == [] and r["enabled"] is False


def test_bad_state_and_timeout(client):
    r = client.post(f"{BASE}/learn", json={"power": "on", "mode": "cool"}, headers=H)
    assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_STATE"
    client.gateway.client.capture = None
    r = client.post(f"{BASE}/learn", json={"power": "off", "seconds": 5}, headers=H)
    assert r.status_code == 504
    assert client.get(BASE, headers=H).json()["keys"] == []


def test_absurd_remote_temperature_is_not_trusted(client, clock):
    client.gateway.handle_ir_event("room01", clock(), json.dumps(
        {"ac": True, "protocol": "DAIKIN", "power": "on", "mode": "auto", "temp": 37, "fan": "auto"}))
    room = client.get("/api/v1/rooms/room01", headers=H).json()
    assert room["ac"] is None or room["ac"].get("temp") != 37


def test_copy_config_from_another_room(client, clock):
    teach_basic(client)
    client.put(f"{BASE}/mode", json={"enabled": True}, headers=H)
    client.gateway.handle_status("room02", clock(), "online")
    r = client.post("/api/v1/rooms/room02/ir/copy-from/room01", headers=H)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["codes"] == 3 and body["codes_enabled"] is True
    keys = client.get("/api/v1/rooms/room02/ac-codes", headers=H).json()["keys"]
    assert keys == ["cool-26-auto", "cool-27-auto", "off"]
    r = client.post("/api/v1/rooms/room02/commands", json={"power": "on", "mode": "cool", "temp": 27}, headers=H)
    assert r.json()["status"] == "executed"
    assert client.post("/api/v1/rooms/room02/ir/copy-from/room02", headers=H).status_code == 404
    assert client.post("/api/v1/rooms/room02/ir/copy-from/room77", headers=H).status_code == 404
