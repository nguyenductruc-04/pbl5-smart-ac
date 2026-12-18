# Android app (v0.11.0)

Native Kotlin + Jetpack Compose app for the PBL5 gateway. No IP address to type:

1. Probes in parallel the last home address, the backup network `10.42.0.1:8000` and the Internet address the Pi reports (`PUBLIC_URL`, Cloudflare Tunnel, ADR 0008); switches between them when the phone changes network, without a new sign-in.
2. Otherwise finds the Pi on the Wi-Fi network by mDNS (`_pbl5._tcp`, advertised by `gateway/pbl5.avahi.service`), or takes an address typed by hand.
3. First setup with the code on the Pi's label, sign-in, or sign-up (waits for an admin), as in [ADR 0007](../docs/adr/0007-user-accounts.md).
4. Scans the label on the Pi: the setup code fills the first-setup form; the Wi-Fi code joins `SmartAC-Backup` from inside the app (Android 10+).
5. Room readings and chart, power, temperature, mode and fan, resend / report the real state, comfort votes and suggestion; guests are read only. Admins approve and manage members and switch the Pi network mode. The session token is kept in `EncryptedSharedPreferences`.

6. Background check every 15 minutes (WorkManager): notifies when a node goes offline, when accounts wait for approval, and when the room is hot.

7. Admins detect and switch the AC's IR protocol ("Điều hòa trong phòng"), test it and confirm it works.

8. Other IR devices (v0.11.0, ADR 0010): admins add a TV, fan… and learn its buttons from the original remote; members press them to replay. The app only knows the command was sent.

9. Schedules (v0.11.0, ADR 0011): "Hẹn giờ" on the room screen. Once at a time, countdown (15 min to 8 h) or repeat on chosen weekdays; turn on, turn off, or change mode, set temperature, raise/lower by 1–5° and fan. The Pi runs them, so the phone can be off. Members create and manage their own, admins all, guests only view. The background check also notifies when a schedule failed or was missed.

10. Add a room (v0.11.0, ADR 0012): "Thêm phòng" lists new nodes asking to pair; an admin taps "Thêm" and the Pi creates the room. A room picker appears on Home when there are several rooms.

## Screens

Light and dark themes follow the phone setting (`Theme.kt`: two palettes, Be Vietnam Pro font under the SIL Open Font License, see `FONT-LICENSE-OFL.txt`).

| File | Screens |
|---|---|
| `Screens.kt` | finding the Pi, Welcome, sign-in / sign-up / first setup |
| `HomeScreen.kt` | tab Nhà: room card, comfort band, AC switch, suggestion, "Thêm phòng" |
| `ControlScreen.kt` | room control: temperature dial, power, mode, fan, readings, votes, "Điều hòa không làm theo?" |
| `HistoryScreen.kt` | tab Lịch sử: temperature chart with the comfort band, activity list |
| `ScheduleScreen.kt` | "Hẹn giờ" from the room screen: list with on/off switch and next run, new schedule form (time picker, weekdays, action) |
| `RemoteScreen.kt` | "Thiết bị khác" on Home, one screen per device: learned buttons, learn / rename / delete |
| `SettingsScreen.kt` | tab Cài đặt: account, members, IR detection, Pi network, notifications, sign out |
| `Extras.kt` | shared components and line icons |

## Build

CI builds `app-debug.apk` on every push (job `android`, artifact `pbl5-app`) and attaches it to the GitHub release when a `v*` tag is pushed. Locally, with Android Studio or the Android SDK and Gradle 8.11:

```bash
gradle -p android assembleDebug
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

`app/debug.keystore` is a shared debug key, not a secret: APKs from CI and from any laptop install over each other without losing the sign-in.

## Planned

- Instant notifications would need a push service (Firebase); the current check runs every 15 minutes.
- Home-screen widget.
- Several rooms on the Home tab, and two ACs in one room (one node per AC).
