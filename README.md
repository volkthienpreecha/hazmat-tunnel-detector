# Hazmat Tunnel Detector

MECH100 inspection rover with an onboard sensor/controller ESP32 and an external
USB ESP-NOW gateway. The earlier dual-board UART applications and simulator are
retained for reference.

## Current ESP-NOW build

The former Hazard board is the rover; the former Motion board is the external
USB gateway. Encrypted, authenticated ESP-NOW carries telemetry and acknowledged
commands. The gateway has no motor or sensor GPIOs. Both installed boards remain
in USB-powered bench mode with propulsion and servo outputs disabled.

Use the [current architecture, wiring and deployment guide](docs/espnow-deployment.md)
and [recorded bench results](docs/espnow-results.md). This architecture uses two TB6612 channels: A PWM/AIN1/AIN2 on GPIO16/17/18,
B PWM/BIN1/BIN2 on GPIO8/14/15. STBY is physically tied to3.3V and has no
control GPIO. Steering uses GPIO35 (MOSI, with TFT disabled); the fan MOSFET signal
uses D9/GPIO9. **The older Motion GPIO5/9/10 wiring below is legacy.**

The hosted dashboard includes a local USB operator panel. In Chrome, select the
external gateway with **Connect USB gateway**. Set forward and sampling times,
then explicitly arm and start an inspection after hardware acceptance. Defaults
are 8 seconds forward and 5 seconds stopped; optional return uses actual entry
time and requires a separately confirmed clear rear path. Bench mode deliberately
prevents arming or starting a moving demo.

For the current assembled wiring and actual test outcomes, see the
[final bring-up report](docs/final-bringup-results.md). Individual fan/servo/motor
tests are finite; failed hardware tests do not unlock production driving.

## Live local demo: no internet required

Use the laptop dashboard for the demonstration: rover sensors → ESP-NOW →
external USB gateway → laptop. The same page shows actual sensor cards and local
movement controls. Main cards refresh every 200 ms from the serial bridge and
expire with their source/radio ages. Temperature changes at its sensor conversion
rate; repeating a display refresh does not create a new measurement.

```sh
npm run build:cloud
python3 tools/operator_bridge.py IDENTIFIED_GATEWAY_PORT
```

The bridge requires `pyserial`. Open [the local console](http://127.0.0.1:8765/).
Sensor readings appear automatically without acquiring a control lease. Select
**Connect USB gateway** to open the arrows/WASD controls. Click an arrow for a
half-second forward/reverse action, or hold W/S (↑/↓) to drive continuously until
release. In the explicitly configured `manual_rc` profile, hold A/D (←/→) to
adjust steering gradually, taking about two seconds from centre to either limit.
Release A/D to keep that angle through W/S presses and releases. Steering arrow
clicks make small nudges; C or **Centre** straightens it. Release W/S to stop
propulsion. The page waits for the
rover's arm acknowledgment and fresh armed telemetry before moving. Opening the
page never arms or moves. Emergency stop stays latched until **Resume controls**
is explicitly selected. Bench and stale-link lockouts remain enforced; sensor
and hazard interlocks additionally apply in the guarded control profiles.
Sensor cards retain the last actual reading with an age timer and a stale label
when fresh data is unavailable; retained readings never authorize movement.
MQ-2 currently publishes raw ADC readings and is uncalibrated.

Vercel and Adafruit IO are optional monitoring/history paths. Omit
`--cloud-config` for an entirely local run; existing cloud deployment/configs are
preserved. Use the identified gateway port, not the sensor rover port, and close
other serial owners such as Thonny before starting the bridge.

## Hosted monitoring

The Vercel dashboard displays the latest gas, temperature, hazard and fan samples from Adafruit IO. It polls every ten seconds and shows each reading's age. A reading becomes stale after 30 seconds; its last value remains visible with a stale label. Empty feeds show dashes until the Hazard board publishes.

Set the server environment variables `ADAFRUIT_IO_USERNAME` and `ADAFRUIT_IO_KEY` in the Vercel project before deploying from the repository root. Mark the key sensitive. The checked-in Vercel configuration runs `npm run build:cloud`, serves the static assets in `dist/`, and routes `GET /api/state` to the server-side feed reader. Run `npm run test:cloud` after installing dependencies and Playwright Chromium to check the API and both browser layouts. Environmental monitoring uses Adafruit IO. Operator commands use local USB and ESP-NOW; they do not travel through Adafruit IO or the Vercel server.

## Try it without hardware

Requires Python 3.9+; the simulator has no Python package dependencies.

```sh
python3 -m simulator.server --timed-demo
```

Open [the local dashboard](http://127.0.0.1:8080). Enter operator token
`demo-token`, click **Connect controls**, then **Arm rover**. Hold the directional
buttons or use arrow/WASD keys to drive. Release to stop. **Emergency stop** or
Escape latches a stop; **Reset stop**, then rearm, to continue.

For an autonomous demo, arm and choose **Start inspection**. The rover drives
straight at 20% throttle for five seconds, then pauses for half a second.
Default behavior finishes stopped. To demonstrate the reverse exit as well,
start the simulator with:

```sh
python3 -m simulator.server --allow-retreat
```

With reverse enabled it reverses at 20% throttle for the elapsed entry time,
then stops and disarms. Select Gas hazard during entry to stop early and run
the fan: it waits five seconds for ventilation before the shortened reverse.
This is not mapping or guaranteed return to the starting point. Real retreat
requires an explicitly confirmed clear rear path; there is no rear range sensor.

On the motion board, `inspection_ms` (default 5000, timed-demo range 1..5000; legacy sensor-guarded range 1..120000) and
`turnaround_ms` (default 500, range 100..10000) are integer milliseconds in
`config.local.json`. Reverse requires `allow_clear_path_retreat: true` there.
Start only after positioning the rover at the entrance of a straight clear mock
tunnel. Match the duration to that setup; software does not detect the entrance
or tunnel end. In the selected timed demo, gas/temperature faults, emergency
stop and lost board telemetry stop/disarm the trip. Obstacle, tilt and power
protections are available only in legacy sensor-guarded mode with its sensors. Repeated Start
inspection commands cannot extend an active trip.

## Legacy UART architecture

| ESP32 #1 | ESP32 #2 |
| --- | --- |
| Rear motors and steering servo | Gas + temperature |
| Explicit timed demo; no motion sensors installed | Fan + optional TFT |
| Local motion safety + autonomous phases | Wi-Fi AP + dashboard/API |

Versioned UART connects the boards. Manual drive leases expire after 500 ms;
peer timeout is 1000 ms. Hazard and sensor faults inhibit motion. The dashboard
shows board-reported state and measurement age. Automatic inspection continues
without a held manual command, but still stops on peer/sensor faults.

## Legacy UART hardware and firmware

Start with [hardware design and wiring](docs/hardware.md), then the
[independent bring-up guide](docs/bringup.md) and [bench checklist](docs/bench-test.md).
Regular and Reverse TFT Feather templates in `firmware/configs/` contain proposed
GPIO assignments; the generic example remains unset and all examples remain
hardware-unconfirmed. The revised build selects TB6612FNG, DS18B20, MQ-2 and
IRLZ44N, with both rear motors in parallel on channel A and STBY tied high.
The user confirmed no ultrasonic/IMU/INA219; current templates explicitly select
a timed demo with no obstacle, tilt or battery/current sensing. Read the [diagram corrections](docs/diagram-corrections.md) before
soldering. Physical gas thresholds remain unset pending calibration; legacy
simulation thresholds are demonstration values.

1. Install an appropriate official MicroPython ESP32-S3 image for the exact board.
2. Choose the exact regular/reverse profile and create separate private configs
   with `tools/configure_board.py`; verify proposed pins against physical wiring.
   Follow the independent motor/servo tests before integrating the other board.
3. Package each board filesystem:

```sh
python3 tools/package_firmware.py motion /tmp/hazmat-motion
python3 tools/package_firmware.py hazard /tmp/hazmat-hazard
python3 tools/package_firmware.py bringup /tmp/hazmat-motor-bench --test motor_test
python3 tools/configure_board.py motion adafruit_feather_esp32s3_tft /tmp/hazmat-motor-bench/config.local.json
```

4. Add that board's `config.local.json` to its package, then upload the **contents**
   to its MicroPython filesystem using your course-approved tool (Thonny or mpremote).
   `boot.py`, `main.py`, `shared/` and, for the hazard board, `gateway.py` and `dashboard/`
   must be at the filesystem root. Reboot with motor power disconnected first.
5. Connect to the configured Hazmat-Rover AP, open the address printed on serial,
   and enter the configured operator token. No internet is needed.

Hardware support includes TB6612FNG GPIO-controlled standby and legacy L298N 1kHz PWM with legacy independent polarity/duty caps, plus the selected shared-channel parallel drive and
nonblocking reversal dead time, MG90S 50Hz calibrated/inverted steering, configurable
fan trigger polarity, analog gas and
nonblocking DS18B20, legacy TMP36, LSM6DSO-family registers, INA219 shunt/bus measurement and minimal ST7789
text output. These have **not been exercised on physical boards**. Exact GPIO,
ADC voltage accuracy, ultrasonic protocol, display offsets, RF range, watchdog
and MicroPython API compatibility require bench verification. Do not connect
motors or a fan to ESP32 GPIO power or breadboard current paths.

The project boot file never connects to Wi-Fi. Back up and replace old course
startup files first; Hazard alone starts a protected offline AP with bounded
recovery. [Flashing and restore commands](docs/bringup.md) include both Thonny and
mpremote. Existing local configs from earlier versions need the new `board`,
servo limits and fan polarity fields; do not assume they match the new templates.

## Tests

```sh
python3 -m unittest discover -s tests -v
npm ci
npx playwright install chromium
# Run the simulator in another terminal first:
npm run test:browser
```

The browser dependency is only for development checks; dashboard runtime needs
no Node, build step, CDN, account or cloud service. Browser test screenshots are
written to `output/playwright/` (ignored).

See [protocol](docs/protocol.md), [design](DESIGN.md) and
[implementation plan](docs/superpowers/plans/2026-11-08-hazmat-system.md).

## Project status

Software is a classroom prototype. It is not a certified gas detector or a safe
entry determination system. A local access point removes internet dependence;
it does not overcome underground radio attenuation. Assembly, electrical checks,
sensor calibration and chassis tests remain hardware work.

Design craft informed by [Unslop](https://github.com/heydamir/unslop) by Damir
Sokolovsky (CC BY 4.0), and [Apple Materials guidance](https://developer.apple.com/design/human-interface-guidelines/materials).

For optional Hazard-only cloud telemetry, see [Adafruit IO setup and bench checks](docs/adafruit-io.md).

## Configurable demo

Set forward and stopped-sampling times in the local Field console; Motion owns
the timers and validates its limits. Prepared defaults are8sforward/5ssampling,
with optional elapsed-time return only when physically enabled. See
[demo setup and software preview](docs/demo-setup.md). Installed hardware remains
in non-actuating bench mode until electrical/UART acceptance is complete.
