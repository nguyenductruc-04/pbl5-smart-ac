"""Fixture dung chung: Gateway voi MQTT gia (khong can broker) va mot "node gia" tra loi lenh."""
import json

import pytest

import gateway as gw
import settings


class FakeMqttClient:
    """Thay cho paho Client. `node` quyet dinh node gia phan hoi lenh the nao."""

    def __init__(self, *args, **kwargs):
        self.connected = True
        self.published = []          # [(topic, payload_dict)]
        self.config = []             # [(topic, payload_dict, retain)] gui toi home/<room>/config
        self.node = "ok"             # "ok" | "silent" | "error"
        self.ir_supported = True     # node gia chap nhan doi giao thuc IR?
        # Hoc remote (v0.11.0): node gia "nghe" duoc lenh nay; None = khong nghe thay gi (het gio)
        self.capture = {"ok": True, "code": {"type": "proto", "protocol": "NEC", "value": "0x20df10ef", "bits": 32}}
        self.pair = []               # [(topic, payload_dict)] gui toi pair/<node>/assign
        self.sent_codes = []         # cac lenh IR node gia da phat lai
        self.gateway = None
        self.clock = None

    def username_pw_set(self, *a, **k): ...
    def reconnect_delay_set(self, *a, **k): ...

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload, qos=0, retain=False):
        cmd = json.loads(payload)
        if topic.startswith("pair/"):                 # ghep node (ADR 0012)
            self.pair.append((topic, cmd))
            return
        if topic.endswith("/config"):                 # ban tin cau hinh / bao doi mang
            self.config.append((topic, cmd, retain))
            if "ir" in cmd and self.node != "silent":  # doi giao thuc IR: node tra loi config_result
                res = {"cfg_id": cmd["cfg_id"], "ok": self.ir_supported}
                if self.ir_supported:
                    res["ir"] = cmd["ir"]
                else:
                    res["error"] = "protocol_not_supported"
                self.gateway.handle_config_result(topic.split("/")[1], self.clock(), json.dumps(res))
            if "remote" in cmd and self.node != "silent":
                op = cmd["remote"]["op"]
                if op == "capture" and self.capture is None:
                    return
                res = {"cfg_id": cmd["cfg_id"], **(self.capture if op == "capture" else {"ok": self.node == "ok"})}
                if op == "send":
                    self.sent_codes.append(cmd["remote"]["code"])
                self.gateway.handle_config_result(topic.split("/")[1], self.clock(), json.dumps(res))
            return
        self.published.append((topic, cmd))
        room = topic.split("/")[1]
        if self.node == "silent":
            return
        res = {"cmd_id": cmd["cmd_id"], "ok": self.node == "ok", "ir_sent": self.node == "ok"}
        if self.node == "error":
            res["error"] = "protocol_not_supported"
        self.gateway.handle_result(room, self.clock(), json.dumps(res))


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def gateway(tmp_path, monkeypatch, clock):
    monkeypatch.setattr(settings, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(settings, "IR_PROTOCOL", "")
    monkeypatch.setattr(gw.mqtt, "Client", FakeMqttClient)
    g = gw.Gateway()
    g.client.gateway = g
    g.client.clock = clock
    return g
