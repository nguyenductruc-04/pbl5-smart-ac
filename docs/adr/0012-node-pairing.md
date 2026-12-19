# ADR 0012: Add a Room Node without configuring the Pi

- Status: accepted
- Date: 2026-12-18
- Version: v0.11.0

## Context
Until now each new room needed three manual steps: set a unique `ROOM_ID` in `config.h`, build a separate firmware, and create an MQTT account on the Pi with `mosquitto_passwd` (SSH). That is fine for one room but is not how a consumer product adds a device.

## Decision
- All new nodes use the same `config.h` with `ROOM_ID ""` and a shared pairing account `pair` (created once on the Pi).
- A node with no room connects as `pair` with client ID `pair-<last 6 hex digits of the MAC>`, and publishes `pair/<id>/hello` every 10 s.
- The gateway lists these nodes (in memory, forgotten after 60 s of silence). An admin taps "Thêm" in the app (`POST /api/v1/nodes/pending/{node}/approve`).
- The gateway picks the room name: the same room again if this node was paired before, otherwise the next free `roomNN`. It creates a random password, adds the account with `mosquitto_passwd` through a narrow sudoers rule, restarts Mosquitto, and sends `{room, user, pass}` to `pair/<id>/assign`.
- The assignment is not retained because it contains a password. It is sent again each time the node says hello, for up to 10 minutes, because the broker restart can drop the first copy.
- The node stores the room and account in NVS, restarts and connects with its own account. The existing ACL (`%u`) keeps each room isolated.
- ACL `pattern read pair/%c/assign`: a pairing node can only read the assignment for its own client ID.
- Holding BOOT for 5 s or more clears the room from the node, so it asks to pair again.
- Nodes with a non-empty `ROOM_ID` in `config.h` keep working as before.

## Consequences
- Adding a room: flash the shared firmware, power the node, tap "Thêm". No SSH, no per-node build.
- One-time Pi setup: the `pair` account, the new ACL lines and the sudoers file (SETUP Bước 17).
- Mosquitto restarts on each pairing, so all clients reconnect within a few seconds. Pairing is rare, so this is acceptable.
- Anyone who knows the shared `pair` password can ask to pair, but only an admin can approve, and `pair` can only publish hello messages.
- The password appears briefly on the `mosquitto_passwd` command line on the Pi.

## Alternatives considered
- Mosquitto dynamic security plugin: accounts can be managed over MQTT with no sudo, but it means migrating every existing account. Too big a change for now.
- Approving automatically, without an admin: simpler, but any device with the shared password would get a room.
- BLE or SoftAP provisioning from the phone: better for Wi-Fi setup too, but much more firmware and app work.
