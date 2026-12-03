# Revised diagram implementation

Spec: docs/superpowers/specs/2026-12-02-revised-diagram-spec.md

Execution: inline for the coupled hardware/config/package interfaces, one fresh final review. Existing isolated codex branch; standing user authorization covers commit/push, no board flashing.

## Global constraints
Retain fail-closed safety and independent bringup. Both Feather variants remain explicit. No credentials or hardware confirmation in public files. No physical actuation.

### Task 1: Integrate the corrected diagram

Interfaces: MotorBank and SensorReader feed unchanged Hardware/read/apply APIs; profile pins, public configs, package manifest and documentation must agree.

1. Write regressions for TB standby, DS18B20 asynchronous conversion, stale/fault/ROM paths, valid templates and legacy compatibility; run them.
   Expected: new functionality tests fail before implementation.
2. Implement explicit TB standby and DS18B20; update role-aware validation and bench subsets. Correct templates and docs together.
   Expected: new regressions and existing tests pass; imports perform no hardware activation.
3. Generate both production and all independent bench packages in a new ignored artifact directory; inspect manifests and template gates.
   Expected: no local credentials, new temperature module included, no automatic bench activation.
4. Commit, run task-done with python3 -m unittest discover -s tests -q and fresh final review of base..HEAD. Repair Important/Critical findings in one RED/GREEN wave, commit and push under standing authorization.
   Expected: green suite, no unresolved important findings, GitHub main equals HEAD.

## Review Focus
Check stale DS conversion, probe reconnect/power-up 85C, multi-ROM ambiguity, exception cleanup, standby assertion timing and hard high conflicts, physical power/divider assumptions, template reachability, legacy compatibility and remaining required sensors omitted from the diagram. Hardware electrical behavior is not established by host tests.
