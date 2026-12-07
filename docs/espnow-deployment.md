# ESP-NOW rover and external USB gateway

This is the current architecture. The older `motion` and `hazard` packages,
UART documentation and standalone GPIO5/9/10 Motion tests remain available for
the earlier wiring; do not run those motor tests on the combined rover.

```mermaid
flowchart LR
  S[DS18B20 and RCWL-1601] --> R[Combined rover: former Hazard]
  R <-->|Encrypted ESP-NOW, authenticated packets| G[External USB gateway: former Motion]
  G <-->|Local USB commands and telemetry| B[Dashboard in Chrome]
  G -->|Existing Wi-Fi association, environmental feeds| A[Adafruit IO]
  A --> V[Vercel cloud monitoring]
  R --> M[TB6612 and steering: disabled until verified]
```

The rover owns safety decisions and all sensor/actuator wiring. The gateway owns
USB and optional cloud publishing. Cloud availability never authorizes movement.
The dashboard shows cloud and local USB freshness independently.

## Current wiring

| Rover signal | GPIO | Connection |
| --- | ---: | --- |
| MQ-2 ADC | 5 | Raw ADC; power/divider/calibration verification pending |
| DS18B20 DQ | 6 | Existing 3.3V supply/pull-up |
| Fan MOSFET control | 9 (D9) | MOSFET input; switching acceptance still required |
| RCWL-1601 TRIG / ECHO | 11 / 12 | Existing verified sensor wiring |
| Motor PWMA | 16 | TB6612FNG channel A PWM, 1 kHz |
| Motor AIN1 / AIN2 | 17 / 18 | Channel A direction outputs |
| Motor PWMB | 8 | TB6612FNG channel B PWM, 1 kHz |
| Motor BIN1 / BIN2 | 14 / 15 | Channel B direction outputs |
| Steering signal | 37 (MI/MISO/D37) | 50 Hz servo PWM; TFT must remain disabled |
| Motor STBY | No GPIO | Physically tied to3.3V, as confirmed by user |

GPIO37 is the Feather MISO pin. The current rover profile assigns it to steering
and requires `display.enabled: false`; validation rejects a servo/TFT conflict
before initializing GPIO. Do not use an SPI peripheral on this pin while it is
wired to the servo. D9 is GPIO9 in the selected board profile.
[Official Adafruit pin mapping](https://github.com/adafruit/circuitpython/blob/main/ports/espressif/boards/adafruit_feather_esp32s3_tft/pins.c).
Legacy UART Motion profiles retain servo18; use the rover profile above for the
new wiring. This source change does not flash an already-running board: its
private config must also select servo37 when uploading the matching new package.
This replaces the earlier GPIO35/MOSI steering assignment. Move only the servo
signal lead from MO/GPIO35 to MI/GPIO37 with power off; power and ground stay on
their existing verified connections. Do not run old GPIO35 probes after moving it.

No motor, sensor or servo connects to the external gateway. ESP-NOW needs no
inter-board UART wiring. GPIO14 is BIN1 and must not share the STBY-to-3.3V net.
Each motor uses its own channel output pair AO1/AO2 or BO1/BO2. There is no
GPIO standby cutoff in this wiring; verify reset, power-loss and actual stopping
behavior. Normal stops clear both PWM channels and all four direction outputs.
Load power remains disconnected during communication tests. USB power does not
establish that the future motor/servo/fan power system is safe.

## Identify, back up and package

Identify boards by USB serial and queried `machine.unique_id()`, then query the
actual Wi-Fi station MAC. Port suffixes can change. The current rover ID is
`d0cf130981ac`; the replacement gateway ID and queried station MAC are
`d0cf13098258` (December 5, 2026). The previous gateway was `d0cf130ae464`.
Replacement kept the gateway application unchanged and updated only
`radio.peer_mac` in the backed-up rover configuration, retaining the existing
pairing keys and disabled propulsion confirmations. Five dashboard disarm
requests received rover acknowledgments over ESP-NOW; live environmental
readings and temperature/gas graph samples were observed. Stale intervals and
intermittent distance faults were also observed; this was a communication test,
not a motor, fan or steering actuation test. Do not use `101` as a role.
Only one program may own a serial port: close Thonny, mpremote or the local bridge
before connecting Chrome.

Before uploading, save every existing filesystem file including private config,
certificates, `boot.py`, `main.py` and `shared/`, and compare remote SHA-256 hashes.
Keep these backups private. A filesystem backup is not a raw flash/interpreter
image. The session's verified backups are recorded in the results document.

```sh
python3 tools/pair_boards.py ROVER_STA_MAC GATEWAY_STA_MAC artifacts/private-pair \
  --sensor-config PATH_TO_PRIVATE_HAZARD_CONFIG \
  --cloud-config PATH_TO_PRIVATE_CLOUD_CONFIG
python3 tools/package_firmware.py rover artifacts/rover-package
python3 tools/package_firmware.py gateway artifacts/gateway-package
cp artifacts/private-pair/rover.config.local.json artifacts/rover-package/config.local.json
cp artifacts/private-pair/gateway.config.local.json artifacts/gateway-package/config.local.json
```

The pairing tool creates matching random encryption/authentication keys with
private file permissions and leaves hardware flags false. Never commit those
files. Do not infer MACs from USB identifiers. Set `cloud.enabled: false` on the
gateway for the initial fixed-channel bench test. Upload the matching package
contents to the correct filesystem; verify every file, then write `main.py` last.
Keep the existing MicroPython versions unless a separate interpreter update is
needed. Feed the existing watchdog between bounded upload/import operations.

Both radios start on the configured channel, default 6. Wi-Fi uses that same
radio; association changes its channel. The gateway associates only while idle,
with automatic reconnect disabled. The disarmed rover searches channels 1–11
after link loss. A channel/session change disarms; reconnect never resumes motion.

## Bench and operator use

`rover_mode: "bench"`, `hardware_confirmed: false` and
`bench_confirmed: false` create no motor, servo or fan outputs. Existing confirmed
temperature/range diagnostics may run. Missing gas/fan data stay unavailable.
Arming and reset requests are rejected in bench mode; emergency stop and disarm
remain available for communication checks.

For local control, open the localhost dashboard served by the serial bridge below,
then click **Connect USB gateway**. The Vercel page remains optional for cloud
monitoring or direct Web Serial use. Select the external gateway for Web Serial.
The manual view contains arrows/WASD, fan controls and one emergency-stop control.
Click a forward/back arrow for a half-second action, or hold W/S or up/down to
drive until release. Arming is handled internally. A queued
USB reply is distinct from a rover acknowledgment: movement begins only after
the accepted rover arm reply and fresh armed telemetry. Click duration starts
at the first permitted drive and finishes automatically at zero throttle. In RC
mode, A/D or left/right select a steering angle that remains after key release;
W/S drive with the selected angle. Steering can change while W/S remain held.
Releasing W/S stops propulsion and retains steering, including zero-throttle
renewals between drive actions. C or the central **Centre** button returns
steering to straight without interrupting held propulsion. When idle, Centre
requests a two-second centering action with zero throttle, arming if needed.
Its duration begins only after the accepted rover arm reply and fresh armed
telemetry. Releasing C does not cancel this finite action. W/S can take over
immediately, and selecting A/D replaces it with retained steering. Stale links
and a stop latch block centering. After a radio-only interruption, a fresh
keyboard repeat within one second can resume the still-held throttle and steering keys through the
normal arm handshake if both sessions and the channel stay unchanged.
The standalone Arm/Disarm/Reset buttons and timed-inspection panel were removed
from this view. Existing firmware inspection timing remains unchanged. Keep the
page focused and the USB gateway connected throughout.

For a manual RC disarm, compare the rover's reason with the gateway's link
ages in the same log entry. On the updated rover, `gateway link lost` means
the last valid operator permit reached its 250 ms deadline. `USB lease expired`
can follow an explicit offline heartbeat from the gateway. `peer timeout`
takes precedence when no valid heartbeat has refreshed the motion watchdog.
Earlier rover builds can report `sensors not ready` for a missing permit.
The logged permit and probe identify the telemetry seen by the gateway.
They do not confirm that the rover received the return heartbeat.

Held keys, active click actions and retained RC steering renew commands at 100 ms.
Release or click expiry commands zero throttle.
The manual-drive panel explains the current lockout. Fan-only or stationary
bench mode disables arming and movement even when sensor telemetry is live.
An accepted arm reply must also be followed by fresh armed rover telemetry.
The default guarded profile retains its original controls: W/S drive with
centred steering; A/D steer with zero propulsion, steering clicks last two
seconds, and release centres steering. Releasing a key while arming cancels
that guarded intent and disarms; a late reply cannot start it.
The rover advertises its manual throttle cap: the public default remains 20%,
and an explicitly configured private `manual_throttle_limit` may be at most 50%.
Motor channel PWM caps still apply independently. The supervised assembled-rover
test profile uses the previously tested 50% setting; this does not establish
motor stall current, driver thermal capacity or ground-driving readiness.
Automatic inspection and return speeds remain unchanged. Verify physical
stopping and electrical capacity before unrestricted operation.
Steering uses the configured `servo_min_us` / `servo_max_us` endpoints at 50 Hz.
A nominal 45° target is not a measured angle: the actual servo/linkage response
requires calibration and a clear mechanical range. Previously verified attached
endpoints were 1400–1600µs. The current private setting is 1200/1500/1800µs;
the operator reported a good response to the two-second 1800µs test. This does
not establish a measured 45° angle. Release if it binds or reaches a stop.
The current private test profile was enabled only after the operator explicitly
authorized overriding the earlier pre-verification confirmation rule. Its saved
confirmation flags express that test authorization; they are not evidence of
measured steering angles, verified stall current or physical stopping under load.
It starts disarmed. The current operator-requested RC profile selects
`motion_mode: "manual_rc"`. Temperature, gas and distance remain monitored and
displayed, but their readings, startup warmup, faults and hazard classifications
do not gate manual steering or propulsion. Fan control is manual in RC mode,
starts OFF, and clears on stop, disarm or control-link loss. Automatic inspection
is unavailable in this mode. The public/default `hazard_range_guarded` profile
retains environmental/range interlocks and automatic ventilation; RC mode must
be selected explicitly in the private rover configuration.
RC control freshness uses authenticated radio receipts and correlated accepted
drive replies independently of sensor-display cadence, within the existing
500 ms budget. Reply freshness is anchored to the request's send time; delayed,
replayed, rejected or queued-only replies cannot extend it. USB acknowledgments
are compact, and streaming drive requests receive their final rover reply
without a redundant queued reply, keeping telemetry from being crowded out.
Keyboard focus inside a trend chart navigates samples without driving;
Space/Escape still triggers emergency stop.
Space/Escape or the emergency-stop button latches stop. The same button then
offers **Resume controls** when conditions are healthy; only that explicit click
requests a reset. Direction keys never reset the latch. Resume does not arm or
move: a fresh direction or steering selection is required. Focus loss, hidden
page, USB loss, peer change, stale commands and radio loss remove authority
and clear retained RC steering.
The USB lease is 200 ms; rover permits expire at 250 ms and manual command
deadline is anchored to a receiver-issued permit at 450 ms. Watchdogs remain
2 seconds, and motor reversal retains its 100 ms dead time.

Use the localhost bridge with `pyserial` installed for the live demo:

```sh
npm run build:cloud
python3 tools/operator_bridge.py IDENTIFIED_GATEWAY_PORT
```

Open the printed localhost URL. The main sensor cards read actual gateway data
every 200 ms without a control lease or internet. Source ages and link loss expire
freshness; the last received value stays visible with a small elapsed-time and
stale label. That display cache never authorizes movement or adds graph samples.
MQ-2 is raw/uncalibrated. Temperature updates at its conversion rate.
The bridge serves the same operator panel and owns the serial port; the injected
transport is selected before native Web Serial. Sensor viewing does not arm or
start movement. The installed bench gates remain in force.
Temperature and raw gas trend graphs show up to five minutes of samples received
by the open page. They start empty on reload and leave gaps for missing or stale
measurements. Gas remains uncalibrated raw ADC, not ppm. Hover or focus a chart
and use its arrow keys to inspect actual sample values and timestamps.
Optional `--cloud-config PRIVATE_CONFIG` publishes existing environmental feeds
every 15 seconds through the laptop. Disable the gateway cloud publisher first
to avoid duplicate publishers. Omit that option for a local-only run. Vercel is
optional cloud monitoring/history; its existing publishing limits do not affect
the local live view. Never send control commands via feeds.

Readings update in place; the page does not reload. Unchanged values are left
alone, sample ages update once per second, and phone layouts use two columns.
The USB bridge forwards available serial bytes immediately and uses bounded
long polls for replies. Disconnect cancels pending browser requests and revokes
that browser connection before queued commands can be forwarded. These changes
do not extend USB/radio control leases or enable propulsion in bench mode.

For the later external-power test, leave the gateway connected to the laptop.
With rover power off, disconnect the rover USB before connecting the verified
regulated 5V supply to its VBUS and common GND, unless USB/external-power
isolation has been verified. Restore rover power and first check fresh gas
telemetry and a rover DISARM acknowledgment. Motor controls remain unavailable
in `bench`/`fan_test`; the installed mode and electrical acceptance still apply.
The dashboard fan value reports the commanded output, not measured airflow.

## Environmental hazard readout

The rover publishes its actual environmental classification even while
propulsion is disabled. The dashboard uses Normal, Warning, Danger, Warming up
and Sensor fault. Normal means the configured sensor thresholds have not
triggered an alarm; it does not establish safe air or a calibrated concentration.
The MQ-2 raw ADC/uncalibrated label stays visible.

The selected rover profile uses temperature warning at35C and danger at40C;
gas warning at30000 raw16-bit ADC and danger at45000. Gas warning uses the latest
five sensor samples, while gas danger uses the instantaneous value. Either
temperature or gas can trigger the alarm. Clearing requires temperature below
33C and averaged gas below27000 continuously for three seconds. Legacy profiles
without temperature settings retain35C/45C defaults. The RCWL-1601 obstacle
guard remains below25cm.

Publishing Normal does not bypass hardware confirmation, bench arming rejection,
sensor readiness, emergency stop or control leases. Current fan-test mode still
uses only explicit bounded fan commands; this readout change does not turn on
actuators automatically. Stale environmental inputs clear the displayed
classification; a current sensor-fault classification remains visible.

MQ-2 can respond to alcohol and other vapours, so a response check does not
identify a gas or establish ppm. Keep alcohol liquid off the heated sensor and
leave motors off during vapour checks. Follow the sensor's conditioning and
calibration requirements before interpreting concentrations.
[MQ-2 response and calibration](https://wiki.seeedstudio.com/Grove-Gas_Sensor-MQ2/),
[manufacturer specifications](https://www.winsen-sensor.com/sensors/combustible-sensor/mq2.html).

## Electrical acceptance before a moving demo

1. Verify exact motor rated voltage and each motor’s startup/stall current
   against its TB6612 channel, board, wiring and shared thermal limits. This
   profile uses one motor per channel. PWM duty limitation does not make an
   excessive supply voltage safe; a nominal battery voltage is not its maximum
   charged voltage. User-reported voltages are recorded separately from measured
   driver-terminal and loaded values.
2. Install the regulated supply, suitable fuse, distribution, common ground and
   decoupling. Verify supply voltage under motor/servo/fan/heater load and power
   isolation before simultaneous external power and USB. Do not use breadboard
   current paths or the ESP32 regulator for motor/servo power.
3. With loads disconnected, measure GPIO16/8 PWM, GPIO17/18 and14/15 direction,
   and GPIO37 50 Hz pulses. Verify STBY is on the intended3.3V logic rail and
   both PWM/direction groups stop safely on boot, reset, disarm and failure. Use
   the standalone signal test with a copy of the **rover** bench config as shown
   below. Legacy Motion configs select the old GPIO5/9/10 map.
4. Verify wheels raised first, reversal dead time, actual stop, servo bounds with
   linkage detached, then guarded clearance tests. Verify MQ-2 divider,
   conditioning/calibration and fan switching/airflow. Production currently
   requires actual gas/fan and range/hardwired-standby confirmations; do not set flags
   merely to bypass missing components.
5. Only after documented measurements, create the private production config and
   explicitly set applicable confirmations. Begin with a short supervised run,
   accessible physical power cutoff and reverse disabled. Test USB/radio loss
   and emergency stop before the timed demonstration.

Standalone logic measurements (prepared, not physically measured in this session):

```sh
python3 tools/package_firmware.py bringup artifacts/rover-signals --test signal_test
# Copy the private bench ROVER config to rover-signals/config.local.json.
# Upload only after backing up; the package main starts no outputs.
```

Disconnect the driver and servo signal leads as well as all load power. At REPL:

```python
from bringup.signal_test import SignalTest
test = SignalTest(loads_disconnected=True)  # explicit physical fact, per invocation
test.motor_pwm(.25, 1000, channel='left')  # GPIO16:1kHz,25%; other channel low
test.direction(1, 1000, channel='left')    # GPIO17 high,18 low; PWM16 low
test.direction(-1, 1000, channel='right')  # GPIO14 low,15 high; PWM8 low
test.servo(1500, 1000)    # GPIO37:50Hz,1.5ms pulse
test.stop()
```

Each call finishes by clearing/deinitializing its outputs, including interruption.
The constructor touches no GPIO and no hardware confirmation flags are changed.
STBY is already physically high; these measurements require the driver and servo
signal leads and load supplies to be disconnected. Use an oscilloscope for frequency/pulse-width verification;
a multimeter can check direction levels and approximate PWM average voltage.

## Isolated actuator bring-up

After the electrical setup has been checked and the rover is secured, package
`bringup --test rover_test` with the exact private dual-channel rover bench config.
The package starts no outputs. At REPL, issue one confirmed, finite test at a time:

```python
from bringup.rover_test import RoverTest
check = RoverTest()  # inert; hardware_confirmed and bench_confirmed stay false
check.fan(1000, confirmed=True)              # fan only, requires fan power/install flags
check.servo(1500, 500, confirmed=True)        # servo only, then PWM off
check.motor('left', .15, 250, confirmed=True) # channel A only, ≤20%, ≤500ms
check.motor('right', .15, 250, confirmed=True)# channel B only, after A verified stopped
check.stop()
```

Do not run those lines as an unattended sequence. Confirm each physical result
before the next pulse; stop on unexpected motion, heat, supply sag or faults.
The helper retains the motor adapter to preserve100ms reversal dead time and
latches cleanup failures. These commands report requested outputs, not motor
current, physical rotation or calibrated gas concentration.

For a browser-only fan diagnostic, explicitly select private `rover_mode:
"fan_test"`, with `fan_installed`, `fan_powered`, and `fan_test_confirmed` true
only after confirming that test setup. Global hardware/bench confirmations stay
false. This mode constructs only the fan output, starting OFF. The local panel
provides **Test fan on · 5 s** and **Fan off**. Repeated ON requests cannot extend
an existing pulse; it turns off on its deadline, disarm, emergency stop, lost USB
lease or radio link. Arm, driving, steering and inspection remain blocked.
`fan_test_confirmed` permits this isolated test; it does not certify airflow or a
passed hardware test. Normal production retains automatic fan demand OR manual
force-on, so a manual command cannot suppress automatic ventilation.

See [actual results and unresolved electrical checks](final-bringup-results.md).

## Recovery

Disconnect load power. Close serial owners, identify the board again, interrupt
its app with Ctrl-C, and restore that board's verified backup contents with
`main.py` last. Restore the matching private config and certificate. Soft reboot
and verify actual sensors/cloud before any further change. Do not overwrite one
board with the other board's config or publish pairing keys, Wi-Fi or AIO secrets.

## Automatic link recovery

The laptop bridge tracks the gateway's USB serial identity and vendor/product
IDs. On a USB read/write failure it clears cached telemetry and pending control
state, then retries that same device after 0.5 seconds, backing off to at most
5 seconds. A changed port name is allowed; another ESP32 or an ambiguous match is
rejected. DTR and RTS are set before opening the port to avoid toggling reset
lines during the open operation.

USB recovery keeps the browser read stream alive. A transport-generation change
revokes held keys, steering and handshake authority before new bytes are parsed,
including a brief outage where the gateway's own nonce did not change. Offline
writes are discarded rather than replayed. Fresh telemetry and the usual USB
handshake restore availability; movement still needs a new gesture. Devices
without a stable USB serial identity retain the terminal-failure behavior.

The browser also retries interrupted local HTTP reads after 250ms, backing off
to at most two seconds, and acquires a new local reader session. Buffer overruns
drop old bytes and resume at the latest cursor. Each path clears held controls
and requires a fresh gateway handshake and user gesture. Failed or timed-out
writes are discarded; no movement is queued for later replay. Closing the
controls cancels pending reconnects.

For fault attribution, `/bridge/status` accepts the existing `X-Bridge-Token`
header and exposes bounded event history plus separate serial error/reopen,
write deadline, read overrun, radio-offline and radio-session-change counters.
The bridge log records the same events without credentials or command payloads.
A radio session change can be a recovery restart, so it alone does not prove
a brownout. HTTP failures are labelled separately from USB transport failures.

Both production ESP-NOW applications rebuild their radio and communication session
after three seconds without authenticated peer traffic. Failed attempts back off
to 6, 12, 24 and at most 30 seconds. Fresh traffic restores the initial delay;
an intentional gateway Wi-Fi scan defers recovery. A transient radio initialization
failure stays offline while servicing USB and the watchdog until the next retry.
This includes initial startup. Send, receive or channel driver errors invalidate the
failed transport, discard partial receive batches and queued commands, and keep
sends inert until the existing recovery policy rebuilds it. Replay history is
preserved until a new session is created; configuration errors still fail validation.

The disarmed rover listens on its current channel for three seconds after the
last authenticated data packet, or after startup, before beginning its bounded
channel search. Short packet gaps do not move it away from the gateway. Search
steps remain 300ms apart and never run while armed. Motor and operator deadlines
remain shorter and expire independently of this recovery waiting period.

Radio polling sends a due session announcement before ordinary telemetry can
replace it in the outbound slot. This permits either board to start first.
USB command batching still defers flushing until stop priority is resolved;
reconnection never grants movement authority by itself.

Recovery uses new boot nonces and clears queued commands, permits and operator
ownership. Rover outputs are stopped before recovery; the new rover session starts
disarmed. The dashboard handshakes automatically over the existing USB connection,
but driving requires a new button/key press. Existing operator, drive and watchdog
timeouts remain unchanged. There are no periodic restarts of a healthy connection.
This can recover a stalled radio/session; it cannot supply power to an unpowered rover.

USB command replies and telemetry share a bounded output scheduler. It fills up to
four writes of at most 64 bytes each per tick, preserving partial lines, and gives
the latest telemetry a turn after at most three queued reply/announcement lines.
This prevents command traffic from starving telemetry and causing apparent radio
disconnects, lost held-key control, or cleared steering selection. It does not
extend any freshness or stopping deadline.

While a held drive/steering action renews DRIVE every100ms, the browser omits its
duplicate USB heartbeat. Any valid owned DRIVE already renews that same200ms USB
lease. Idle and pre-arm controls continue heartbeats; release still stops
propulsion, and a failed/lost control stream still expires at existing deadlines.

In `manual_rc`, hold A/D or the left/right arrow keys to adjust the steering
target gradually. Releasing steering keys holds the chosen angle; W/S does not
re-centre it. The rate is 0.5 normalized units/second (about 2s from centre to either
configured limit); a tap or steering-button click nudges 5% of the centre-to-limit
range. Opposite steering keys held together pause adjustment. Centre/C clears
held steering and selects neutral. Focus loss, emergency stop, a session or
channel change, or a USB disconnect cancels held-key recovery. Servo pulse limits and
all control deadlines remain unchanged; percentage is configured travel, not a
measured wheel angle.
