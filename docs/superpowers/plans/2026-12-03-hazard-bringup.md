# Hazard sensor bringup and integration implementation plan

> Execution: Superpowers executing-plans inline for the coupled config/Hardware/Gateway/runtime/dashboard changes, with one fresh final whole-change review. Research-only subagent supplies primary hardware references. Existing codex checkout reused; no user changes to overwrite.

Spec: docs/superpowers/specs/2026-12-03-hazard-bringup.md

## Global constraints
No Motion/actuator activation, no fake gas data while its5V rail is unpowered, no fan pin initialization while absent, backups before persistent deployment. Preserve UART protocol safeguards and current cloud/hosted UI. Physical sensor tests may run early in RAM after backup and user power clarification.

### Task 1: Implement Hazard diagnostics, remote range and deploy the stationary build

Interfaces: SensorReader -> Hardware individual value/status/age; Gateway -> local dashboard and UART age/validity; MotionNode -> explicit remote-range Motion guard; telemetry publisher -> optional distance feed; manifests/bench scripts/configs agree. No independent implementation task shares these interfaces.

1. Write regression tests for diagnostic confirmation and no-output startup with missing gas/fan, per-sensor errors/freshness, gas power gate/divider voltage, ultrasonic timeout handling, isolated movement rejection, remote distance age/invalid/obstacle/session/replay behavior, legacy fault guards and cloud rate/feed extension. Observe RED.
2. Implement scoped adapters/mode and standalone tests, update configs and dashboard/production telemetry validation. Observe GREEN for new and all existing tests. Avoid production readiness relaxation.
3. Package nine+ bench/production builds; verify no secrets and off confirmation defaults. Run Python/JS checks and browser stationary/legacy control checks. Back up board, run bounded sensors, deploy Hazard diagnostic only, verify live readings and API/UI controls disabled. Ask user to move target/warm probe once ready; record real observations or concrete physical limitations.
4. Commit, task-done, fresh whole-change review and one RED/GREEN repair wave for material findings; commit/push under existing authorization, verify remote. Rebuild/redeploy any repaired diagnostic code and preserve original backup. Save scoped verified evidence and bounded consolidation.

Expected: truthful independent local dashboard with Motion absent; absent gas/fan do not crash diagnostics; production cannot arm with stale/invalid remote clearance. Cloud feature software-tested; live cloud requires real credentials/network and hardware state.

## Review Focus
Diagnostic mode must never emit motion commands or initialize absent fan/gas. Validate strict booleans/pins and production prerequisites before GPIO. Partial sensor faults must not erase healthy values or refresh cached values falsely. UART source-age plus receiver-age, replay/session reset and mode migration must fail closed; zero/missing/NaN distances never permit movement. Bound echo waits and ensure sensing/HTTP/UART watchdog margins. Keep local freshness separate from peer freshness, per-sensor statuses truthful; all movement UI/backend locked in diagnostics. Cloud must omit stale/unpowered values, publish appropriate fan state/rate and remain isolated. Backup/private-config packaging and actual physical evidence must be accurate.
