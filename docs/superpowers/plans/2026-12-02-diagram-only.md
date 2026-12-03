# Match the diagram-only hardware

Spec: docs/superpowers/specs/2026-12-02-diagram-only-spec.md
Execution: inline tightly coupled task with one fresh final review; existing codex checkout and standing commit/push authorization.

## Global constraints
No physical upload/activation, no impossible S3 GPIOs, no fabricated motion readings, preserve guarded mode and existing mission fault semantics. Explicit diagram mode and confirmations; no unverified electrical sign-off.

### Task 1: Match propulsion and timed demonstration to available hardware

Interfaces: shared motor layout validation and pin selection used by Hardware, MotorBank, MotorTest; explicit motion mode consumed by Hardware, MotionNode, Motion and dashboard; configs/docs/packages agree.

1. Add meaningful RED regressions for a single TB channel with hardwired standby, invalid mixed layouts, setup/command cleanup and reversal, independent shared-drive test, demo-only startup without absent sensor probes, explicit confirmation and5s bounds, unavailable telemetry, node two-board mission/hazard/timeout/estop and guarded-mode regressions.
   Expected: unsupported layout/mode tests fail before code.
2. Implement adapters and explicit timed-demo path; update templates and current guides to the user's selected topology and inventory, list unavoidable pin/power corrections and the five pasted hardware checks. No GPIO STBY under hardwired mode.
   Expected: new and existing suites green, no physical activity and no false readings.
3. Generate nine fresh package sets; check source matches/gates/private config exclusion. Run host suite, compilation, JS syntax and relevant browser demo-mode display/control check.
   Expected: controls remain bounded; capabilities visible before arming; no missing-sensor startup dependence for diagram-only mode.
4. Commit, task-done, fresh whole-change review, one RED/GREEN repair wave if needed, then push and verify main SHA under standing authorization.
   Expected: complete verified change, no important unresolved findings; measurements still pending.

## Review Focus
Hardwired STBY must never be driven; parallel motors cannot be independently commanded. Mixed pin/config layouts must reject before GPIO writes. Sensorless mode must be explicit, bounded and visible, with missing telemetry null, guarded mode still fail-closed, hazard/peer/manual expiry/reset/estop behavior unchanged, no read-error bypass. Browser must not imply obstacle/power protection. Physical checks include combined stall current and no PWM-as-voltage-safety claim. Config/bringup/docs must agree on mode, pins and limits.
