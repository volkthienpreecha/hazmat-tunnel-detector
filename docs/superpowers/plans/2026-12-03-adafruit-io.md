# Adafruit IO Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Hazard-only cloud telemetry with offline-safe local control.
**Architecture:** Optional telemetry component consumes Gateway.state snapshots; isolated network work publishes four feeds at 10-second cadence. Existing AP and UART stay active.
**Tech Stack:** MicroPython ESP32-S3, Python unittest, MQTT/TLS or HTTPS.
**Spec:** docs/superpowers/specs/2026-12-03-adafruit-io.md

## Global Constraints
- Only Hazard ESP32 communicates with Adafruit IO.
- Preserve UART, protected AP dashboard, hazard monitoring and motion timeouts.
- Cloud DNS, connections, failures and reconnects cannot block the safety loop.
- Publish gas-level, temperature, hazard-status and fan-status every 10000 ms when online; no replay bursts.
- Secrets only in ignored local config; never commit secrets.
- Preserve MicroPython compatibility and physical confirmation flags; no flashing/actuation.

## Review Focus
- Stalled DNS/TLS and unavailable Wi-Fi must leave gateway and UART stepping.
- Failed authentication must back off without exposing credentials.
- Fault/warming/invalid sensors must not become healthy cloud readings.
- AP remains protected and available with STA configured or disconnected.
- Packaging must reject secrets in public templates and include required telemetry files.

### Task 1: Implement, integrate and document telemetry

**Files:** Create firmware/shared/telemetry.py, tests/test_telemetry.py and docs/adafruit-io.md; modify firmware/shared/apps.py, firmware/shared/wifi.py, configuration templates, tools/package_firmware.py and README.md as needed.
**Interfaces:** Consume Gateway.state() dictionary containing gas_raw, temperature_c, hazard, fan. Introduce optional local cloud configuration with a documented schema and an injectable transport for host verification. Motion entrypoint never starts cloud.

- [ ] Write failing tests for cadence, role isolation, retries, stalled worker independence, latest snapshot, missing sensors, AP+STA and credential packaging.
- [ ] Run focused tests and observe failure before implementation.
- [ ] Implement minimal cloud component and Hazard runtime integration. Verify upstream MicroPython network blocking/GIL assumptions and record precise limitations.
- [ ] Run full unittest discovery, syntax checks and all firmware package variants. Test failure cases with fakes without network secrets.
- [ ] Document exact account/feed/configuration/upload procedure and bench evidence required for live IoT, including Wi-Fi loss while UART/motion timeouts run.
- [ ] Commit explicit source/test/doc paths only; report evidence and limitations to controller.
