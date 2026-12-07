# Continuous local controls

The selectable `control_stream_v1` runtime replaces the local driving path.
Both boards need matching packages. Select it with `network_mode` in their
private config; retain the existing GPIO, motor, servo and pairing settings.
The legacy runtime remains available when that setting is absent.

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
existing thresholds remain active. The separate sampler defers readings near
the command-loss deadline; single-probe temperature acquisition uses fixed-length
READ_ROM instead of a repeated bus search. The existing bounded RCWL measurement
and gas ADC reads remain. The2s hardware watchdog and motor reversal delay remain.
This is a software deadline checked by the control loop, not a certified hard
real-time cutoff; stopping under actual electrical load requires hardware testing.

Hold W/S or up/down to drive; release to stop. Hold A/D or left/right to adjust
steering gradually; release to retain the angle. C/Centre straightens without
changing throttle. Hold arrow buttons for pointer controls. Fan on/off is manual.
Space/Escape latches emergency stop; release keys, then click Resume controls to
reset at zero throttle. Blur, USB disconnection and observed board restart clear
input. Browser key repeat cannot restore a cleared key without a fresh press.

Start the local app:

```sh
npm run build:cloud
python3 tools/operator_bridge.py /dev/cu.usbmodemYOUR_GATEWAY --port 8765 --control-stream
```

Open
http://127.0.0.1:8765/ and connect the USB gateway. The local page selects the
new controller; the hosted cloud page retains its existing controller.

Before switching, back up every file on BOTH boards and verify SHA-256 hashes.
One cable is enough: gateway backup, rover backup/upload, gateway upload.
Keep the ESP32's external VBUS feed disconnected while USB powers it unless
power isolation is verified. Deploy only the selected networking modules and
config selector, verify all hashes, and preserve the original filesystem for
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
