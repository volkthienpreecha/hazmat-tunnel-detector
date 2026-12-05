# Local live ESP-NOW dashboard implementation plan

> **For agentic workers:** Use superpowers:executing-plans for this coupled, small change; one fresh final review of its diff.

**Goal:** Show all actual sensor readings on the localhost operator dashboard without Vercel, Adafruit IO or internet.
**Architecture:** The existing laptop serial bridge serves a read-only `/api/state` snapshot from its latest authenticated gateway telemetry. Local HTML selects local mode, 200ms bounded polling and fast stale rendering; the hosted cloud mode retains its existing API/cadence. Control sessions, firmware, watchdogs and motor flags are unchanged.
**Tech Stack:** Existing stdlib Python bridge, vanilla JS, unittest and Chromium.
**Spec:** User's explicit choice: use local dashboard for live sensors and movement controls; Vercel unnecessary for the demo.

## Global constraints
- No actuator enablement, firmware upload or hardware confirmation changes.
- Local snapshot validity includes radio roundtrip plus bridge age; never refresh an old sample's age when serving another HTTP request.
- Source temperature age <=2000ms; gas/distance <=500ms; link age <500ms. Missing values stay unavailable; MQ-2 remains raw/uncalibrated.
- `/api/state` is read-only and grants no control lease. Existing localhost Host/Origin checks remain. Internet and cloud keys are unnecessary.
- Keep optional cloud logging and hosted dashboard source available; stop the existing cloud-enabled bridge and restart without its optional publisher for the chosen demo.

## Review focus
- Repeated HTTP requests cannot relabel frozen data fresh.
- Delayed/overlapping requests cannot keep old samples displayed.
- Null, stale, invalid or missing individual sensors remain distinct from a lost radio link.
- Main-card polling must never write serial, connect controls, arm, reset or move.
- The local HTML identifies its source and the hosted cloud mode retains its original behavior.

### Task 1: Read-only local snapshot
- [ ] Add failing tests for real mapped values, source ages/expiry, unknown values and stale radio/bridge state; assert no serial writes.
- [ ] Implement `local_state(bridge, now, wall_now)` and serve it from `/api/state`; label/inject local mode in the bridge HTML.
- [ ] Run focused tests, then full Python suite.

### Task 2: Fast local cards and handoff
- [ ] Add Chromium tests for 200ms updates, source labels, client-side stale expiry, missing sensors, no overlapping requests and no control writes.
- [ ] Support local snapshots and their explicit expiry in `cloud/app.js`, preserving cloud mode and its cadence.
- [ ] Verify all cloud/USB browser regressions, restart the bridge without cloud publishing, measure actual local sample cadence and inspect actual UI with Arm/Start disabled.
- [ ] One independent review of this change, repair evidenced findings, update docs/ledger, commit/push under existing authorization. No Vercel deletion or new cloud resources.
