# Continuous control implementation

Spec: docs/history/specs/2026-12-07-control-stream.md

Global constraints: leave changes uncommitted; preserve all actuator configuration,
encryption, emergency stop, reversal protection, and watchdog. Both board backups
must precede deployment. Source baseline 20caf4b includes a separate pending local
legacy-handshake fix; preserve it. Work inline; one fresh final code review.

1. Write regressions for stream validation/authentication/replay, complete held
   controls, local 500 ms timeout, independent telemetry, sensor faults, and safe
   reboot/stop. Run RED, implement pure protocol/core in shared/stream.py.
2. Add selectable shared/stream_apps.py runtime and package both modules. Reuse
   existing hardware/sensor/codec components without modifying actuator limits.
   Verify production/bench packages and maintained legacy tests.
3. Add local stream browser controls and bridge framing/routes. Test held W across
   missing telemetry, gradual retained steering, centre, key release, blur,
   disconnect, stale/invalid/queued frames, emergency stop and explicit reset.
   Keep legacy/cloud UI paths selectable and existing cards/charts intact.
4. Review exact uncommitted patch, repair important findings, run Python/cloud
   and new browser integration tests. Stage packages and verify file hashes.
5. Back up gateway then rover; deploy rover then gateway with the user's cable
   swaps. Hardware settings byte-identical except selected network mode. Start
   local app in stream mode; passively verify firmware identity, telemetry and
   command sequence reporting, then user performs motion acceptance. Do not commit.

Review focus: no old command replay after host/peer restart; no gateway-generated
renewals; final key-up supersedes queued forward; sensor stalls cannot consume
the radio loop indefinitely; no startup outputs; mixed firmware visibly rejected.

Completion: both boards were backed up and selectively deployed with file-hash
verification. The final Python suite has 326 passing tests; dashboard API,
transport, graph and continuous-control browser checks pass. On December 7 the
operator reported continuous, responsive hardware operation and authorized
semantic commits, ending the original hold on commits. The persistent reset
recorder was also deployed without changing hardware settings.
