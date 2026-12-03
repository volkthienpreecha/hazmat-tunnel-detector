# Verification record

## Diagram-only inventory alignment (base cd02c5a)

The user prioritizes the supplied diagram and explicitly confirms no ultrasonic/IMU/INA219 is present. Current configuration supersedes the earlier dual-channel/GPIO14 assumptions; see `docs/superpowers/specs/2026-12-02-diagram-only-spec.md`.

- `python3 -m unittest discover -s tests -q`: 98 passing tests after final review repairs. New adapter/mode regressions were observed RED before implementation. Shared channel A and hardwired standby do not allocate GPIO14 or channel B. Tests cover mixed-layout rejection before writes, shared inversion/limit, invalid independent commands stopping output, reversal delay, PWM/setup cleanup and bounded shared bench pulse.
- Explicit timed-demo configuration requires its local confirmation, at most5s entry and manual20% limit. Real Hardware+MotionNode tests verify startup without absent sensors, null telemetry, full bounded trip, hazard ventilation, peer timeout, read error, manual expiry and latched estop. Legacy missing-sensor failure and guarded tests remain green. Optional reverse still uses elapsed entry time and is disabled in public profiles.
- Browser acceptance against `python3 -m simulator.server --timed-demo --allow-retreat` passed: full trip/reverse, hazard/fan/estop, manual hold/release, desktop/mobile, no console errors. Additional assertions check visible missing-protection notice, four `Not installed` diagnostics/null measurements, disabled unsupported scenarios and20% manual limit. Desktop screenshot inspected visually. The same full browser suite also passed in legacy sensor-guarded mode on port8081.
- Python compilation, JavaScript syntax and diff whitespace checks passed. Nine fresh packages built/inspected in ignored `artifacts/diagram-only-final`, matching source with no private configs and all physical/bench/demo confirmations false. Both variants use the valid Feather GPIO map; classic ESP32 numbers in the drawing remain incompatible.
- Fresh review fixes: shared topology requires explicit hardwired standby and rejects stale per-side settings before GPIO writes; demo/shared reversal delay cannot be below100ms; gateway and dashboard require known fresh motion mode before motion-producing commands. Each software finding was reproduced RED then repaired GREEN, including the browser unknown-mode arming regression. Protocol and quick-start examples now match20% demo limits and unavailable sensors.
- No board upload, actuator activation, actual electrical measurement or calibration. The five pasted hardware checks remain: combined current and motor voltage, loaded5V stability, board/GPIO identity, MOSFET gate drive and battery/fuse/wire ratings. Raw2S motor VM, original divider margin and IRLZ44N3.3V switching are unverified hardware issues; software does not certify them safe.


## 2026-12-02 revised diagram integration

Supersedes the previous physical inventory for the new build. See `docs/superpowers/specs/2026-12-02-revised-diagram-spec.md` and `docs/diagram-corrections.md`.

- `python3 -m unittest discover -s tests -q`: 85 tests passing after final review repairs. New tests were observed failing before implementation for TB6612 standby and DS18B20 conversion, including a regression proving the 750ms wait starts after the conversion command completes.
- Adapter tests cover standby low before PWM setup, stop/fault/setup cleanup, reversal dead time, independent bounded bench operation, strict standby pin validation, DS conversion across tick rollover, cached in-flight values, stale conversion restart, CRC/error cache invalidation, missing/multiple/wrong-family probes, invalid/power-up temperature values and fan-on during pending temperature.
- Fresh final review found missing physical gas keys could restore demo thresholds and the DS driver scan filtered out unrelated 1-Wire devices. Both were reproduced RED then repaired GREEN: Hardware and Gateway share explicit physical threshold validation; raw OneWire scanning verifies a sole DS18B20 ROM and CRC before broadcast conversion. Both omitted threshold keys are tested independently, including values that would otherwise pass ordering checks. Corrected the remaining legacy EN-jumper note and provided an 800ms timed REPL example.
- Both board variants' revised public templates select TB6612FNG or DS18B20/MQ-2, retain false confirmation flags and require measured gas calibration and fan polarity. Legacy L298N/TMP36 tests remain green.
- Built and inspected nine packages in ignored `artifacts/revised-diagram-final-20261202`: motion, hazard and seven independent bench scripts. Each includes the new temperature module, has no private config and retains the template gates. Older artifacts are not updated and must not be treated as this build.
- Python compilation of firmware/tools, dashboard JavaScript syntax and `git diff --check` passed. Dashboard behavior is unchanged; this change does not repeat the earlier browser evidence as a new result.
- No USB upload, physical actuation, electrical measurement, calibration, solder inspection or real hardware validation was performed. Exact board revisions, motor/current and gate-drive suitability, module supply/transient behavior and required safety sensor availability still need the bench checklist.


## 2026-12-02 selected physical hardware adaptation

Base revision: c0ab3676d302f4a6cb3b689c0b06e6b34a434fed. The supplied implementation
spec is recorded in `docs/superpowers/specs/2026-12-02-final-hardware-spec.md`.

- `python3 -m unittest discover -s tests -q`: 75 passing tests. New hardware
  fakes exercise L298N direction/PWM, independent inversion, duty limits,
  nonblocking reversal and rollover, boot/setup/interrupt cleanup, conservative
  asymmetric servo calibration, fan polarity, reserved GPIO/display/I2C/ADC
  validation, independent sensor/test imports, gas thresholds/rail faults,
  configurable safety limits, AP retry/cold-start cleanup and startup failures.
- The suite includes existing two-node simulator/UART/mission/HTTP and stop
  regressions. It builds both production and all seven individual bring-up
  packages, validates correct role/boot contents and credential exclusion, and
  checks all four profile/role private config generation paths and overwrite
  refusal. New tests failed before the corresponding implementations/fixes.
- `npm run test:browser` against the reviewed reverse-enabled simulator passes
  the bounded normal trip, reverse exit, hazard/fan, emergency stop, manual
  hold/release, desktop/mobile layout and no browser errors.
- Python compilation and `git diff --check` pass. Dashboard source/interaction
  layout is unchanged. Network
  API names were checked against official ESP32 MicroPython 1.28 and 1.29 source.
- The regular/reverse Feather pin maps were checked against official Adafruit
  guides, schematics and upstream definitions. Both fit the full 13-signal motion
  arrangement without an expander or removed production sensor. Proposed pins
  remain physically unconfirmed; fan trigger polarity intentionally stays null.
- One independent whole-change review identified five important issues. Failing
  regressions reproduced PWM-stop failure, alarm clearing across an ADC fault,
  private-file packaging, AP enable/configuration compatibility and unconfirmed
  gas settings. One repair pass added latched output faults with independent
  direction shutdown/PWM detach, alarm-dwell retention, explicit distribution
  manifests, bounded AP fallback/interrupt/constructor cleanup, and null physical
  gas warmup/divider fields. The full suite is green; no minors were deferred.

These are host-side software checks, not measured electrical behavior. No board
files were erased/flashed, loads energized, battery/regulator ratings established,
sensor models identified or mechanical endpoints calibrated during this change.
See `docs/hardware.md` for unresolved facts and `docs/bench-test.md` for the
physical acceptance sequence. An open analog input can still float to plausible
values even though exact ADC rails now fault. External enable pull-downs and
verified power switching remain necessary across reset or controller failure.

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
