# Motion101 bring-up results — 2026-12-04

Baseline:aab0ec1. User identified the101USB board as Motion. Confirmed USBseriald0cf130ae4640000 / MicroPythonIDd0cf130ae464, v1.29. Hazard2101 isd0cf130981ac0000 /d0cf130981ac,v1.28. Both use the regular TFT Feather profile. USB path numbers can change.

## Backups and installation

All original Motion4files and current working Hazard27files were privately backed up, with local/remoteSHA256 comparisons and device/version manifests. Accepted backups are `artifacts/motion-bringup-20261204/motion101-backup` and `hazard2101-backup`. These cover application files/configuration, not raw interpreter/bootloader flash. No interpreter reflashing or filesystem erase was performed. Original Motion had no main.py; its boot was inert and INA219 course files were preserved.

Installed Motion18files and Hazard24files, verifying every deployed file by readbackSHA256, main last. Motion's private config uses PWM5/AIN1=9/AIN2=10/servo18/TX1/RX2. Both configs add `bench_mode: communication_only`; hardware_confirmed and bench_confirmed remainfalse. Hazard's entire previous config, including credentials and sensing/cloud settings, was compared for equality excluding that one new selector. Existing diagnostic_confirmed was preserved, not newly asserted. Motion timed-demo confirmation remainsfalse.

Motion bench initializes only UART, never MotorBank/ServoOutput; reports disarmed, throttle0, steering0, outputs disabled. Movement/reset requests are negatively acknowledged; safe stop is accepted. Hazard remains stationary diagnostics with gas/fan unavailable and HTTP motion commands disabled. UART bus advertises fault rather than fabricated normal hazard. Production controller, emergency stop, leases, reversal dead time and watchdog limits were preserved.

## Host verification

135Python unittest tests passed. Six cloud API tests and cloud asset build passed. The first Chromium launch was blocked by macOS sandbox permissions; the existing desktop/mobile cloud browser checks passed when rerun with approved access. Independent safety review found GPIO remapping, lost back-to-back ACKs, invalid-telemetry freshness, stale/unmatched probe reporting and failed cleanup handle retention. Each was reproduced by regression tests and repaired in one RED→GREEN pass before device upload. No second unchanged-input review was run.

A separate inert `signal_test` package is prepared in `artifacts/motion-bringup-20261204/signal-package`, with bounded1kHzPWM, direction and50Hzservo signal methods. It requires explicit disconnected-load acknowledgment without changing global confirmation flags. **It was not uploaded or physically exercised.** Host fake-adapter tests establish logic only, not measured GPIO waveforms.

## Live hardware and cloud

A simultaneous22sMotion/16sHazard RAM check used the deployed production Peer framing, sessions and sequence handling, MotionBenchNode, real Gateway/sensors and2sWDT. Both scripts completed; Motion and Hazard each received **zero recognized peer telemetry**, and Hazard received **zero matched stop ACKs**. This is a failed/unavailable live communication check, not a UART pass. User then deferred connecting/checking the UART wires until tomorrow. Cross-wiring remains required: MotionTX1→HazardRX2, HazardTX1→MotionRX2, commonGND,3.3Vlogic, both USB powered. Do not infer that the earlier10/10standalone UART test establishes this new integration.

Hazard still measured real temperature21.875°C and distance approximately24–25cm in the bounded run; gas/fan remainednull. Its normal cloud app and Motion's bench app restarted afterward. Actual Adafruit IO reads after restart showed temperature21.8125°C sampled08:50:12UTC, distance25.827588cm sampled08:50:27UTC, hazardunavailable and fanNOT_INSTALLED at08:50:27UTC; checked08:50:29UTC. This verifies ongoing environmental publishing. Sensor calibration/accuracy is not established by those readings.

Vercel's existing production deployment foraab0ec1 was READY. No web deployment was changed. The current publisher and hosted API/UI have only five environmental feeds; Motion status has no AIO feed/Vercel card. The attempted direct web-tool API read was inaccessible, so fresh Vercel sample display was not reverified in this task. Local Hazard state and its correlated `bench_link` are implemented/tested on host; no live Motion state propagated because the bus was disconnected/unverified.

## Remaining work

- Wire/check UART and repeat real telemetry/matchedACK verification; inspect Hazard local `/api/state` and stale/restart behavior.
- Physically measure the isolated PWM/direction/servo signals with loads disconnected.
- Driver, regulated5V, buck and fuse are pending. No motor movement, servo movement or loaded electrical test was performed or approved.
- Identify motor rated voltage and both motors' running/start/stall currents before approving parallel channelA. Separate channels are available in the architecture, subject to each channel and shared thermal limits. A PWM duty cap does not make an excessive rail voltage safe.

See [deployment and signal measurement instructions](motion-deployment.md). Changes remain local and uncommitted; no Git push, merge or web release was performed.
