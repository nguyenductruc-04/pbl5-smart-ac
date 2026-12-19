# ADR 0010: Learn other IR remotes and replay them

- Status: Accepted
- Date: 2026-11-24

## Context

The Room Node already has an IR LED and a receiver for the air conditioner. TVs, fans, speakers, lights and set-top boxes in the same room use IR remotes too, so the node can control them as well if it can record a button press and send it again. The user asked for this as a separate feature, kept simple: there is no sensor that tells whether a TV or fan actually reacted, so the system cannot confirm anything for these devices.

## Decision

- **Learn one button at a time.** An admin creates a device (name and kind) and then learns buttons: the gateway asks the node to listen for up to 15 s (at most 30 s); the first frame the node hears becomes the button. The API call waits for the node's answer, so the app shows the result or "nothing heard" right away.
- **Store decoded commands when possible, raw timings otherwise.** If IRremoteESP8266 decodes the frame as a simple protocol (NEC, SONY, RC5, SAMSUNG… at most 64 bits, not an AC state), the code is stored as protocol, value and bits, and replayed through the library with the protocol's minimum repeats. Otherwise the raw mark/space timings (6–600 entries, µs) are stored and replayed at 38 kHz.
- **Codes live on the Pi**, in SQLite (`remotes`, `remote_buttons`), not on the node: they survive a reflash, show in every app, and could later be sent by another node.
- **AC frames are refused.** If the frame decodes as an AC state, learning fails with `AC_SIGNAL`. The AC must go through the room screen and the Safety Layer; a learned "power on" button would bypass the compressor protection and the expected-state tracking.
- **No Safety Layer and no confirmation for other devices.** Members and admins can press buttons (guests only see them). The only limit is one press per room every 0.3 s, so the node is not asked to send while it is still sending. The UI says "đã phát lệnh" (command sent), never "đã bật" (turned on).
- **Same MQTT topics as other node requests.** `{"cfg_id": "rm-…", "remote": {"op": "capture" | "send", …}}` goes on `home/<room>/config` (not retained) and the node answers on `config_result` with the same `cfg_id`. No new topic means no change to the Mosquitto ACL. The node's MQTT buffer grows from 512 to 6144 bytes for raw codes.

## Consequences

- One node can replace several remotes in a room, from the app, at home or over the Internet.
- A press is sent once; the app cannot tell whether the device obeyed. A device out of the LED's beam (about ±17°) will not react.
- Some remotes use other carrier frequencies (36 or 40 kHz); raw replay at 38 kHz usually still works but not always. Remotes whose frames are longer than 600 entries cannot be stored.
- Learning needs firmware 0.11.0; older nodes ignore the request and the API answers `LEARN_TIMEOUT`.
- The web dashboard does not show learned devices yet; the Android app does.

## Alternatives considered

- **Store codes on the node (NVS).** Simpler messages, but lost on a node replacement and limited in size.
- **Allow learning the AC remote and replaying it raw.** Rejected: bypasses the Safety Layer. Raw replay for ACs whose protocol the library decodes wrongly (Casper) remains possible future work, but only behind the Safety Layer as the AC's own protocol.
- **Scenes and schedules.** Not in the first version, by request; easy to add on top of stored buttons.
