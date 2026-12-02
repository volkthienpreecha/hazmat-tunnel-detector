# Software verification record

## 2026-12-02 timed entry/exit update

- Baseline GitHub revision: 263fb0f5ceeb3b7c073fbb4237d7e2ab9e822915.
- New deterministic mission tests were run against the baseline and failed for
  the missing bounded trip, repeat-start protection and configuration checks.
- `python3 -m unittest discover -s tests -v`: 42 passing tests after the change,
  including normal/early-hazard trips through both simulated UART nodes, time
  rollover, zero entry travel, delayed first output, stale manual steering,
  turnaround hazards, duration validation and faults/stops in every phase.
- One independent whole-branch review found two material integration defects:
  dashboard reverse permission came from the wrong board, and a persistent
  hazard hid the completed phase before telemetry delivery. Both were reproduced
  with failing two-node regressions and fixed; finished remains disarmed and
  rearming is still denied during a hazard. No minor findings were deferred.
- `npm run test:browser` against `python3 -m simulator.server --allow-retreat`:
  passed normal Inspect -> Turnaround -> Retreat -> Finished, hazard/fan,
  emergency stop, manual hold/release, desktop/mobile and no browser errors.
  Chromium required execution outside this host's filesystem/process sandbox.
- Both reviewed board packages built to `artifacts/firmware/2026-12-02-motion`
  and `artifacts/firmware/2026-12-02-hazard`; Python compilation and dashboard JS syntax
  checks passed. No physical board has been flashed or actuators enabled.
- Thonny was inspected at the user's request. It reported unavailable saved
  port `/dev/cu.usbmodem2101`; a separate macOS device listing showed no USB serial
  device. Subsequent Thonny UI requests timed out. Connection and board identity
  require reconnection/confirmation before physical verification can continue.

Bounded consolidation: this task's evidence supports retaining mission-boundary
and mismatched-board-configuration regressions in this repository. The audit
describes the old unbounded behavior at its exact base revision; it is not a
claim about the corrected branch. Physical validation remains separate. No
cross-project policy, skill installation or automation changes are supported.

## Original system verification

Date: 2026-11-08. Hardware was not connected.

- `python3 -m unittest discover -s tests -v`: 26 passing tests covering framing,
  replay/session recovery, manual leases, obstacle/tilt/power input validation,
  hazard filtering, fan response, autonomous retreat and peer failure,
  UART backpressure/stop priority, old HTTP command ordering, sensor conversions
  and slow HTTP client isolation.
- `node tests/browser.mjs`: Chromium acceptance covers autonomous start, gas
  hazard -> stop/fan, emergency-stop latch, reset/rearm, manual hold/release,
  desktop/mobile width, horizontal overflow and JavaScript errors. Screenshot
  artifacts are local/CI outputs, not committed generated source.
- `PYTHONPYCACHEPREFIX=/tmp/hazmat-pycache python3 -m compileall -q firmware simulator tools`
  and `node --check dashboard/app.js`: Python/JS syntax checks.
- Both board filesystem packages built with `tools/package_firmware.py`.
- Fresh whole-system code review found four actionable defects. Regressions
  reproduced them before fixes: lost stop under telemetry, stale buffered drive,
  one-shot hello/startup deadlock, and rearm reviving a previous drive. All have
  executable coverage in `tests/test_transport.py`; HTTP ordering is in
  `tests/test_http.py`. No performance or certified-safety claims follow.

CPython compilation is not MicroPython-on-board validation. GPIO allocation,
ADC voltage accuracy, physical UART timing, display geometry, actual AP firmware
API, motor/servo direction, electrical limits, RF behavior, calibrated thresholds
and safe rear clearance remain unchecked. Use `docs/bench-test.md`.

Bounded consolidation: the independent review and regressions support keeping
transport backpressure, boot ordering, and stale-command tests together in this
project. They do not support a cross-project policy change. No global skill or
permission changes were made.
