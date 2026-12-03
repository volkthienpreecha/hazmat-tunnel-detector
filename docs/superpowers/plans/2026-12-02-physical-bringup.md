# Physical Hardware Bring-up Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Adapt existing rover firmware to the selected L298N, MG90S, fan and
Feather hardware, with independent operator-controlled bench tests.

**Architecture:** Keep the UART/control/dashboard architecture. Extract reusable
actuator and individual sensor adapters from Hardware; share them with manual
bring-up scripts. Add strict board profiles, bounded AP setup and guarded startup.
Implement inline because configuration, adapters and startup are tightly coupled;
use one independent whole-change review. No physical activation in this task.

**Tech Stack:** MicroPython 1.28/1.29 ESP32, CPython unittest hardware fakes.

**Spec:** docs/superpowers/specs/2026-12-02-final-hardware-spec.md

## Global Constraints

- Preserve 500ms manual expiry, 1000ms peer timeout, latching stop, all production
  sensors, existing UART framing, simulator compatibility and timed inspection.
- ENA/ENB 1kHz PWM; independent polarity and duty caps; default 100ms nonblocking
  reversal dead time. Manual limit remains .5 and autonomous throttle .2.
- Servo 50Hz; default min/center/max 1400/1500/1600us, calibrated asymmetric limits.
- Profiles use official regular/reverse TFT Feather exposed pins. Example pin
  maps are proposals; hardware_confirmed remains false. Unknown fan polarity null.
- Keep raw gas values, configurable ordered thresholds, warmup and hysteresis.
- No auto movement on bring-up import/boot; explicit bounded commands only.
- No Wi-Fi in boot/motion; hazard-only AP startup, two bounded attempts, no STA
  association. No credential publishing, no automatic flashing or motor activation.

## Review Focus

- Failures during the second PWM, sensor, UART, AP or listener setup must leave
  every already-created motor enable low, including exceptions before run loop.
- Rapid forward/stop/reverse and tick rollover must not bypass reversal dead time.
- Board aliases, power-enable pins and display conflicts must not free reserved
  pins when display is disabled or permit boolean GPIO numbers.
- Standalone tests must not arm production logic or require unrelated sensors.
- Packaging/configuration tools must never copy credentials or stale main.py
  into a supposedly independent test package.

### Task 1: Integrated physical adapters and bench workflow

**Files:** Modify firmware/shared/hardware.py, control.py, runtime.py,
firmware/hazard/gateway.py, both main.py files, config.example.json,
tools/package_firmware.py, README.md, docs/hardware.md, docs/bench-test.md,
docs/esp32-upload-checklist.md and docs/verification.md. Create shared boards.py,
actuators.py, sensors.py, wifi.py, apps.py; boot.py; bringup/*.py;
firmware/configs/*.json; tools/configure_board.py; tests hardware fakes and
actuator/config/network/startup/bringup/packaging coverage; docs/bringup.md.

**Interfaces:** validate_config(config) remains the production gate;
validate_pins(config,names) validates independent subsets. Board profile keys
adafruit_feather_esp32s3_tft and adafruit_feather_esp32s3_reverse_tft.
MotorChannel.request(throttle,now), stop(now); ServoOutput.set(normalized),
set_us(pulse); FanOutput.set(on). SensorReader.read(name) reads one sensor.
Hardware.read/apply/safe remain simulator-facing interfaces; apply uses ticks_ms.
start_ap(config,network_module=None,clock=None) returns active AP or raises after
cleanup. motion_main/hazard_main use try/finally around all setup.
Bring-up functions accept explicit config and import machine only on invocation.

- [ ] Write failing host-side tests with deterministic fake Pin/PWM/ADC/I2C/time
  for direction, polarity, clamping, startup failure, reversal, servo/fan, profile
  conflicts, subset sensors, configurable safety/gas thresholds and packaging.
- [ ] Run focused tests; expect missing-adapter/config/startup failures.
- [ ] Implement smallest shared adapters and strict configuration validation;
  preserve all existing controller interfaces and tests.
- [ ] Add independent explicit-command scripts and safe networking/startup.
- [ ] Run full Python suite and all production/bring-up package checks; expect
  all passing, no credentials included, no import-triggered activation.
- [ ] Update hardware inventory, exact variant wiring worksheet, power diagram,
  calibration and flashing/restore steps with unresolved physical facts.
- [ ] Compile/check source and exercise simulator integration; browser only if
  dashboard behavior changes. Commit verified implementation locally.

## Final gates

- [ ] One fresh whole-change review, fix material findings with RED→GREEN tests.
- [ ] Record verified project lessons and one bounded consolidation pass.
- [ ] Report exact checks and unresolved hardware conditions without declaring
  the assembly physically verified.
