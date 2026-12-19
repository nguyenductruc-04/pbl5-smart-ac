"""Hoc lenh remote cua thiet bi khac (TV, quat...) va phat lai (v0.11.0, ADR 0010)."""
import pytest
from fastapi.testclient import TestClient

import api
import control
import remotes

KEY = "app-key-0123456789abcdef"
H = {"X-API-Key": KEY}
ROOM = "/api/v1/rooms/room01/remotes"


@pytest.fixture
def client(gateway, clock):
    gateway.handle_status("room01", clock(), "online")
    service = control.CommandService(gateway, clock=clock, timeout_s=0.05)
    app = api.create_app(gateway, service, api_key=KEY, clock=clock, setup_code="ABCD-EFGH-JKMN",
                         device_id="d3v1ce00")
    with TestClient(app) as c:
        c.gateway = gateway
        yield c


def code(r):
    return r.json()["error"]["code"]


def new_tv(client):
    r = client.post(ROOM, json={"name": "TV phòng khách", "kind": "tv"}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def learn(client, remote_id, name="Nguồn", seconds=5):
    return client.post(f"/api/v1/remotes/{remote_id}/buttons/learn", json={"name": name, "seconds": seconds}, headers=H)


def test_learn_then_press_replays_the_same_code(client, clock):
    tv = new_tv(client)
    r = learn(client, tv)
    assert r.status_code == 201, r.text
    btn = r.json()["button"]
    assert btn["name"] == "Nguồn" and btn["detail"] == "NEC 32 bit"
    sent = client.gateway.client.config[-1][1]
    assert sent["remote"] == {"op": "capture", "timeout": 5} and sent["cfg_id"].startswith("rm-")

    r = client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is True and r.json()["button"]["last_sent_ts"] == clock()
    assert client.gateway.client.sent_codes == [{"type": "proto", "protocol": "NEC", "value": "0x20DF10EF", "bits": 32}]

    listed = client.get(ROOM, headers=H).json()["remotes"]
    assert [(x["name"], [b["name"] for b in x["buttons"]]) for x in listed] == [("TV phòng khách", ["Nguồn"])]


def test_raw_signal_is_stored_and_replayed(client):
    client.gateway.client.capture = {"ok": True, "code": {"type": "raw", "freq": 38, "raw": [9000, 4500] + [560] * 40}}
    tv = new_tv(client)
    btn = learn(client, tv).json()["button"]
    assert btn["kind"] == "raw" and btn["detail"] == "tín hiệu thô, 42 xung"
    client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H)
    assert client.gateway.client.sent_codes[-1]["raw"][:2] == [9000, 4500]


def test_air_conditioner_remote_is_refused(client):
    client.gateway.client.capture = {"ok": False, "error": "ac_frame"}
    r = learn(client, new_tv(client))
    assert r.status_code == 422 and code(r) == "AC_SIGNAL"


def test_nothing_heard_times_out_and_saves_nothing(client):
    client.gateway.client.capture = None
    tv = new_tv(client)
    r = learn(client, tv)
    assert r.status_code == 504 and code(r) == "LEARN_TIMEOUT"
    assert client.get(ROOM, headers=H).json()["remotes"][0]["buttons"] == []


def test_node_offline_cannot_learn_or_press(client, clock):
    tv = new_tv(client)
    btn = learn(client, tv).json()["button"]
    client.gateway.handle_status("room01", clock(), "offline")
    assert code(learn(client, tv)) == "NODE_OFFLINE"
    assert code(client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H)) == "NODE_OFFLINE"


def test_pressing_twice_too_fast_is_refused(client, clock):
    btn = learn(client, new_tv(client)).json()["button"]
    assert client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H).status_code == 200
    r = client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H)
    assert r.status_code == 429 and code(r) == "TOO_FAST"
    clock.advance(1)
    assert client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H).status_code == 200


def test_rename_and_delete(client):
    tv = new_tv(client)
    btn = learn(client, tv).json()["button"]
    assert client.patch(f"/api/v1/buttons/{btn['id']}", json={"name": "Bật/tắt"}, headers=H).json()["name"] == "Bật/tắt"
    assert client.patch(f"/api/v1/remotes/{tv}", json={"name": "TV"}, headers=H).json()["name"] == "TV"
    assert client.delete(f"/api/v1/buttons/{btn['id']}", headers=H).status_code == 204
    assert code(client.post(f"/api/v1/buttons/{btn['id']}/press", headers=H)) == "BUTTON_NOT_FOUND"
    learn(client, tv)
    assert client.delete(f"/api/v1/remotes/{tv}", headers=H).status_code == 204
    assert client.get(ROOM, headers=H).json()["remotes"] == []
    assert client.gateway.db.execute("SELECT COUNT(*) FROM remote_buttons").fetchone()[0] == 0


def test_bad_codes_from_a_node_are_rejected():
    for bad in [None, {"type": "proto", "protocol": "UNKNOWN", "value": "0x1", "bits": 8},
                {"type": "proto", "protocol": "NEC", "value": "12", "bits": 32},
                {"type": "proto", "protocol": "NEC", "value": "0x1", "bits": 99},
                {"type": "raw", "raw": [1, 2]}, {"type": "raw", "raw": [100] * 700},
                {"type": "raw", "raw": [100] * 10, "freq": 100}, {"type": "raw", "raw": [0] * 10}]:
        with pytest.raises(remotes.RemoteError):
            remotes.normalize_code(bad)
