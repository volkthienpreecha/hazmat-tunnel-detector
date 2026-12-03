# Protocol v1

UART: 115200 baud, 8N1, crossed TX/RX and common ground, 3.3 V logic. Each frame
is a UTF-8 JSON object ending in LF. Maximum encoded frame is 1024 bytes including
LF. Malformed/oversized frames discard through the next newline.

```json
{"v":1,"kind":"telemetry","session":"random-boot-id","seq":12,"data":{"hazard":"normal"}}
```

Kinds: hello, heartbeat, telemetry, arm, drive, inspect, stop, reset, ack.
Sequence is increasing per boot session, integer 0..2147483646. New sessions
require hello once a receiver has a session; periodically repeated hello allows
staggered startup. Session changes disarm the receiver. Retired sessions remain
rejected, with eight changes permitted per receiver boot to bound memory.
Restart after exhausting this limit. UART is not an authenticated physical bus.

Hazard-to-motion telemetry includes `hazard` (warming, normal, warning, danger,
fault). Motion-to-hazard includes distance_cm, tilt_deg, voltage, current_a,
acceleration_g, gyro_dps when available, and motion state including validated
retreat_enabled, motion_mode and manual_throttle_limit. The current timed_demo
has no motion sensors: distance_cm, tilt_deg, voltage and current_a are null,
and motion_sensor_status is not_installed. The gateway reports top-level
motion_mode as null until fresh recognized sensor_guarded/timed_demo telemetry
arrives. Unknown or stale capabilities block arm/drive/inspect; stop remains available. The gateway reports reverse capability as unknown
(null) until fresh motion telemetry supplies it; its own local config is not
the authority for the motion board. Ack includes original frame seq,
accepted and motion state. Gateway displays board telemetry, not optimistic
command results. HTTP command response `queued` is not a board acknowledgment.

Telemetry is scheduled every 200 ms; a hello replaces one periodically.
Motion requires fresh hazard telemetry within 1000 ms. Only valid hazard telemetry
renews peer health; heartbeat alone never renews a drive lease. Manual commands
have a separate 500 ms lease. Pending actuator commands expire in the sender
within 200 ms. Stop preempts buffered telemetry/commands and resynchronizes any
partial frame before sending. Invalid frames never renew permissions.

Motion command data:
- drive: timed_demo throttle -0.2..0.2; sensor_guarded throttle -0.5..0.5.
  Steering -1..1, finite numbers, no booleans. Values outside the selected mode
  halt/disarm the motion controller rather than silently increasing its cap.
- arm / inspect / stop / reset: empty object.
- stop latches; reset requires healthy normal inputs and leaves motion disarmed.
- inspect requires the armed manual phase; repeats during a trip are rejected.
  It drives straight at throttle 0.2 for inspection_ms (default 5000), stops in
  turnaround for turnaround_ms (default 500), then retreats at -0.2 only when a
  clear path was explicitly enabled. Reverse duration is elapsed entry time,
  capped at inspection_ms. Timing starts with the first forward output.
  A warning/danger in inspect or turnaround enters ventilate for 5000 ms before
  retreat; zero entry time never causes a reverse pulse. Finished disarms.
  Timed_demo entry is capped at5000ms and requires explicit local confirmation.
  It has no obstacle/tilt/battery/current protections and never supplies fake
  measurements. Sensor_guarded retains front-obstacle stops and valid
  ultrasonic/IMU/INA219 data, including tilt and power limits; neither mode has
  rear sensing or measured position. Autonomous phases do not require manual
  renewal. Both modes stop/disarm on peer loss, gas/temperature fault or estop.

## Same-origin HTTP API

GET `/api/state`: aggregated measurements, mode, age, controller state and event
history (40 entries). All data is on the local AP; no CORS or cloud dependency.

POST `/api/command`, JSON `{"action":"drive","payload":{"throttle":0.2,"steering":0}}`.
Headers: Content-Type application/json, X-Operator-Token, X-Operator-Session
(random tab ID), X-Command-Seq (strictly increasing per tab). Request ordering
rejects delayed older commands after release/stop. At most eight tab sessions per
gateway boot; restart if exhausted. One operator lease of 2000 ms arbitrates
clients. Stop is permitted to any authenticated operator regardless of lease.

POST `/api/scenario`, JSON `{"scenario":"gas"}`: simulator-only fault injection.
Other scenarios: normal, heat, obstacle, tilt, power, sensor_fault, peer_loss.
Use simulator token `demo-token`; hardware requires generated credentials.

HTTP: 4 concurrent clients, 4096-byte headers, 2048-byte bodies, 2 second total
request timeout. No chunked encoding. Static asset paths are allowlisted and
streamed in 1024-byte chunks. Cross-origin browser commands are rejected.
Local HTTP is unencrypted; use only on the isolated password-protected demo AP.
