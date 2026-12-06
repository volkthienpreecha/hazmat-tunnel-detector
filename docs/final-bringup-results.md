# Final dual-channel hardware bring-up — December 4, 2026

This report distinguishes command/software evidence from physical operation.
The rover is not yet approved for ground driving.

## Wiring and preservation

| Signal | Rover GPIO |
| --- | --- |
| Channel A PWMA / AIN1 / AIN2 | 16 / 17 / 18 |
| Channel B PWMB / BIN1 / BIN2 | 8 / 14 / 15 |
| Servo signal | 35, TFT disabled |
| Fan MOSFET | D9 / 9 |
| MQ-2 ADC / temperature DQ | 5 / 6 |
| RCWL-1601 TRIG / ECHO | 11 / 12 |
| Driver STBY | Hardwired to3.3V, no GPIO |

User reports one motor per channel, buck output5V and motor supply about7.4V.
User confirmed raised wheels/free steering and the fuse/ground/USB power checks.
Exact motor ratings, per-channel current, driver-terminal voltages under load,
full-charge battery voltage and physical distribution remain unmeasured here.
STBY cannot share GPIO14, which now drives BIN1. A duty limit does not establish
that a motor supply is suitable. See [current deployment guide](espnow-deployment.md).

Both boards were identified by actual USB serial/chip ID. Rover `d0cf130981ac`
now appeared on `/dev/cu.usbmodem101`; gateway `d0cf130ae464` remained on
`/dev/cu.usbmodem2101`. Complete fresh filesystem backups were saved before writes:
35 rover files and30 gateway files, each remote SHA-256 verified. Private
backups/manifests are in ignored `artifacts/final-bringup-20261204/{rover,gateway}-before`.
These are filesystem backups; the interpreter flash was not reflashed. Private
keys were preserved. New combined
sensor-bench and gateway uploads were hash-verified, with config/runtime codec
checks and main written last. No production hardware confirmations were enabled.

Thonny was running but computer-control inspection timed out twice. Verified
serial tools performed backup/deployment/testing instead; no Thonny result is
claimed.

## Actual subsystem results

| Check | Actual result | Acceptance status |
| --- | --- | --- |
| DS18B20 | Initially about24.44°C and live22–24°C; December5 data line remained LOW after release | Previously received readings; current wiring/bus fault, recovery pending |
| RCWL-1601 | Initially about39cm and changed with target; December5 ten raw echo attempts timed out | Previously received readings; current echo unavailable, recovery pending |
| MQ-2 | Ten direct ADC samples initially0counts/0µV; later live raw656 and other values | Intermittent raw data, uncalibrated; power/AO/divider measurements pending |
| Fan | Initial one-second test failed; December5 wireless ON accepted, commanded ON/OFF observed with motors disabled | User confirmed December5 fan spun and stopped |
| Servo | GPIO35 centre1400/1500µs commands, native frequency getter50Hz; motor/fan adapters never created | User observed no movement; hardware test failed |
| Motor A |15% for250ms, then20% for500ms with wheels raised; during second pulse native PWM readback13104/65535 at1kHz and direction1/0; afterward both channels zero/LOW | User heard a beep/buzz initially and reported no movement after20%; test failed |
| Motor B | Separate20% pulse for500ms; native PWM readback13104/65535 at1kHz and direction1/0, A held zero/LOW; afterward both channels zero/LOW | User reported no movement; test failed |
| ESP-NOW + USB |43/43 linked telemetry frames;10 safe-stop requests with10 matched accepted rover ACKs; arm/reset rejected in bench | Communication passed in this run |
| Local sensor API | Fresh real radio/sensor values, source-age expiry preserved | Live read-only monitoring works |
| Loaded emergency stop/loss stopping | Logical deadlines/ACKs host-tested; no rotating wheel to stop | Physical stopping not verified |
| Ground run | Not attempted | Pending |

The servo's immediate duty getter after an off request still showed the previous
pulse width. MicroPython reads the native LEDC duty register, whose update is not
an oscilloscope measurement. The probe then soft-restarted the inert sensor app.
Do not treat the setter return, frequency getter or immediate readback as proof
of the actual servo waveform or a passed servo test.

The user subsequently measured driver VCC3.3V, VM7V and STBY3.3V at rest.
On request, A and B were each tested separately at20% for500ms, with watchdog
and stop cleanup retained; neither rotated. Native GPIO/PWM readbacks are not
measurements at the driver's terminals. Signal continuity, unloaded/loaded driver
output, supply sag and motor current remain unverified. No full-duty motor pulse
was sent. The next unloaded driver-output test requires both motors physically
disconnected first. Low starting duty, wiring, driver faults and motor faults
remain hypotheses, not diagnosed root causes.

## Software prepared

The current default rover profile uses the exact dual-channel map above and
starts in inert `bench` mode. Legacy UART/shared-channel applications remain
available with their own profiles. A mixed old-standby/new-BIN1 map is rejected
before GPIO. The dual rover validator requires at least100ms reversal dead time.
USB200ms lease, receiver permits250ms, manual command deadline450ms and2s watchdogs
remain in force.

`bringup.rover_test.RoverTest` provides finite, individually confirmed fan,
servo and single-channel motor pulses with cleanup/fault latching. Construction
is inert; persistent hardware/bench confirmations stay false. The motor adapter
is retained between calls to preserve reversal history. No automatic test runs
on boot or import.

An explicit fan-only diagnostic mode provides browser **Test fan on · 5 s** and
**Fan off** without motor or servo GPIO initialization. It starts OFF, cannot arm,
drive or inspect, and turns the test fan off at its deadline, disarm, emergency
stop or lost operator/radio lease. The mode's readiness flag permits a diagnostic;
it does not certify fan airflow. Normal production keeps automatic demand OR
manual force-on, and calibration/physical gates are not bypassed to allow motion.

The local dashboard remains available at `http://127.0.0.1:8765/`.
Adafruit IO/Vercel are optional and never carry movement commands. Cloud/actual
fan-button integration results are recorded separately when tested; the earlier
cloud results are historical evidence, not proof of a new test.

Host verification:217 Python tests and six API tests plus local/USB/cloud
Chromium checks passed. Independent review found a missing minimum reversal
constraint after changing layouts; a failing regression reproduced it, then the
validator and full suite passed. No physical voltage/current or actuator success
is inferred from those tests.

## December 5 startup and radio recovery

After wiring changes, the rover recorded watchdog resets. A diagnostic that
avoided temperature scanning completed ten real gas reads (raw2480–3456), while
ultrasonic reads returned no echo. GPIO6 remained LOW even after OneWire released
the line with its pull-up enabled. A native ROM-search pass took20ms and returned
an invalid family/CRC with further search branches; repeated search can exceed
the unchanged2s watchdog before the first radio exchange completes.

The temperature reader now releases/checks the bus before scanning. A held-low
line becomes a reported temperature fault, preserving gas/range sampling and
radio service without inventing a temperature or relaxing motion gates. Two
regressions failed before this guard, then passed. A fresh38-file hash-verified
rover backup preceded the one-file deployment. Its SHA-256 and device import
were verified; independent scoped review found no issues.

The guarded rover exchanged authenticated ESP-NOW frames on channel6. A gateway
USB restart had also invalidated the host bridge's serial handle: an HTTP200 page
alone did not establish a live data stream. Reconnecting the bridge after USB
settled restored19 fresh gateway frames in4s and real gas raw4177; temperature
and range remained faults, fan OFF and propulsion disabled.

Fan requests then exposed queue latency: one receiver trace showed a permission
token254ms old, beyond the unchanged250ms limit. End-of-loop radio flushing keeps
USB batch stop priority, while50ms radio heartbeat/telemetry cadence reduces
renewal gaps. Slow-loop and60ms one-way-delay regressions exercise real packet
framing/peers; stop ordering and link-loss stopping remain checked. These fixes
passed217 Python tests and scoped review. All USB/permit/drive/fan/watchdog
deadlines, authentication, replay checks and disabled propulsion defaults remain.
Fresh full backups and verified changed-file/config backups precede radio writes.

The final wireless fan test received a correlated accepted rover ACK and observed
commanded ON, then OFF at the unchanged five-second deadline. The first request
was explicitly rejected; the second was accepted. Motors remained disarmed with
outputs disabled throughout. The user confirmed the fan physically spun and
stopped. This establishes the observed fan test, not measured airflow or RPM.

A subsequent direct sensor diagnostic still found GPIO6 held LOW after release.
For distance, GPIO11 trigger readback toggled HIGH then LOW, but ten GPIO12 pulse
measurements each returned-2 after50ms: no echo pulse started within the timeout.
The assignments remain DQ6/TRIG11/ECHO12. No sensor has been declared broken;
external wiring/module behavior and the individual GPIO paths need isolation.

These recovery measurements were taken with rover USB connected for debugging.
Battery-only operation, physical temperature/range recovery, gas calibration and
measured fan airflow require their own observed results. No rover power-rail values are
claimed from software; the user requested no further voltage checks.

## Next physical checks

**Later ground discovery:** the user reports driver GND is not connected to
battery negative and measures about7V offset between them. This supersedes the
earlier user common-ground confirmation. A floating or misidentified return is
a strong candidate for the abnormal output/reference measurements, not yet a
verified root cause. Disconnect battery and all USB before changing wiring;
identify actual negative/GND terminals before bonding them. Verify unpowered
continuity on the rover-side negative harness, driver GND, ESP32 GND and buck
output negative, then near-zero powered ground offset. Prior readings do not
establish a healthy driver or correct logic references under this discovery.
Keep motors disconnected and repeat supply/input/output checks after repair.

Subsequent user-reported unloaded measurements: at20% for10s, AO1/AO2 rose to
about0.45V; at explicitly approved full duty for10s, it measured about2.7V.
The steady full-duty test used GPIO16/17/18 HIGH/HIGH/LOW, with B/fan/servo LOW,
the watchdog retained, and all control pins returned LOW afterward. Both motors
were explicitly confirmed disconnected. VM was then reported about7V; separate
full-duty windows measured driver PWMA3.3V, AIN1 3.3V and AIN2 0V. These are user
meter readings, not software-derived voltages. An earlier PWMA7.4V report led to
a power-off instruction and user-reported wiring repair; damage is unconfirmed.
The control-input readings match the intended forward command, but2.7V unloaded
output does not establish a healthy driver. Verify VM/VCC/STBY during ON and each
output relative to driver GND before declaring an output-stage fault. A driver
or power/ground-path problem is a hypothesis; motor health is not established.

With outputs stopped, measure the actual driver VM, VCC and STBY terminals and
fan/servo supply at their connectors against common GND. Confirm one motor across
AO1/AO2 and the other across BO1/BO2. Check MQ-2 VCC, AO and the divider junction
(GPIO5); do not substitute DO. Resolve power/wiring before further motor pulses.
Then repeat isolated tests, verify observed stop/polarity, calibration and loaded
power behavior before normal dashboard driving or a ground demonstration.

## Local dashboard response — December 5

The apparent refresh was reproduced as repeated DOM updates: unchanged sensor
text was rewritten22 times in100ms. Rendering now changes text only when needed,
caches timestamps, limits local decimal precision and uses the responsive phone
layout. The regression observes zero unchanged text mutations, one page
navigation, and stable control position when a reading changes.

The host bridge previously waited for a4096-byte serial read to time out even
when a full frame was available. It now reads the first byte and drains available
bytes. Bounded long polling replaces the browser's fixed30ms read delay.
Cancellation aborts pending HTTP work and revokes the browser's queued writes;
a stopped serial pump returns503 instead of an empty busy-poll loop. Existing
firmware leases, watchdogs and actuator gates were not changed.

Verification:224 Python tests,10 API/transport JavaScript tests, local/cloud
desktop/mobile browser checks and the simulator browser suite passed. An isolated
HTTP/fake-serial test checked correlated replies and rejection after disconnect;
its timing is not hardware latency. Independent review's serial-failure finding
was reproduced, repaired and approved on follow-up.

The final live page established USB control through the external gateway, showed
fresh ESP-NOW gas/temperature data, and twice displayed `Disarm accepted by rover`
on separate requests. Connect/disconnect worked. Range readings were intermittent
and correctly cleared when unavailable. The rover remained USB-powered,
disarmed, in fan-test mode; no actuator ON commands or board firmware/config
writes were performed. Battery-only operation and motor/fan physical tests were
not part of this software check.

A separate legacy Python radio helper received55 fresh states in12s but did not
complete its handshake. A retrying helper received one correlated rover DISARM
ACK before a USB challenge/session change ended the test. Those incomplete runs
are retained in private artifacts; they do not establish a five-command pass or
continuous-link reliability. The live browser checks above are separate evidence.

The most recent physical fan report remains a failure to stop from GPIO9 LOW;
only removing power stopped it. An OFF value is commanded state, not airflow.
Keep that power/control fault separate from successful radio acknowledgments.

## Steering pin change — December 5

At the user's request, the current steering assignment moved from GPIO35/MO to
GPIO37/MI (MISO). Current rover configuration, runtime validation, standalone
signal tests and packaging agree on37. The TFT remains explicitly disabled;
other roles/signals cannot use the reserved SPI pin through this exception.
Historical GPIO35 results above remain observations of the earlier assignment.

A fresh38-file SHA-256-verified rover backup preceded deployment. Only
`shared/boards.py`, `shared/rover.py` and the private config were replaced;
staged/final hashes and on-device config validation passed. The private config
changed only `pins.servo`; motor polarity, fan settings, both false confirmation
flags and fan-test mode were preserved. The gateway was not modified.
All224 Python tests passed, including the updated inertness/cleanup and
packaging cases; focused review approved the remap.

No steering waveform or movement was commanded during this change. Moving the
signal lead with power off and physically verifying GPIO37 remain pending.
The change does not establish that GPIO35 is damaged or resolve the servo fault.

## Live environmental classification — December 5

The rover previously calculated a Hazard result but published `unavailable`
whenever actuator hardware was disabled. It now publishes the calculated level
independently of propulsion authority. The live page shows Normal, Warning,
Danger, Warming up or Sensor fault, with the MQ-2 uncalibrated/raw ADC qualifier.
No Safe label is inferred from temperature alone.

The installed rover profile now explicitly selects temperature warning35C and
danger40C, gas warning30000 and danger45000 raw16-bit ADC. Five-sample gas
warning, instantaneous gas danger and the strict below33C/below27000 three-second
clear rule remain. Legacy temperature defaults are unchanged at35C/45C. The
RCWL-1601 below25cm obstacle guard and all motor authorization/stop paths remain.

A fresh38-file hash-verified backup preceded replacement of `shared/control.py`,
`shared/rover.py` and the private config. Staged/final hashes, config readback and
an explicitly synthetic on-device40C classification check passed. Only the four
chosen environmental thresholds changed in private config. Hardware/bench flags
remain false, fan-test mode remains selected, and no actuator ON was commanded.
The gateway firmware was not changed; the host bridge was restarted for improved
hazard expiry. Normal/Warning/Danger cannot outlive either environmental input;
current fault classifications remain visible.

Boundary, gas averaging, invalid/missing data, hysteresis, bench gating and
freshness regressions passed, along with API/transport and local/cloud browser
checks. Independent review found no release-blocking issue. The actual page
showed fresh ESP-NOW data around31.8C, gas1248 raw and Normal with Gas uncalibrated.
That is live-path evidence; physical35C/40C/alcohol threshold crossings were not
performed during that session, and no calibrated gas concentration is claimed.
