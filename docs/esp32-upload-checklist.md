# Two-ESP32 configuration and upload checklist

Updated 2026-12-02 for the revised TB6612FNG/DS18B20/MQ-2/IRLZ44N hardware. Follow
[bringup.md](bringup.md) for exact package, private-config, backup, Thonny and
mpremote commands, [diagram-corrections.md](diagram-corrections.md) for changes before soldering, and [hardware.md](hardware.md) for pin-to-pin wiring.

## 1. Assign and identify boards

- [x] Intended board 1 role: motion (parallel rear motors, steering; explicit timed demo without extra sensors).
- [x] Intended board 2 role: hazard (gas, temperature, fan, TFT, Wi-Fi dashboard).
- [x] Both boards individually reached a MicroPython prompt in Thonny.
- [ ] Label the boards **1 — CAR** and **2 — GAS/FAN**; identify regular versus
  Reverse TFT from PCB/product markings. USB port and firmware version are not
  unique board identifiers. No new physical firmware has been uploaded.

## 2. Select a template and create the editable file

The role/profile templates are in `firmware/configs/`:

| Board | Regular template | Reverse template |
| --- | --- | --- |
| Car | `adafruit_feather_esp32s3_tft.motion.json` | `adafruit_feather_esp32s3_reverse_tft.motion.json` |
| Gas/fan | `adafruit_feather_esp32s3_tft.hazard.json` | `adafruit_feather_esp32s3_reverse_tft.hazard.json` |

Generate a new private **config.local.json** using `tools/configure_board.py`
with the selected role/profile and desired output path. Open that generated file
in Thonny's **This computer** pane. This is the file where you edit GPIOs,
calibration, motor inversion, fan polarity and local credentials. Use numeric
ESP32 GPIO numbers from the worksheet, not assumed D-label numbers.

- [ ] Confirm every proposed `pins` assignment against actual wiring and the
  selected Feather variant. The templates are not physical verification.
- [ ] Keep `hardware_confirmed: false` and retreat false for bench work.
- [ ] Check the selected bench test's wiring and power, then set only
  `bench_confirmed: true` to run that explicit test.
- [ ] Preserve local configs and credentials outside Git. The configuration
  factory refuses to overwrite them; the packager never embeds them.

The old `artifacts/firmware/2026-12-02-motion` and `2026-12-02-hazard` packages
from the earlier software demonstration are not refreshed automatically. Do not
upload those old configs as if they contained the new board profile/calibration.
Build fresh packages and transfer only physically verified values.

## 3. Bring up one subsystem at a time

- [ ] Back up existing board files before replacing incompatible course boot.py
  and main.py. The project boot.py never connects to Berkeley-IoT or any Wi-Fi.
- [ ] Motion alone: blink, shared parallel motor group, physical motor polarity, stopped
  reversal dead time, then MG90S center and small endpoint adjustments.
- [ ] Confirm `timed_demo` and its absent-sensor limitations; no ultrasonic/IMU/INA219 is required in this selected mode.
- [ ] Hazard alone: identify gas/temperature parts, check voltages, establish raw
  thresholds, measure MOSFET polarity/compatibility, then test the 5V fan.
- [ ] Test UART with crossed TX/RX and common ground, then Hazard AP independently.

## 4. Restore production and integrate

- [ ] Complete the physical bench checklist and set hardware_confirmed true only
  after the installed sensors, power and wiring are confirmed. Set Motion `timed_demo_confirmed` only after verifying the supervised clear-path setup.
- [ ] Upload package **contents** to the board root: boot.py, main.py,
  config.local.json and shared/. Hazard also requires gateway.py and dashboard/.
  Bench packages use bringup/ instead of the production gateway/dashboard.
- [ ] Upload main.py last, reboot with load power disconnected, verify startup.
- [ ] Join Hazard's configured AP, open its printed IP, enter the local token.
- [ ] With wheels lifted, verify manual expiry, peer timeout, hazard/fault stops,
  emergency-stop latch, reset/rearm, and watchdog behavior before a floor test.
- [ ] Test a straight clear mock tunnel; reverse stays disabled until the rear
  path has been confirmed clear. Timed reversing does not measure return position.

Still unresolved: exact PCB revision and actual module ratings, electrical
ratings/compatibility, measured power behavior and actual mechanical calibration.
See the full [unresolved hardware list](hardware.md#unresolved-physical-specifications).
