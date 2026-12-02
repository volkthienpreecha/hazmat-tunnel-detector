# Timed tunnel entry and reverse demo

Status: approved by the user on 2026-12-02; implementation authorized in this chat.

## Intent

Extend the existing MicroPython motion controller so a normal inspection also
ends with a bounded reverse exit. Reuse the UART gateway, steering servo,
H-bridge adapters and Start inspection control. This is a small software change.

## Approaches

- Selected by the user: timed straight entry and reverse using existing hardware.
  It needs no new sensors, but cannot measure distance or arrival at the entrance.
- Position-based return: add encoder/position feedback and rear clearance sensing.
  This needs confirmed hardware and a separate control design.

## Proposed behavior

1. Operator aligns the car with a straight clear mock tunnel, arms it and selects
   Start inspection. The car centers steering and drives at throttle 0.2.
2. Entry lasts at most `inspection_ms` (proposed default 5000 ms).
3. Normal completion stops for `turnaround_ms` (default 500 ms). A warning or
   danger instead stops for the existing 5000 ms ventilation period; the hazard
   controller continues to own fan operation.
4. With `allow_clear_path_retreat: true`, reverse at throttle -0.2 for the elapsed
   entry time, capped at `inspection_ms`, then stop and disarm. This prevents an
   early hazard from requesting the full return duration. With retreat disabled,
   finish stopped without reversing.
5. An obstacle, invalid sensor, stale peer, tilt/power limit or emergency stop
   stops and disarms the trip. A front obstacle prevents entry; during reverse
   the front range reading must remain valid but does not establish rear clearance.
6. A second inspect or manual-drive command cannot restart an active trip or
   extend its timers. Recovery requires an explicit new arm/start sequence.

## Constraints and checks

No physical motor activation or flashing is part of this software change. Board
model, pins, gas sensor and fan/driver models remain unconfirmed. Defaults remain
inhibited for unconfigured hardware and reverse remains opt-in.

Use wrap-safe timing, reject invalid duration configuration, and expose the
mission phase through existing telemetry. Verify normal and early-hazard trips,
retreat disabled, timer rollover, repeated start rejection, emergency stop and
faults in every phase using deterministic control and two-node simulator tests.
Update configuration, protocol/bench instructions and the verification record.

Builder choices: keep MicroPython and existing HTTP/UART command names; no
dashboard redesign, mapping, wall following or automatic steering correction.
