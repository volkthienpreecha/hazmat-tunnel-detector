# Timed Tunnel Trip Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add bounded normal entry, stopped turnaround and timed reverse exit.

**Architecture:** Extend the existing pure Motion state machine and pass duration
configuration through MotionNode. Reuse HTTP/UART commands, hardware adapters,
simulator and dashboard phase telemetry.

**Tech Stack:** MicroPython, CPython unittest, static JavaScript, Playwright.

**Spec:** docs/superpowers/specs/2026-12-02-timed-tunnel-trip-design.md

## Global Constraints

- Entry throttle 0.2; reverse -0.2; centered steering throughout autonomy.
- Default inspection_ms 5000; turnaround_ms 500; hazard ventilation 5000 ms.
- Reverse for elapsed entry time capped at inspection_ms; reverse remains opt-in.
- Preserve safety stops, hardware configuration inhibit and fan ownership.
- No flashing, physical activation, push, merge or deployment.

## Review Focus

- Delayed first update must not count time before any forward output as travel.
- Zero entry travel must finish without a reverse pulse.
- A hazard first arriving during normal turnaround must get ventilation time.
- Repeated inspect commands must not reset any active phase timer.
- Invalid durations (including booleans and NaN) must fail before actuator setup.

### Task 1: Timed mission, integration and operating instructions

**Files:** Modify firmware/shared/control.py, firmware/shared/runtime.py,
firmware/config.example.json, simulator/server.py, tests/test_core.py,
dashboard/app.js, dashboard/index.html, README.md, docs/protocol.md,
docs/bench-test.md and docs/verification.md. Create tests/test_mission.py and
docs/repository-audit-2026-12-02.md.

**Interfaces:** Consumes Motion.command/update/snapshot and MotionNode.step.
Produces Motion(allow_retreat=False, inspection_ms=5000, turnaround_ms=500)
with phases inspect, turnaround, ventilate, retreat and finished. Duration
parameters are integer milliseconds: inspection 1..120000, turnaround 100..10000.
Simulation accepts the same optional duration arguments for deterministic tests.

- [x] Write deterministic tests for normal completion, early hazard, retreat
  disabled, first-output timing, zero travel, turnaround hazard, command
  rejection, rollover, duration validation and faults in every active phase.
- [x] Run python3 -m unittest discover -s tests -p test_mission.py -v; expect
  failures for missing duration arguments and missing bounded transitions.
- [x] Implement timing and phase changes; track first forward output time and
  freeze the return duration when entry stops. Reject inspect outside manual.
- [x] Wire duration configuration to MotionNode and simulator; validate before
  Hardware initializes GPIO; update obsolete fixed-two-second regression.
- [x] Add two-node normal-trip and early-hazard integration checks.
- [x] Run python3 -m unittest discover -s tests -v; expect all tests passing.
- [x] Update dashboard descriptions, README, protocol, bench checklist, audit and
  verification evidence to describe the approved behavior and hardware limits.
- [x] Build both firmware packages; compile Python and check JS syntax; run the
  existing browser suite plus a browser-observed normal full trip with reverse.
- [x] Commit the tested change locally; task verification is the Python suite.

## Final verification and review

- [x] One fresh whole-branch review against the spec and Review Focus.
- [x] Reproduce and repair important findings with failing tests, then green suite.
- [x] Record verified project lessons and one bounded consolidation pass.
- [x] Leave the completed local branch for the user, without publication.
