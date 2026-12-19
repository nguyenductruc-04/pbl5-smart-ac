"""Ghep node moi khong can cau hinh tren Pi (v0.11.0, ADR 0012)."""
import json

import pytest
from fastapi.testclient import TestClient

import api
import control
import pairing

KEY = "app-key-0123456789abcdef"
H = {"X-API-Key": KEY}
NODE = "pair-a1b2c3"


class Msg:
    def __init__(self, topic, payload):
        self.topic, self.payload = topic, payload.encode()


@pytest.fixture
def client(gateway, clock):
    gateway.pending.clock = clock
    gateway.handle_status("room01", clock(), "online")      # node cu (ROOM_ID trong config.h)
    broker = []
    service = control.CommandService(gateway, clock=clock, timeout_s=0.05)
    app = api.create_app(gateway, service, api_key=KEY, clock=clock, setup_code="ABCD-EFGH-JKMN",
                         device_id="d3v1ce00", add_broker_user=lambda u, p: broker.append((u, p)))
    with TestClient(app) as c:
        c.gateway, c.broker = gateway, broker
        yield c


def hello(gateway, node=NODE, mac="AA:BB:CC:A1:B2:C3"):
    gateway.on_message(None, None, Msg(f"pair/{node}/hello", json.dumps({"mac": mac, "fw": "0.11.0"})))


def test_new_node_appears_then_expires(client, clock):
    assert client.get("/api/v1/nodes/pending", headers=H).json()["items"] == []
    hello(client.gateway)
    items = client.get("/api/v1/nodes/pending", headers=H).json()["items"]
    assert [i["node"] for i in items] == [NODE] and items[0]["mac"] == "AA:BB:CC:A1:B2:C3"
    clock.advance(pairing.PENDING_TTL_S + 1)                  # node tat nguon: het han
    assert client.get("/api/v1/nodes/pending", headers=H).json()["items"] == []


def test_bad_node_id_ignored(client):
    hello(client.gateway, node="room01")
    hello(client.gateway, node="pair-ZZZ")
    assert client.get("/api/v1/nodes/pending", headers=H).json()["items"] == []


def test_approve_creates_account_and_sends_assign(client):
    hello(client.gateway)
    r = client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
    assert r.status_code == 201 and r.json() == {"node": NODE, "room": "room02"}   # room01 da co
    (user, password), = client.broker
    assert user == "room02" and len(password) >= 20
    (topic, payload), = client.gateway.client.pair
    assert topic == f"pair/{NODE}/assign"
    assert payload == {"room": "room02", "user": "room02", "pass": password}
    assert client.get("/api/v1/nodes/pending", headers=H).json()["items"] == []


def test_assign_resent_when_node_says_hello_again(client, clock):
    hello(client.gateway)
    client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
    clock.advance(12)                                         # broker vua khoi dong lai, node noi lai va chao
    hello(client.gateway)
    assert [t for t, _ in client.gateway.client.pair] == [f"pair/{NODE}/assign"] * 2
    assert client.get("/api/v1/nodes/pending", headers=H).json()["items"] == []   # khong hien lai trong app
    clock.advance(pairing.ASSIGN_TTL_S + 1)                   # qua 10 phut ma node van chao: xin ghep lai
    hello(client.gateway)
    assert len(client.gateway.client.pair) == 2
    assert [i["node"] for i in client.get("/api/v1/nodes/pending", headers=H).json()["items"]] == [NODE]


def test_two_nodes_get_different_rooms(client):
    hello(client.gateway)
    hello(client.gateway, node="pair-000001", mac="AA:BB:CC:00:00:01")
    a = client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H).json()["room"]
    b = client.post("/api/v1/nodes/pending/pair-000001/approve", headers=H).json()["room"]
    assert (a, b) == ("room02", "room03")


def test_repair_same_node_keeps_room_with_new_password(client, clock):
    hello(client.gateway)
    client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
    clock.advance(pairing.ASSIGN_TTL_S + 1)
    hello(client.gateway)                                     # giu BOOT 5 s: node xoa tai khoan, xin ghep lai
    r = client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
    assert r.json()["room"] == "room02"
    assert [u for u, _ in client.broker] == ["room02", "room02"]
    assert client.broker[0][1] != client.broker[1][1]


def test_unknown_node(client):
    r = client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
    assert r.status_code == 404 and r.json()["error"]["code"] == "NODE_NOT_FOUND"


def test_broker_error_keeps_node_pending(gateway, clock):
    gateway.pending.clock = clock

    def fail(u, p):
        raise pairing.PairError("BROKER_ERROR", "sudo: a password is required", 500)

    app = api.create_app(gateway, control.CommandService(gateway, clock=clock, timeout_s=0.05), api_key=KEY,
                         clock=clock, setup_code="ABCD-EFGH-JKMN", device_id="d3v1ce00", add_broker_user=fail)
    with TestClient(app) as c:
        hello(gateway)
        r = c.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=H)
        assert r.status_code == 500 and r.json()["error"]["code"] == "BROKER_ERROR"
        assert gateway.client.pair == []
        assert [i["node"] for i in c.get("/api/v1/nodes/pending", headers=H).json()["items"]] == [NODE]


def test_only_admin(client):
    pw = "mat-khau-dai-1"
    r = client.post("/api/v1/setup", json={"code": "ABCD-EFGH-JKMN", "username": "truc", "password": pw})
    admin = {"Authorization": f"Bearer {r.json()['token']}"}
    client.post("/api/v1/auth/register", json={"username": "ban", "password": pw})
    client.put("/api/v1/users/ban", json={"role": "member"}, headers=admin)
    tok = client.post("/api/v1/auth/login", json={"username": "ban", "password": pw}).json()["token"]
    member = {"Authorization": f"Bearer {tok}"}
    hello(client.gateway)
    assert client.get("/api/v1/nodes/pending", headers=member).status_code == 403
    assert client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=member).status_code == 403
    assert client.broker == []
    assert client.post(f"/api/v1/nodes/pending/{NODE}/approve", headers=admin).status_code == 201


def test_broker_add_user_commands(monkeypatch):
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(pairing.subprocess, "run", lambda args, **k: calls.append(args) or R())
    pairing.broker_add_user("room02", "secret")
    assert calls[0][:3] == ["sudo", "-n", "/usr/bin/mosquitto_passwd"] and calls[0][-2:] == ["room02", "secret"]
    assert calls[1] == ["sudo", "-n", "/usr/bin/systemctl", "restart", "mosquitto"]
