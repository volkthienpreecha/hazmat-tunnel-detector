# Configurable Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Set timing in the local dashboard and run a bounded autonomous demo after physical acceptance.
**Architecture:** Existing inspect command gains strictly validated per-run timing. Motion owns timers and advertises capability; Gateway validates fresh capabilities; browser edits seconds without acquiring physical permissions.
**Tech Stack:** MicroPython, Python unittest/simulator, existing vanilla JS dashboard/Playwright.
**Spec:** docs/superpowers/specs/2026-12-04-configurable-demo.md

## Global Constraints
- Existing hardware/bench/reverse flags remainfalse and installed devices stay in safe bench mode.
- No boot-start movement; preserve peer1000ms/manual500ms/queued200ms/WDT2000ms/reversal100ms limits.
- Legacy empty inspection retains existing5snon-sensor-guarded cap. Explicit prepared profile defaults8s/5s,max10s/30s.

## Review Focus
- Old firmware silently ignoring new payload: require fresh advertised capabilities at Gateway/UI.
- Crafted timing, bool/NaN/unknown keys or return enablement: reject at both board boundaries.
- Active mission timing edits and reboot/stale retries: no timer reset or auto resume.
- Hazard during dwell: stop and retain at least5sventilation.
- Telemetry expansion: real hardware-format packet stays within1024bytes.

### Task1: Controller/runtime/gateway timing contract
**Files:** shared/control.py, runtime.py, hardware.py, hazard/gateway.py, Motion configtemplates, tests/test_demo_timing.py.
**Interfaces:** validated `demo_timing` options, strict inspect request, Motion snapshot timing and remaining_ms; Gateway carries only fresh capabilities.
- [ ] Write failing tests for8/5/8normal sequence, reverseoff, legacycap, malformedvalues/flags, active-change rejection, hazard pause, stop/timeouts/rollover, protocolroundtrip andframesize.
- [ ] Run targeted RED; implement minimal controller, runtime config and Gateway checks.
- [ ] Run full Python suite.

### Task2: Local dashboard controls and runnable preparation
**Files:** dashboard/index.html, app.js, style.css; simulator/server.py; tests/demo-browser.mjs; docs/demo-setup.md.
**Interfaces:** board snapshotdemo_timing, per-runinspectpayload, acceptedrun/countdown and existing operator gating.
- [ ] Write failing browser checks for setting8/5, optionalreturngated, start/fieldlock/countdown/stop andstale/diagnostic states on desktop/mobile.
- [ ] Implement timingcontrols and safe localstoragevalues. Add simulator demo profile option using real UART path.
- [ ] Run existing and new relevant browser suites, package production andsignalpaths; independent final review and repaironce.
- [ ] Produce editable production preparation and exact run instructions; installedsafehardwareunchanged; record evidence andmemory.

## Execution record

Task1 completed: strict profiles/requests, board-owned timers, legacy compatibility, fresh Gateway checks, templates, runtime and package manifest. Host145tests green.
Task2 implemented: seconds controls, accepted-run display, countdown, local time persistence, simulator profile, prepared packages and instructions. Independent review completed; four findings repaired with failing regressions. Final browser checks recorded in the task ledger.
