# Final dual-channel rover bring-up

User explicitly requests running both ESP32s, individual sensor/fan/servo/motor tests, local browser control, and cloud checks after backups. Preserve defaults that disable propulsion and do not run all actuators together during initial testing.

## Confirmed wiring and evidence boundaries
- Channel A: PWMA16, AIN1=17, AIN2=18; channel B: PWMB8, BIN1=14, BIN2=15. Logical left/right map to A/B pending observed wheel identity/polarity.
- Servo35/MOSI, TFT disabled; fan MOSFET D9/GPIO9; sensors5/6/11/12 retained.
- User confirms STBY physically tied to3.3V under reset. No standby GPIO; GPIO14 belongs toBIN1. Firmware cannot claim a GPIO standby cutoff with this wiring.
- User reports buck output5V, motor supply7.4V, motors 'around7.4V', wheelsraised/steeringfree. Fuse/common-ground/USB-power-isolation and exact rating confirmation requested before powered actuator pulses. Unknown current/loaded/full-charge battery behavior remain unverified.
- Fresh current filesystem backups completed before writes: rover981ac35files on cu.usbmodem101; gatewayae46430files on cu.usbmodem2101. Port suffix changed again. Private backups/hashes ignored.

## Implementation
1. Replace only combined-rover motor profile with exact dual-channel pin map and hardwired-highSTBY. Keep generic/legacy shared-channel adapters available. Defaultbench initializes no actuators and all public/private hardware flags remainfalse until actual verification.
2. Existing normal operator fan force-on/auto remains; user cannot suppress automatic demand. Add an explicitly selected fan-only bench mode after actual fan power/wiring confirmation: no motor/servo GPIO creation, bounded5s command, fresh receiver permit + operator lease, off at timeout/disarm/estop/link loss. It advertises fan command capability using existing commanded_only sensor status; other bench actions remain rejected. Normalproduction interlocks unchanged.
3. Keep normal production motion gated by actual power/wiring/range/standby/gas/fan confirmations. Never invent gas calibration or mark sensor unavailable as normal simply to enable driving.
4. Standalone hardware tests are finite RAM/REPL commands, one actuator at a time, ≤20% motor request and short raised-wheel pulses. GPIO/PWM command acceptance is separate from user-observed wheel/servo/fan behavior.

## Validation and delivery
TDD pin conflicts/default-inertness/dual-channel routing/fan-onlylease+timeout+noarm/noothers, all existing suites and browser fan controls. Deploy sensor-onlybench first with file hashes/mainlast and preserved private credentials. Verify actual sensors/ESP-NOW/USB. Only then physically confirmed one-at-time tests, then fan-only UI test. Independent final review/one repair wave. Record actual measurements, failures and unresolved physical checks; push authorized source changes, preserve private configs/backups. ThonnyUI inspection timed out twice; serial tools used as fallback. No outside installers needed; installedSuperpowers/Impeccable/Playwright/memorytools cover task.
