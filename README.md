# Hazmat Tunnel Detector

A small inspection rover that sends temperature, gas-sensor and distance readings
to a laptop while an operator drives it. The local dashboard combines those
readings with steering, motor and fan controls, plus temperature and gas history.

The current build uses two ESP32s: one on the rover and one plugged into the
laptop. They exchange commands and telemetry over ESP-NOW, so local operation
does not need internet access.

## How it works

The **rover ESP32** reads a DS18B20 temperature sensor, an MQ-2 gas sensor and an
RCWL-1601 ultrasonic sensor. It also controls the steering servo, two rear motors
through a TB6612FNG driver, and a MOSFET-switched fan.

The **gateway ESP32** stays connected to the laptop by USB. It relays commands
and readings over encrypted, authenticated ESP-NOW. No sensors or actuators are
wired to the gateway, and no UART wires are needed between the two boards.

```text
Local browser ↔ USB gateway ↔ ESP-NOW ↔ Rover ESP32 ↔ Sensors and actuators
```

Adafruit IO and Vercel are optional monitoring paths. Driving uses the local
console and does not depend on either service.

## Run the local console

Start with a paired rover and gateway running their matching continuous-control
firmware. See
[continuous-control deployment](docs/control-stream.md) for setup and rollback.
You need
Python 3.9 or later, Node.js 22 (used in CI), and `pyserial` in your Python
environment. Install `pyserial` with `python3 -m pip install pyserial` inside an
activated virtual environment.

From the repository root:

```sh
npm ci
npm run build:cloud
python3 -m serial.tools.list_ports -v
python3 tools/operator_bridge.py YOUR_GATEWAY_PORT
```

Replace `YOUR_GATEWAY_PORT` with the external gateway's serial port. Identify the
board rather than relying on a suffix such as `101` or `2101`; port names can
change after reconnection. Close Thonny or any other program using that port.

Open [the local console](http://127.0.0.1:8765/) and select **Connect USB gateway**
to enable the control panel. Sensor readings appear without connecting the
controls. Opening the page alone does not arm or move the rover.

### Driving and steering

These controls describe the configured `manual_rc` profile:

| Control | What it does |
| --- | --- |
| Hold W / ↑ | Drive forward until released |
| Hold S / ↓ | Drive backward until released |
| Hold A / ← | Gradually adjust steering left |
| Hold D / → | Gradually adjust steering right |
| Release A or D | Keep the selected steering angle |
| C / Centre | Straighten the steering |
| Hold a direction button | Drive or adjust steering as with the corresponding key |
| Fan on / Auto | Force the fan on, or let the DOUT trigger control it |
| F | Toggle between forced fan on and Auto |
| Space / Escape / Emergency stop | Stop and latch the controls |

Steering adjustment is 50% faster than the original rate. C/Centre returns to
the straight-ahead setting calibrated on this rover. W/S
preserves the selected angle, so you can steer first and then drive through a
turn. Holding both steering directions pauses adjustment. Use **Resume controls**
to clear an emergency stop when ready to continue.

The console shows the rover's configured throttle cap. The rover example uses 20%;
the supervised hardware test profile has used 50%. Servo travel comes from the
board's configured pulse limits; the displayed percentage is not a measured
wheel angle.

In `manual_rc`, environmental alarms remain visible without blocking driving.
With the configured MQ-2 DOUT input, a fresh trigger automatically runs the fan
while the control stream is connected. Fan on forces it on; Auto follows DOUT.
Emergency stop and command expiry still switch the fan off. The forward-distance
check is separate: a fresh,
valid reading below 5 cm suppresses forward throttle, while reverse, steering
and fan control remain available. Readings older than 500 ms, invalid readings
and missing readings do not block forward movement. Held forward input resumes
when the blocking condition no longer applies. Guarded profiles apply their hazard and obstacle
interlocks. Both modes retain communication timeouts, emergency stopping and
watchdog handling.

### Readings and connection status

The dashboard updates readings without reloading the page. If a sensor stops
reporting, its last reading stays visible with its age and a stale label. The
history plots show received samples and leave gaps where data is unavailable.
Temperature uses a fixed 15–25°C axis. The temperature graph flags danger above
the first 30 seconds' average plus 2°C for the current page session. Gas uses an adaptive axis spanning at least
512 raw ADC counts, with its current range labelled below the plot. Thresholds
outside that range are listed rather than forcing small changes into a flat line.
The current MQ-2 wiring uses DOUT through the existing divider into GPIO5.
The operator observed about 20,000 ADC counts with the indicator off and 5,000
with it on; the initial active-low threshold is 12,500. The card shows TRIGGERED
or CLEAR, and the graph shows the actual divided input level. These are digital
threshold indications, not ppm or identification of a gas. The analog gas
thresholds below apply only when `gas_output` is `analog`.

The rover example configuration uses these thresholds:

| Measurement | Warning | Danger / obstacle |
| --- | --- | --- |
| Temperature | 35°C | 40°C |
| Gas response | 30,000 raw ADC | 45,000 raw ADC |
| Front distance | — | Below 25 cm in guarded mode |

Temperature or gas can raise an environmental alarm independently. Warm-up and
sensor faults have their own states. Thresholds are configurable; gas response
still needs calibration for the sensor and its environment.

If radio traffic stops, the boards attempt recovery after three seconds and
increase the retry delay up to 30 seconds. Motion commands expire before that
recovery begins. A brief radio interruption or temporary RC control timeout can
resume a single held direction key once per hold. The browser needs a new key
repeat within one second, an intact USB link, the same sessions and channel,
and the usual arm handshake. A restart, channel change or USB interruption
requires a new press.

The local bridge also reopens the identified gateway after a USB interruption,
even if its port name changes. The browser stays open and repeats its handshake;
old steering and held-key commands are cleared before controls become available
again.

The bridge writes rotating link diagnostics to `artifacts/espnow-link.jsonl`.
The log captures USB interruptions, gateway telemetry gaps, radio and channel
changes, and the rover's last reported motion state and stop reason.
Temporary local HTTP interruptions also reconnect automatically. A failed write
is discarded, and recovery requires a new control gesture. Radio driver failures
stay offline for a bounded retry instead of abandoning the running application.

## Current rover wiring

The current profile targets the **Adafruit Feather ESP32-S3 TFT**. The table uses
GPIO numbers. Steering uses GPIO37, replacing the earlier GPIO35 assignment.

| Signal | Rover GPIO |
| --- | --- |
| MQ-2 analog input, through a suitable voltage divider | 5 |
| DS18B20 data | 6 |
| Fan MOSFET control | 9 / D9 |
| RCWL-1601 trigger / echo | 11 / 12 |
| Motor A: PWMA / AIN1 / AIN2 | 16 / 17 / 18 |
| Motor B: PWMB / BIN1 / BIN2 | 8 / 14 / 15 |
| Steering servo signal | 37 / MI / MISO |
| TB6612FNG STBY | Tied to 3.3V; no GPIO |

Each motor has its own driver channel: one across AO1/AO2 and the other across
BO1/BO2. GPIO14 is BIN1, so it cannot also control STBY. Keep the TFT disabled
while GPIO37 is used for steering.

Use a regulated 5V supply for the rover's VBUS/USB power input and a common
ground. Disconnect the rover's USB cable before feeding external 5V into VBUS
unless USB power isolation has been verified. Never connect the raw motor
battery to VBUS. The gateway stays plugged into the laptop.

Match the motor supply to the motors' voltage and current ratings. A PWM cap
does not make an excessive supply voltage safe. Motor, servo and fan load current
must not pass through ESP32 GPIOs or breadboard signal wiring.

See the [ESP-NOW deployment guide](docs/espnow-deployment.md) for pairing, board
identification, configuration and the full wiring notes.

## Firmware setup

Back up both boards before uploading. Keep each board's private
`config.local.json`, pairing keys and any cloud credentials out of Git.

The packaging tool creates separate filesystems for the two roles:

```sh
python3 tools/package_firmware.py rover artifacts/rover-package
python3 tools/package_firmware.py gateway artifacts/gateway-package
```

Choose fresh output directories; the tool refuses to overwrite an existing
package. Add the matching private configuration to each package, then follow the
[deployment instructions](docs/espnow-deployment.md) to upload it to the correct
board. Public configurations start in non-actuating bench mode with hardware
confirmation flags unset. They need private pairing details and the appropriate
hardware checks before driving is enabled.

## Development and verification

Run the Python and local/cloud dashboard checks with:

```sh
python3 -m unittest discover -s tests -v
npm ci
npx playwright install chromium
npm run test:cloud
```

To explore the earlier simulator without hardware, run
`python3 -m simulator.server` and open [localhost:8080](http://127.0.0.1:8080/).
With that server running, `npm run test:browser` checks its dashboard. The
simulator retains the older guarded and timed-inspection controls; it does not
represent every interaction in the current ESP-NOW console.

Recent supervised hardware sessions confirmed both rear motors running together,
fan switching, held-key driving and gradual steering in both directions. Those
observations do not establish long-term reliability, tunnel radio range, motor
stall-current suitability or battery-powered stability. The system is not a
certified gas detector or a basis for deciding whether a tunnel is safe to enter.

### Further reading

- [ESP-NOW setup, wiring and recovery](docs/espnow-deployment.md)
- [Independent subsystem tests and restore procedures](docs/bringup.md)
- [Bench checklist](docs/bench-test.md)
- [Adafruit IO configuration](docs/adafruit-io.md)
- [Protocol reference](docs/protocol.md)
- [Earlier bring-up results](docs/final-bringup-results.md), recorded at the wiring
  and firmware revision described in that report

The older `motion` and `hazard` packages, UART design and timed-inspection code
remain in the repository for reference. Use the current `rover` and `gateway`
profiles for the wiring above.

Dashboard design was informed by [Unslop](https://github.com/heydamir/unslop) by
Damir Sokolovsky (CC BY 4.0) and
[Apple's Materials guidance](https://developer.apple.com/design/human-interface-guidelines/materials).
