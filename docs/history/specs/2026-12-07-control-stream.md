# Continuous local rover control

Approved in chat: replace the local control path with a complete desired-state
stream at 50 ms, immediate USB-to-radio forwarding, independent 200 ms telemetry,
and one rover command-loss deadline at 500 ms from local receipt. Keep existing
encryption/pairing, GPIOs, PWM limits, steering calibration and reversal delay.
Hold W/S for sustained drive; hold A/D for gradual steering retained on release;
C centres. Sensors never authorize manual RC motion. Emergency stop stays latched
until an explicit reset at zero throttle. No movement on boot or deployment.

Use a distinct versioned protocol and selectable runtime so old firmware cannot
misinterpret packets. Old source remains for rollback. Avoid expired-token,
USB-owner-lease, arm/ACK or telemetry-freshness gates in this new control path.
Only the current browser's newest command may be forwarded; do not generate
renewals at the gateway. Validate inputs, reject duplicate/out-of-order commands,
bound queues, and stop on browser blur/disconnect. Restore only newly received
controls after a brief radio interruption; clear keys on USB/page disconnection.

Read sensors in a separate cooperative task, keeping bounded sensor reads and the
2 s watchdog. Fixed configured radio channel; no channel search or periodic radio
restart. Driver errors may reinitialize transport with all outputs stopped.

Approaches considered: repair layered legacy leases (keeps complexity), replace
all telemetry/UI (unnecessary disruption), or add the new control stream beside
legacy transport (selected). Existing sensor cards/history and private hardware
configuration stay intact. Local protocol is identified explicitly in status.

Before any upload: verified complete private filesystem backups from BOTH boards,
one USB cable sequentially is acceptable. Package/import/test before switching;
verify uploaded hashes and unchanged hardware settings. User tests actual motion.
No commits or push until user reports hardware acceptance.

Acceptance update, December 7, 2026: the operator reported that operation was
continuous and responsive and requested semantic commits. No new push was
requested with that acceptance.
