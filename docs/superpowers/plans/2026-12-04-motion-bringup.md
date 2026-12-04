# Motion Bring-up Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** USB-only Motion diagnostics and safe two-board UART with reproducible evidence.
**Architecture:** Explicit communication-only bench option bypasses actuator creation; real Peer framing remains shared. Standalone disconnected signal probes are separately packaged.
**Tech Stack:** MicroPython1.28/1.29, Python unittest, mpremote, existing web tests.
**Spec:** docs/superpowers/specs/2026-12-04-motion-bringup.md

## Global Constraints
- No movement, hardware/bench confirmations remain false; preserve Hazard credentials and sensing.
- PWM5, AIN1=9, AIN2=10, servo18, TX1/RX2, UART115200.
- Backups before writes; maintain production watchdogs, stops, freshness and framing.

## Review Focus
- Malformed/unknown bench selectors must fail before GPIO.
- Bench arm/drive/reset must never enter the production controller.
- Stale/restarted peers must not remain reported connected.
- Signal setup/interrupt failures must leave every selected output low.
- Hazard unavailable gas must not become normal or permit operator commands.

### Task 1: Communication-only runtime and regression protection
**Files:** shared/bench.py (new), shared/apps.py, hardware.py, gateway.py, tools/package_firmware.py, tests/test_motion_bringup.py.
**Interfaces:** `validate_bench(c)`; `MotionBenchNode(c, peer).step(now)`; production `Peer`, Gateway state and existing sensor facade.
- [ ] Write failing tests: zero GPIO construction, invalid selectors, negative arm/drive/reset acks, safe stop ack, Gateway bidirectional link/freshness/restarts, existing diagnostics isolation.
- [ ] Run `python3 -m unittest discover -s tests -p test_motion_bringup.py` and observe expected missing behavior.
- [ ] Implement isolated runtime, optional diagnostic UART, explicit manifest entries.
- [ ] Run full Python suite.

### Task 2: Disconnected signal tests
**Files:** firmware/bringup/signal_test.py, tools/package_firmware.py, tests/test_motion_bringup.py.
**Interfaces:** `SignalTest(..., loads_disconnected=True)`; `motor_pwm(duty, duration_ms)`, `direction(sign,duration_ms)`, `servo(pulse_us,duration_ms)`.
- [ ] Write failing tests for exact selected pins/frequencies, bounds, no confirmation mutation, interrupts and setup cleanup.
- [ ] Implement inert construction and bounded signal methods with final cleanup.
- [ ] Run full Python suite and package all new paths.

### Task 3: Device deployment and evidence
**Files:** docs/motion-bringup-results.md, docs/motion-deployment.md, ignored artifacts/motion-bringup-20261204.
- [ ] Identify USB IDs, inspect private Motion boot, checksum both filesystem backups before writes.
- [ ] Package and upload Motion bench main last, checksum every deployed file.
- [ ] Package Hazard communication bench preserving all private settings; back up first and checksum changes.
- [ ] Exercise real production-format UART telemetry and stop acknowledgments, no actuator messages; verify local state and cloud support.
- [ ] Run appropriate host/web checks, independent final review, record actual results and electrical blockers.
