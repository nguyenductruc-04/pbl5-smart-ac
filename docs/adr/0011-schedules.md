# ADR 0011: Schedules

- Status: Accepted
- Date: 2026-12-11

## Context

The instructor suggested controlling the AC by context the user sets. The first and most useful context is time: turn the AC on before getting home, off after falling asleep, switch to dry mode in the afternoon, raise the temperature by 1 °C at 2 a.m. The remote's own timer only does "on in N hours" or "off in N hours", is lost when the remote changes, and does not repeat by weekday.

## Decision

- **Three kinds in one table:** once at a time, once after a countdown (stored as once with `countdown_min` for display), and repeat at `HH:MM` on chosen weekdays. Times are in the Pi's local time zone (`TIMEZONE`, default `Asia/Ho_Chi_Minh`); the next run is computed with `zoneinfo`.
- **Action = partial AC state:** power, mode, fan, and either an absolute temperature or a step (−5…+5 °C) applied to the expected temperature at run time. "Off" carries nothing else. A change without power while the AC is off is skipped, not turned into an "on".
- **A schedule is the user's command, late.** New source `schedule` in the Safety Layer's manual group: 16–30 °C, it may turn the AC on with nobody in the room (coming home), it pauses automation like an app command, and compressor protection still applies. Only members and admins can create schedules; only the creator or an admin can change or delete one.
- **Retry briefly, never run late.** Blocked by compressor rest, the manual rate limit or an offline node, the schedule retries (when the Safety Layer says, or every 30 s) for up to 10 minutes, then is marked failed and the app notifies. If the Pi was off and the run is more than 10 minutes late, it is skipped ("missed"): turning the AC on at 3 p.m. for a 6 a.m. schedule would surprise the user.
- **Runs on the Pi.** A thread in the gateway checks due schedules every 5 s and sends them through the normal command path, so every run is in the decision log with source `schedule`.

## Consequences

- Schedules work with the phone off or away; they need the Pi and the node running.
- A schedule cannot confirm the AC obeyed (IR is one way); the same "AC did not follow?" tools apply.
- No conditions beyond time yet (presence, temperature, the phone's location). The `rule` source and the Safety Layer's automatic group are ready for such context rules later.

## Alternatives considered

- **Use the AC's own timer through IR.** Not all protocols expose it, the state would be invisible to the Pi, and it cannot repeat by weekday.
- **Treat schedules as automatic commands** (24–29 °C, not with an empty room, yield to manual changes). Rejected: a schedule is an explicit choice of the user, and "turn on before I get home" must work with an empty room.
- **Queue a blocked schedule until it can run.** Rejected for the same reason the Safety Layer does not queue commands: a late "on" can be worse than a clear failure.
