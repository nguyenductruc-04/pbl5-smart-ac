# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

## [Unreleased]

## [0.11.0] - 2026-12-19
### Added
- Learn an AC state by state from its original remote, for ACs that match no library protocol such as Casper (ADR 0013). App: Nhận diện điều hòa → "Không giao thức nào khớp?". Commands still go through the Safety Layer; the gateway replays the learned frame. Unlearned states are refused with `NOT_LEARNED`. API `GET/DELETE /rooms/{room}/ac-codes`, `POST /rooms/{room}/ac-codes/learn`, `PUT /rooms/{room}/ac-codes/mode`.
- Copy an AC configuration (IR protocol and learned code table) from another room with the same AC model: Nhận diện điều hòa → "Sao chép cấu hình từ Phòng N". API `POST /rooms/{room}/ir/copy-from/{src}` (admin).
- Pressing an AC remote while learning a button for another device no longer changes the AC state, and remote events with temperatures outside 16–30 °C are ignored (a Casper remote decoded as ELECTRA_AC at 37 °C blocked every command).
- Add a Room Node without configuring the Pi (ADR 0012). New nodes share one `config.h` (`ROOM_ID ""`, shared pairing account `pair`), ask to pair on `pair/<id>/hello`, and an admin taps "Thêm" in the app. The gateway picks the room (`roomNN`, or the same room for a node paired before), creates its MQTT account through a narrow sudoers rule, restarts Mosquitto and sends the account to the node, which stores it in NVS. Hold BOOT 5 s to unpair. API `GET /nodes/pending`, `POST /nodes/pending/{node}/approve` (admin). Nodes with `ROOM_ID` in `config.h` work as before.
- App: room picker on the Home tab when there are several rooms.
- Schedules (ADR 0011): turn the AC on or off, change mode or fan, set a temperature or raise / lower it by 1–5 °C, once at a time, after a countdown, or repeating at HH:MM on chosen weekdays (Pi local time, `TIMEZONE` in `.env`, default `Asia/Ho_Chi_Minh`). A schedule acts for the person who set it: new command source `schedule` in the manual group of the Safety Layer (16–30 °C, works with nobody in the room, compressor protection still applies). Blocked by compressor rest, rate limit or an offline node, it retries for up to 10 minutes, then reports failure; missed by more than 10 minutes because the Pi was off, it is skipped, not run late. A change without power while the AC is off is skipped. API `GET/POST /rooms/{room}/schedules`, `PATCH/DELETE /schedules/{id}` (creator or admin). App: "Hẹn giờ" on the room screen; notification when a schedule fails.
- Control other IR devices in the room (TV, fan, speaker, light, set-top box…) by learning their remote (ADR 0010). An admin adds a device and learns buttons one at a time: the node listens up to 15 s and returns the first frame it hears, decoded (NEC, SONY, RC5… as protocol, value and bits) or as raw timings (up to 600 entries). Codes are stored on the Pi; members press buttons in the app and the node replays them. The app says "command sent": nothing confirms that the device reacted. AC remote frames are refused so the AC always goes through the Safety Layer.
- API: `GET/POST /rooms/{room}/remotes`, `PATCH/DELETE /remotes/{id}`, `POST /remotes/{id}/buttons/learn`, `PATCH/DELETE /buttons/{id}`, `POST /buttons/{id}/press`.
- Firmware 0.11.0: `{"cfg_id", "remote": {"op": "capture" | "send"}}` on `home/<room>/config`, answered on `config_result`; MQTT buffer 6144 bytes.
- AC protocol KELON168 (Hisense/Kelon remotes `RCH-R…`, used by some Sumikura units, e.g. remote `RCH-RUY-0`). IRremoteESP8266 2.9.0 decodes it and has a state class, but `IRac` does not support it, so the node encodes it itself: full state each time, the "power button" toggle bit only when power really changes, and the real on/off bit (byte 18 bit 4) when decoding the original remote. Brand hint "Sumikura (remote RCH-…)".
- App: "Thiết bị khác" on the Home tab, a screen per device with its learned buttons; admins add, rename and delete devices and buttons.
- IR protocol detection and switching without reflashing (ADR 0009). Firmware 0.11.0 keeps the protocol and model in NVS (first boot: `IR_PROTOCOL` / `IR_MODEL` from `config.h`), reports them in telemetry, and accepts `{"ir": {"protocol", "model"}}` on `home/<room>/config` (answered on `config_result`, refused with `protocol_not_supported` if IRremoteESP8266 cannot send it).
- Learn mode: `{"ir_learn": 60}` makes the node report every IR frame it hears for 60 s, including frames it cannot decode as an AC (`"ac": false`), so the user knows the remote was heard but not recognised.
- API: `GET /rooms/{room}/ir` (protocol, confirmation, learn results grouped by protocol, brand hints), `POST/DELETE /rooms/{room}/ir/learn`, `PUT /rooms/{room}/ir`, `POST /rooms/{room}/ir/confirm` (admin).
- Dashboard and app: "Điều hòa trong phòng" for admins: detect the remote, use a detected protocol, test with "Bật thử / Tắt thử", confirm it works; or pick by brand.
- App: change password, notifications on/off, activity list (AC commands and remote presses) on the History tab, app icon.

### Changed
- The remote's protocol that may update the expected AC state is now per room (reported by the node) instead of `IR_PROTOCOL` in `.env`, which is only a fallback for older firmware.
- After a protocol switch the AC state is marked uncertain.
- App redesigned as a consumer IoT app instead of a dashboard: light and dark themes following the phone, Be Vietnam Pro font (SIL OFL, `android/FONT-LICENSE-OFL.txt`), short Welcome screen, bottom tabs Nhà / Lịch sử / Cài đặt. Home shows the room card (temperature against the user's comfort band, AC switch) and the suggestion; tapping the room opens the control screen with a temperature dial (comfort band, set point, room temperature), mode, fan and comfort votes. Members, IR detection and Pi network moved to Cài đặt.

### Known limitations
- The web dashboard does not show learned devices or schedules yet; the app does.
- Raw codes are replayed at 38 kHz.

## [0.10.0] - 2026-11-23
### Added
- Native Android app (`android/`, Kotlin + Jetpack Compose): finds the Pi without typing an address (last address, backup network `10.42.0.1`, mDNS `_pbl5._tcp`, then the Internet address), first setup / sign-in / sign-up, room readings, power and temperature, early-restart confirmation, comfort votes; session kept in `EncryptedSharedPreferences`. CI builds the APK (artifact `pbl5-app`).
- App: scan the label on the Pi (setup code fills the first-setup form; the Wi-Fi code joins `SmartAC-Backup` from inside the app and keeps the app on that network even without Internet, Android 10+); admins approve, change and remove members.
- App: mode and fan, "AC did not follow?" (resend, report the real power state), comfort suggestion with Apply, temperature chart (6 h / 24 h / 7 days); admins switch the Pi network mode, and after switching to standalone the app joins `SmartAC-Backup` by itself if the label's Wi-Fi code was scanned.
- App notifications without Firebase: a background check every 15 minutes reports a node going offline, new accounts waiting for approval (admins) and a hot room where the comfort model suggests turning the AC on (at most every 2 hours).
- CI attaches the APK to the GitHub release when a `v*` tag is pushed.
- Room Node schematics for a PCB: overall wiring and per-block sheets, BOM and netlist (`docs/hardware/pcb.md`).
- Remote access through Cloudflare Tunnel (ADR 0008): `PUBLIC_URL` in `.env` is reported by `/setup/status`; the app learns it on the home network and switches between home, backup network and Internet without signing in again.

### Changed
- First setup is refused over the Internet (`403 SETUP_LOCAL_ONLY`): claiming the Pi needs a phone on its network.

## [0.9.0] - 2026-11-22
### Added
- User accounts (ADR 0007) with roles `admin`, `member`, `guest`: the first admin claims the Pi with the setup code printed on its label (`POST /setup`); others register themselves and wait for an admin to grant a role (`/auth/register`, `/users`). Sessions are bearer tokens (only the SHA-256 is stored, 90-day sliding expiry); passwords are hashed with scrypt; login, setup and registration are rate limited. Dashboard: first-setup, sign-in and sign-up screens, account menu (change password, sign out), "Thành viên" section for admins, read-only view for guests.
- Comfort votes record who voted (`user_id`, `username`); existing databases are upgraded in place.
- `setup_label.py`: prints the setup label (setup code, QR for the Android app, backup Wi-Fi name and password with a `WIFI:` QR).
- Reset button on GPIO 17 (`reset_button.py`, `pbl5-reset.service`): hold 10 s to delete all accounts and the dashboard network-mode choice; data is kept.
- `pbl5.avahi.service`: advertises `_pbl5._tcp` so the Android app (v0.10.0) finds the Pi without an IP address.
- Recovering from missed IR commands (ADR 0005): **resend** the expected state (`POST /rooms/{room}/commands/resend`), **sync** the expected state to what the AC is really doing without sending IR (`PUT /rooms/{room}/ac-state`), and a **confirmed early start** for manual power-on during the compressor rest period (`confirm: true`, code `EARLY_START_CONFIRMED`). Dashboard: inline confirmation and a "Điều hòa không làm theo?" section.
- Network modes for the Pi (ADR 0006), switchable from the dashboard ("Mạng của Pi") without SSH or restarts: `auto` (as before), `standalone` (start the Pi's own Wi-Fi immediately and stay on it: field tests, demos), `home` (never start it). `GET/PUT /system/network`; `NETWORK_MODE` in `.env` is the default.
- Dashboard warns when the Pi's clock differs from the phone's by more than 2 minutes (no RTC battery, no NTP in standalone mode); `/health` returns `time`.
- Device pairing by QR code (ADR 0006): "Thêm thiết bị" shows a one-time, 5-minute code; scanning it signs another phone or computer in without typing the API key. `POST /pairing`, `POST /pairing/claim`.

### Changed
- Firmware 0.9.0: when the network mode is changed on the dashboard the gateway warns the nodes first (`{"net": ...}` on `home/{room}/config`), so they follow in about 20–40 s instead of about 2.5 minutes. The node also tries the network that worked last time first, and stays on the Pi's Wi-Fi while the broker is reachable there (no more 30 s drop every 5 minutes); with the broker unreachable it retries home Wi-Fi only when that network is visible.
- Manual `COMPRESSOR_MIN_OFF` is now a question rather than a ban; automatic commands are unchanged.
- Authorisation is by role instead of by key: guests are read only; only admins change the network mode or manage accounts. `API_KEY` keeps working with admin rights (scripts, `curl`); `API_KEY_AUTOMATION` is unchanged. Pairing codes now sign the other device in as the person who created the code.
- New gateway dependency: `segno` (QR codes, pure Python).
- IR transmitter revision 2 (`docs/hardware/ir-circuit.md` section 8): LED on the board's 5 V pin (IN-OUT jumper bridged), 33 Ω / 0.5 W, 150 Ω base resistor, 470 µF. LED current 31 → 86 mA; a captured remote frame replays at 3 m.

### Added (tools)
- `firmware/tools/ir_replay`: capture a remote frame and replay it raw or through the library, from Serial or the BOOT button; stored in flash for tests away from the laptop.

## [0.8.0] - 2026-11-21
### Added
- Personal comfort model (`gateway/comfort.py`): ordinal logistic regression with a population prior fitted on the ASHRAE Global Thermal Comfort Database II (tropical and monsoon climates, about 20,000 votes) and per-user personalisation (preferred-temperature shift and sensitivity) learned on the Pi from comfort votes; older votes are down-weighted.
- Advice rules: energy-aware setpoint (warmest temperature inside the personal comfort band), turn-on only when the user very likely wants it cooler, turn-off only after 15 min of empty room, one-degree steps. Between the comfort band and the turn-on threshold the dashboard offers turning on (`SLIGHTLY_WARM`) instead of calling the room comfortable; the automatic mode does not act there.
- `GET /api/v1/rooms/{room}/suggestion`; dashboard card "Gợi ý cho bạn" with "Áp dụng".
- Optional automatic mode (`ADVISOR_AUTO=1`): applies advice as source `ai`, previewing the Safety Layer decision so refusals do not flood the log.
- `ml/`: population training with building-grouped cross-validation, prequential evaluation on real votes, and a simulator that writes only to a copy of the database (reports labelled as simulated).
- ADR 0004, `docs/ml/`, setup step 10.

## [0.7.0] - 2026-11-20
### Added
- Web dashboard served by the gateway at `/` (`gateway/web/`): power, set-point with a thermal scale showing room vs target temperature, mode and fan; live room readings; 6 h / 24 h / 7 d temperature and humidity charts; control log with the Safety Layer's reason for every refusal. Works on phones, in light and dark mode, and without Internet (no CDN, bundled font).
- Comfort votes ("Muốn mát hơn / Dễ chịu / Muốn ấm hơn") stored with the sensor readings and expected AC state at the moment of voting: the labels for the comfort model (Milestone 6). API: `POST/GET /comfort`, `DELETE /comfort/{id}` (undo within 120 s).
- `GET /api/v1/rooms/{room}/telemetry/series`: server-side downsampling for charts.
- Strict Content-Security-Policy and `nosniff`/`no-referrer` headers; `safety.automation_enabled` in the room state.
- ADR 0003, setup step 9.

## [0.6.0] - 2026-11-18
### Added
- Safety Layer (`gateway/safety.py`): a pure, unit-tested gate that every command passes. Compressor minimum off-time, rate limits, temperature windows, and stricter rules for automatic sources (auto-hold after human action, fresh telemetry, 1 °C steps, no power-on when the room is empty).
- Expected AC state tracking in SQLite (`ac_state`), updated from command results and overheard remote presses, flagged *uncertain* after any gap; survives restarts.
- Audit log of every Safety Layer decision (`decisions` table).
- REST API (`gateway/api.py`, FastAPI) under `/api/v1`: room state, history, commands, auto-hold. The command source is derived from the API key (app vs automation).
- Defined offline behaviour: no command queuing, `503`/`504` errors with reason codes, clock-rollback healing at start-up.
- ADR 0002, `docs/API.md`, setup step 8.

### Changed
- The gateway service now runs `api.py` (MQTT ingest and API in one process). `gateway.py` alone still works for ingest only.
- SQLite opened in WAL mode; `*.db-wal` and `*.db-shm` are git-ignored.
- CI installs `gateway/requirements-dev.txt`.

## [0.5.0] - 2026-11-17
### Added
- Real climate sensing with Sensirion SHT3x (SHT30/31/35) over I²C; SHT4x still supported (`CLIMATE_SENSOR` in `config.h`).
- Presence sensing with HLK-LD2420 (24 GHz radar) via its digital output; telemetry is sent immediately when presence changes.
- Sensor liveness: presence is reported as `null` (unknown), not `false`, when the LD2420 loses power or a wire; a failed SHT3x is re-initialised every 30 s.
- `firmware/tools/sensor_check`: I²C scan, LD2420 pin and firmware-variant detection, live sensor monitor.
- `docs/hardware/sensors.md`, setup step 7. `show_data.py` shows presence and how many days of real data have been collected.

### Changed
- Simulated climate data is off by default (`CLIMATE_SIM_FALLBACK 0`) so it cannot contaminate the training data.
- CI compiles `sensor_check` and installs the Adafruit SHT31 library.

## [0.4.0] - 2026-11-17
### Added
- Pi Wi-Fi watchdog (`gateway/netwatch.py`, service `pbl5-netwatch`): starts the backup access point `SmartAC-Backup` (10.42.0.1) after 120 s without home Wi-Fi and retries home Wi-Fi every 5 min.
- Room node stores home Wi-Fi in NVS, moves to the backup AP when home Wi-Fi or the broker has been unreachable for 120 s, and tries to return home every 5 min.
- Wi-Fi provisioning over MQTT (`gateway/push_wifi.py`, topics `config` / `config_result`): the node tests new credentials before saving them; the password is never echoed back; the retained message is cleared once a result arrives.
- BOOT-button reset of the stored Wi-Fi.
- ADR 0001 (node Wi-Fi provisioning).

### Fixed (found during hardware testing)
- Watchdog: home Wi-Fi did not come back after the AP was stopped; saved connections are now activated explicitly.
- Node stayed on home Wi-Fi when the router was up but the Pi was gone; it now follows the broker.
- Backup AP came up as WPA1 and ESP32 core 2.0.x refused it (reason 201); the AP is now WPA2/CCMP only.
- First connection after boot could fail with auto-reconnect disabled; up to two early retries.
- BOOT reset erased the last applied config id, so a stale retained config was applied again.

### Known limitations
- Wi-Fi credentials travel unencrypted over MQTT inside the local network (MQTT over TLS is a future step).
- 2.4 GHz networks only.

## [0.3.0] - 2026-11-14
### Added
- Room node sends real IR on MQTT commands via IRremoteESP8266 `IRac`; A/C protocol selectable in `config.h` (`IR_PROTOCOL`, default `DAIKIN`).
- Node-side command validation (power/mode/fan values, 16–30 °C); invalid commands rejected with an error code.
- Remote eavesdropping: decoded A/C remote frames published to `home/<room>/ir_event`; gateway stores them in `ir_events`.
- Self-interference handling: receiver disabled while sending + 300 ms blanking window.
- IR loopback test tool (`firmware/tools/ir_loopback`) and IR hardware documentation (`docs/hardware/ir-circuit.md`).

### Changed
- ESP32 Arduino core pinned to 2.0.17 (IRremoteESP8266 incompatible with core 3.x).
- CLI temperature limit aligned with the node (16–30 °C).
- Command round trip now includes IR airtime: median 468 ms, p95 481 ms (N = 20).

### Known limitations
- Not yet tested on a real Daikin unit or remote; IR LED driven at ~40 mA from 3V3, range unverified.
## [0.2.0] - 2026-11-04
### Added
- Room node discovers the gateway via mDNS (`gateway.local`) on every MQTT (re)connect, with a fallback address; node advertises itself as `<room>.local`.
- ADR 0001: node Wi-Fi provisioning via the gateway.

### Changed
- `config.h`: `MQTT_HOST` replaced by `MQTT_HOSTNAME` + `MQTT_HOST_FALLBACK`.

## [0.1.1] - 2026-11-03
### Changed
- Room node disables Wi-Fi modem sleep (`WiFi.setSleep(false)`): command round-trip max latency 1909 ms → 54 ms (median 28 ms, p95 38 ms, N = 20). Trade-off: higher idle power on mains-powered nodes.

## [0.1.0] - 2026-11-02
### Added
- Validated end-to-end on hardware: ESP32-S3 ⇄ Wi-Fi/MQTT ⇄ Raspberry Pi 5 (mean 427 ms, min 35 ms, max 1909 ms command round trip, N = 21).
- ESP32-S3 Room Node firmware: Wi-Fi/MQTT with Last Will, SHT4x reading (simulated data fallback), plausibility filter, command handler (no IR yet).
- Raspberry Pi gateway: MQTT subscriber, telemetry validation, SQLite storage, command round-trip timing.
- Mosquitto config with per-room ACL (`%u` pattern) and password auth.
- Unit tests (pytest), lint (ruff), CI (GitHub Actions) including firmware compile check.

[Unreleased]: https://github.com/nguyenductruc-04/pbl5-smart-ac/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/nguyenductruc-04/pbl5-smart-ac/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nguyenductruc-04/pbl5-smart-ac/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/nguyenductruc-04/pbl5-smart-ac/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/nguyenductruc-04/pbl5-smart-ac/releases/tag/v0.1.0
