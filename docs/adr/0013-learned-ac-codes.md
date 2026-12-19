# ADR 0013: Learn an air conditioner state by state from its remote

- Status: accepted
- Date: 2026-12-19
- Version: v0.11.0

## Context
Some air conditioners (a Casper unit in our tests) match no protocol in IRremoteESP8266. The library even accepts their frames as ELECTRA_AC but decodes absurd temperatures (37 °C). Two problems followed:
- the AC could not be controlled;
- pressing that remote near a node, even while learning a button for another device, wrote 37 °C into the expected state. Every later command then failed the 16–30 °C rule.

## Decision
- **Learned code table per room.** An admin learns states one by one from the original remote. The app walks through Off, then Cool 16…30 °C (optionally Dry, Fan and Auto), and the node captures each frame as raw timings (`capture` with `"ac": true`). Keys are `off` or `<mode>-<temp>-<fan>`.
- **Same path as other commands.** With "control by learned codes" on, a command still goes through the Safety Layer exactly as before. Only the last step changes: the gateway sends the learned frame (`remote.send`) instead of a protocol command. A state that was not learned is refused with `NOT_LEARNED`. A fan speed that was not learned falls back to the `auto` frame of the same mode and temperature.
- **Safer remote handling.**
  - While the node is capturing, it never publishes `ir_event`.
  - The gateway ignores remote events whose temperature is outside 16–30 °C and marks the state uncertain instead.

## Consequences
- Any AC that uses a 38 kHz IR remote can be controlled at the learned states. Compressor protection, schedules and history keep working.
- Learning takes about 16 presses (Off plus Cool 16–30), and 15 more for each extra mode.
- Remotes that put a clock or toggle bits in the frame may not replay correctly. "Bật thử" after learning shows whether it works.

## Alternatives considered
- Replaying single buttons as "other devices": no Safety Layer and no state tracking.
- Writing an encoder for the Casper protocol: the best result, but it needs analysis of many frames and was not possible before the defense.
