# Independent bring-up and production upload

Start with **one Motion Feather, two TT motors and the MG90S**. Production
readiness checks stay enabled; use the independent tests while other sensors or
the second board are absent. No script starts a motor, servo sweep, fan or AP on
import or reboot. Actuator tests require explicit REPL calls and
`bench_confirmed: true` after checking just the selected test's wiring.

## Prepare a package and private configuration on the Mac

Run from the repository root. Output directories must be new; the packager never
overwrites a previous package or copies local credentials.

```sh
python3 tools/package_firmware.py bringup /tmp/hazmat-motor-bench --test motor_test
python3 tools/package_firmware.py bringup /tmp/hazmat-servo-bench --test servo_test
python3 tools/package_firmware.py bringup /tmp/hazmat-fan-bench --test fan_test
python3 tools/package_firmware.py bringup /tmp/hazmat-sensor-bench --test sensor_test
python3 tools/package_firmware.py bringup /tmp/hazmat-uart-bench --test uart_test
python3 tools/package_firmware.py bringup /tmp/hazmat-wifi-bench --test wifi_test
python3 tools/package_firmware.py bringup /tmp/hazmat-blink-bench --test blink
```

Select the exact board profile for **each** physical board. Examples below use
the regular TFT; substitute `adafruit_feather_esp32s3_reverse_tft` for Reverse.

```sh
python3 tools/configure_board.py motion adafruit_feather_esp32s3_tft /tmp/hazmat-motor-bench/config.local.json
python3 tools/configure_board.py hazard adafruit_feather_esp32s3_tft /tmp/hazmat-fan-bench/config.local.json
```

The factory generates a new private AP password/token only for Hazard; it
refuses to overwrite an existing config. Never publish that file. The checked-in
templates in `firmware/configs/` contain proposed GPIOs, not verified wiring.
Open the generated `config.local.json` in Thonny, compare every used GPIO to
the [variant wiring worksheet](hardware.md), and set `bench_confirmed: true`
only after that test's power and signals are checked. `hardware_confirmed`
stays false during independent bench work. Tests validate only their selected
signals. The selected timed demo explicitly has no obstacle, tilt or power sensing; it never fabricates sensor readings. Legacy sensor-guarded mode retains its real-sensor requirements.

For another bench package on the same board, copy its checked local config
to the new package's root instead of generating new credentials. Preserve each
board's own config separately. The diagram selects `fan_active_high: true` for the bare low-side IRLZ44N; verify the gate-drive performance before connecting the fan load. The revised Hazard template selects DS18B20 with `temp_onewire: 6`; verify external 3.3V power and the 4.7k pull-up to 3.3V. Legacy TMP36 requires an analog sensor and `temp_adc` instead.
Physical gas warmup, divider scale and raw warning/danger thresholds remain `null` until the gas sensor
and circuit are identified. Raw gas bench reads do not require those values;
production refuses an unconfirmed warmup/scale.

## Back up old board files before replacing them

Disconnect motor/fan load power and isolate external Feather 5V from USB. Connect
one physically labeled board at a time. In Thonny, select its USB port, press
Stop, and use **View -> Files** to inspect the device filesystem. Save copies of
`boot.py`, `main.py`, local config and any course libraries to a private backup
folder on the Mac. Keep a list of other files. After checking those backups,
remove only the incompatible old `boot.py` and `main.py`; replace project
`shared/`/`bringup/` libraries from the selected package. Do not erase the board
or delete unrelated files. A course boot script connecting to Berkeley-IoT must
not remain as `/boot.py`, and helper code that runs that connection must not
be imported by the project. Store old boot code off the device, not under an
autoloaded name.

Optional mpremote equivalent (install the official tool separately if needed):

```sh
mpremote connect list
mpremote connect /dev/cu.usbmodem2101 repl
```

At the terminal, press Ctrl-C to stop old code, then Ctrl-] to exit. Close Thonny's
serial connection before using mpremote. Use the actual current port below.
`resume` avoids an automatic soft reset that could rerun the old Wi-Fi boot loop.

```sh
mkdir -p artifacts/board-backup/motion
mpremote connect /dev/cu.usbmodem2101 resume fs ls
mpremote connect /dev/cu.usbmodem2101 resume fs cp :boot.py artifacts/board-backup/motion/boot.py
mpremote connect /dev/cu.usbmodem2101 resume fs cp :main.py artifacts/board-backup/motion/main.py
```

Skip nonexistent files; copy local config and any additional course files found
in `fs ls` too. Check the backups before these specific removals:

```sh
mpremote connect /dev/cu.usbmodem2101 resume fs rm :boot.py
mpremote connect /dev/cu.usbmodem2101 resume fs rm :main.py
```

Do not run a recursive root erase. These instructions remove existing startup
files only after backup; this implementation task has not deleted board files.

## Upload and explicitly exercise one test

In Thonny's computer pane, open the selected package. Upload `boot.py`, `shared/`,
`bringup/` and that board's `config.local.json` to the device root, preserving
folder names. Upload `main.py` last. It prints a readiness message only. Restart
with load power disconnected, then follow the electrical bench checklist before
restoring the selected load supply. The outer package directory is not uploaded.

Equivalent motor-package upload commands:

```sh
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-motor-bench/boot.py :boot.py
mpremote connect /dev/cu.usbmodem2101 resume fs cp -r /tmp/hazmat-motor-bench/shared :
mpremote connect /dev/cu.usbmodem2101 resume fs cp -r /tmp/hazmat-motor-bench/bringup :
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-motor-bench/config.local.json :config.local.json
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-motor-bench/main.py :main.py
mpremote connect /dev/cu.usbmodem2101 soft-reset repl
```

Run the commands for the selected test in the board REPL:

```python
# Wheels raised; verified/current-limited motor rail; STBY hardwired to3.3V.
# Both rear motors share channel A; no GPIO14 connection to STBY.
from bringup.motor_test import MotorTest
motor = MotorTest()          # Both outputs remain disabled.
motor.pulse('both', 0.15, 300)   # Both parallel rear motors.
motor.pulse('both', -0.15, 300)
motor.stop()
```

Pulses are at most 2 seconds and ±0.2 throttle. Exceptions and Ctrl-C attempt
to stop both motors. Record `motor_inverted` for the parallel group so
positive means physical forward. Verify dead time on a scope if available.

```python
# Separate servo package; detach linkage first, then test short safe travel.
from bringup.servo_test import ServoTest
servo = ServoTest()          # PWM initially disabled; no automatic centering.
servo.center()              # Explicit 1500us center, or configured center.
servo.adjust(5)             # Up to 20us per call; clamps to configured limits.
servo.adjust(-5)
servo.settings()            # Current pulse plus configured endpoints.
servo.stop()
```

Begin with 1400/1500/1600us min/center/max at 50Hz. Record mechanically verified
`servo_min_us`, `servo_center_us`, `servo_max_us` and `servo_inverted` in the
local config. Use asymmetric endpoints if needed; never automatically sweep
180 degrees with the steering linkage attached.

```python
# Hazard packages, one at a time; fan switch polarity must already be measured.
from bringup.fan_test import FanTest
fan = FanTest()             # Off initially.
fan.on(1000)                # Returns off after a bounded pulse, at most 5s.
fan.off()

from bringup.sensor_test import SensorTest
sensor = SensorTest()
sensor.read('gas')          # gas_raw and gas_uv (ADC-pin voltage, when supported).
# Run these three lines together (paste as one block into Thonny):
from time import sleep_ms
sensor.read('temperature')  # DS18B20 starts conversion; temperature_c is None initially.
sleep_ms(800)              # Bench REPL only; production conversion never sleeps here.
sensor.read('temperature')  # Completed conversion.
# A gap over 2s restarts conversion; repeat this timed pair after a pause.
# The diagram-only build has no ultrasonic/IMU/INA219.
# Read those only in a separately wired legacy sensor-guarded build.
```

Only read sensors that are physically connected/configured.
Rail ADC readings produce a production fault; a floating disconnected analog
input can still look plausible. Proper bias/protection and a bench disconnect
test are needed. `gas_adc_scale` documents the divider; it does not establish
ppm or calibrate the raw warning/danger thresholds. `gas_uv` is the ADC pin's
measurement, not a calibrated gas concentration.

```python
# UART test on both boards, with crossed TX/RX and common ground.
from bringup.uart_test import UARTTest
uart = UARTTest()
uart.run(10000)             # Run on both boards; count frames, reboot peer, retry.

# Hazard-only Wi-Fi package: protected AP, no external network connection.
from bringup.wifi_test import start
ap = start()               # Prints actual AP IP; dashboard needs production app.
ap.active(False)

from bringup.blink import blink
blink()                    # Onboard red LED only, three flashes.
```

UART uses the existing session/sequence framing and repeated hello, with no
arm/drive messages. The Wi-Fi test has two bounded AP initialization attempts,
clears old STA reconnect intent and never calls STA.connect. Network API aliases
were checked against MicroPython [1.28](https://github.com/micropython/micropython/blob/v1.28.0/ports/esp32/network_wlan.c)
and [1.29](https://github.com/micropython/micropython/blob/v1.29.0/ports/esp32/network_wlan.c).
The physical Wi-Fi Internal State Error still needs a real-board regression test.
An enable/configure fallback covers SDKs that require an active AP before
configuration; the dashboard listener is opened only after protected settings
have succeeded. Configuration errors or interrupts deactivate created interfaces.

The packager copies an explicit file manifest and rejects credentials in public
example JSON. Private configs, backups and arbitrary files under shared/, configs/
or dashboard/ are not included in generated packages.

## Restore production after the independent tests pass

```sh
python3 tools/package_firmware.py motion /tmp/hazmat-motion-production
python3 tools/package_firmware.py hazard /tmp/hazmat-hazard-production
```

Copy each board's calibrated private config into its production package. Verify
the actual diagram wiring, gas thresholds, fan gate drive and power conditions; Motion also requires explicit `timed_demo_confirmed` acknowledging absent obstacle/tilt/power sensing;
then set `hardware_confirmed: true`, leaving retreat false. Upload `boot.py`,
`shared/`, config and `main.py`; Hazard also needs root `gateway.py` and
`dashboard/`. Use the same Thonny process or these additional Hazard commands:

```sh
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-hazard-production/boot.py :boot.py
mpremote connect /dev/cu.usbmodem2101 resume fs cp -r /tmp/hazmat-hazard-production/shared :
mpremote connect /dev/cu.usbmodem2101 resume fs cp -r /tmp/hazmat-hazard-production/dashboard :
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-hazard-production/gateway.py :gateway.py
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-hazard-production/config.local.json :config.local.json
mpremote connect /dev/cu.usbmodem2101 resume fs cp /tmp/hazmat-hazard-production/main.py :main.py
```

For Motion, use its production directory and omit dashboard/gateway. Restart
with motor power disconnected first. Production never imports `bringup/`.
Join Hazard's AP, open its printed dashboard IP, enter its local operator token,
then complete [production acceptance](bench-test.md). [mpremote command reference](https://docs.micropython.org/en/v1.28.0/reference/mpremote.html).
