# Continuous local controls

The rover and external gateway use `control_stream_v1` as their only local
control runtime. Both boards need matching packages; retain their existing
GPIO, motor, servo and pairing settings. Earlier private configurations with
`network_mode` remain valid, but that setting no longer selects a fallback.
The retired permit/ACK implementation is available in Git history and the
pre-upgrade device backups. Rolling back requires a matching host and board set.

The browser sends the complete throttle, steering, fan and stop state every
50 ms. The gateway immediately forwards the latest state, without synthesizing
renewals. The rover holds its outputs between commands and stops propulsion
and the fan when 500 ms passes without a newer valid command. Expiry stays
revoked until a genuinely newer command arrives, including across clock wrap.
Steering PWM is disabled on expiry. There are no circulating permits,
USB-owner lease or arm/drive ACK sequence. The local bridge still restricts
command writes to one browser connection.

Traffic uses the configured fixed channel, existing encrypted unicast pairing,
authenticated versioned packets, sequence checks and recipient boot binding.
The gateway learns the rover's current boot identity from its periodic status;
this protects a restarted rover against commands queued for its previous boot.
That endpoint identification is not a recurring freshness permission. Held
controls continue through a return-telemetry gap once the endpoint is known.
Recent retired-session history is bounded to32 identities; ordered authenticated
radio frames and local browser connection ownership reject normal old traffic.

The rover sends independent telemetry every200ms. Sensor faults and hazard
classification do not authorize manual RC driving. Environmental monitoring and
existing thresholds remain active. Forward throttle is suppressed only when a
valid front-distance reading is below 5 cm and its total age is at most 500 ms.
Reverse, steering and fan control remain available. Per the operator's selected
policy, missing, invalid and stale readings do not inhibit forward throttle;
held forward input resumes when the blocking condition no longer applies.
This check runs on the rover, including immediately after a completed sensor
sample, without waiting for another dashboard packet. A 5 cm trigger is not a
verified stopping-distance guarantee and requires a physical check after upload.
The separate sampler defers readings near
the command-loss deadline; single-probe temperature acquisition uses fixed-length
READ_ROM instead of a repeated bus search. The existing bounded RCWL measurement
and gas ADC reads remain. The2s hardware watchdog and motor reversal delay remain.
This is a software deadline checked by the control loop, not a certified hard
real-time cutoff; stopping under actual electrical load requires hardware testing.

Hold W/S or up/down to drive; release to stop. Hold A/D or left/right to adjust
steering gradually; release to retain the angle. The dashboard adjusts steering
at 0.75 command units per second, 50% faster than the original 0.5 rate, while
retaining the existing endpoints. C/Centre returns to the operator-confirmed
straight command +0.1504 without changing throttle. That dashboard trim was
captured from the last enabled command and matching rover telemetry; it is not
servo position feedback. Hold arrow buttons for pointer controls.

The rover profile now selects `gas_output: "digital"`,
`gas_dout_active_low: true` and `gas_dout_threshold_raw: 12500` for DOUT through
the existing protective divider into GPIO5. This threshold separates the
operator-reported clear level near 20,000 from the triggered level near 5,000.
It is an input-voltage threshold, not gas-concentration calibration. Both
polarity and threshold must be explicit; other modules require their own
measurements. GPIO5 stays an ADC input so a divided HIGH below digital-input
logic thresholds can still be interpreted correctly.

A fresh triggered input requests the fan, independently of propulsion. Fan on
forces on; Auto removes that manual override and follows DOUT. The 500 ms
command-loss deadline, stale-input rejection, bench mode and emergency stop
still turn automatic fan output off. DOUT raises an environmental warning;
temperature can still raise danger. Its electrical HIGH is not classified as
gas danger using the old analog ADC thresholds. The digital card and raw-level
graph are threshold indicators, not quantitative gas measurements.

The compact sensor-status vocabulary now includes digital on/off/fault.
Deploy matching rover and gateway packages for this change, with verified
backups and the existing private pairing and hardware settings preserved.
Both boards were backed up, uploaded and hash-verified on December 7, 2026.
Live ESP-NOW telemetry passed; physical automatic-fan and forward-stop checks
remain pending operator confirmation.
Space/Escape latches emergency stop; release keys, then click Resume controls to
reset at zero throttle. Blur, USB disconnection and observed board restart clear
input. Browser key repeat cannot restore a cleared key without a fresh press.

Start the local app:

```sh
npm run build:cloud
python3 tools/operator_bridge.py /dev/cu.usbmodemYOUR_GATEWAY --port 8765
```

Open
http://127.0.0.1:8765/ and connect the USB gateway. The local page selects the
continuous controller. The hosted page uses the same controller when a browser
with native Web Serial connects directly to the USB gateway.

Before switching, back up every file on BOTH boards and verify SHA-256 hashes.
One cable is enough: gateway backup, rover backup/upload, gateway upload.
Keep the ESP32's external VBUS feed disconnected while USB powers it unless
power isolation is verified. Deploy the matching shared modules together, verify all hashes, and preserve
the original filesystem for
rollback. A filesystem backup does not include the MicroPython interpreter image.

Hardware acceptance: confirm live received-command sequence progresses; hold W,
release, reverse, adjust A/D while driving, centre, fan on/off, emergency stop,
and communication-loss stopping. Report physical observations separately from
software acknowledgments.

On December 7, 2026, the operator reported continuous, responsive operation and
authorized committing the update. Earlier tests worked with the rover ESP32 on
USB and actuators on battery power; the operator then reported that bypassing
the breadboard's ESP32 power feed restored battery-powered operation. This is
operator-reported hardware evidence. It does not establish a calibrated gas
measurement or certify operation under every load and radio condition.

## Reset and fault records

The rover keeps its latest eight boot or Python exception events in
`control-trace.json`. Each event includes the radio boot identity, so a restart
can be matched to the gateway's link log. Python exceptions stop hardware
outputs before their traceback is recorded. Storage failures do not replace
the original exception; the existing watchdog and output cleanup remain.

Read the file over the identified rover's USB connection when investigating a
dropout. Keep that private device log out of Git. Deliberate resets and power
changes during maintenance must be excluded from spontaneous-failure counts.
On the installed ESP32 MicroPython 1.28 build, `PWRON_RESET` includes both normal
power-on and brownout resets, so that value alone does not prove a brownout.
