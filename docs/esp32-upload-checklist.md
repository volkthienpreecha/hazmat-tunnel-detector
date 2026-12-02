# Two-ESP32 setup and upload checklist

Prepared 2026-12-02. Software is implemented; physical wiring and GPIOs still
need confirmation. Both boards were seen individually at a MicroPython prompt.

## Board assignment

- [x] Prepare board 1's local configuration with `role: "motion"` for the car.
- [x] Prepare board 2's local configuration with `role: "hazard"` for gas, fan
  and dashboard. The second board most recently connected is assigned this role.
- [ ] Put a physical **1 — CAR** label on the first board and **2 — GAS/FAN**
  on the second. These are intended roles; no role configuration was uploaded.

The first board showed MicroPython 1.29.0; the second showed 1.28.0. Versions
and the shared USB port name are not unique board identifiers. Connect one at
a time while uploading and check its physical label.

## Exactly which files to edit

Open these files on **This computer** in Thonny:

| Board | Local file to open |
| --- | --- |
| 1 — car/motion | `artifacts/firmware/2026-12-02-motion/config.local.json` |
| 2 — gas/fan/dashboard | `artifacts/firmware/2026-12-02-hazard/config.local.json` |

Each upload folder already contains the corresponding firmware package. Edit
`config.local.json`, not `config.example.json` or the controller's `main.py`.
These generated folders and local credentials are ignored by Git. Rebuilding
into a new folder does not transfer these local configurations automatically.

- [ ] Identify the exact Feather revision and attached sensor/driver models.
- [ ] In each file's `pins` object replace relevant `null` values with confirmed
  **numeric ESP32 GPIO numbers** from the board's pinout and actual wiring.
  Use JSON numbers, not strings such as "D5" or board-label guesses.
- [ ] Keep unused optional `i2c_power` null unless that board needs it; keep
  the display disabled until its pins and model are confirmed.
- [ ] Check every signal voltage and power connection, including gas output,
  ultrasonic echo, fan supply, motor driver, common ground and reset pulldowns.
- [ ] Set `hardware_confirmed` true only after this wiring check.
- [ ] Keep `allow_clear_path_retreat` false during first hardware tests.

### Board 1 GPIO worksheet

| Config key | Wire goes to |
| --- | --- |
| uart_tx | Board 2's configured uart_rx |
| uart_rx | Board 2's configured uart_tx |
| sda, scl | IMU and INA219 I2C signals |
| i2c_power | Optional board I2C power-enable GPIO |
| motor_left_pwm, motor_left_a, motor_left_b | Left motor driver's PWM, IN1, IN2 |
| motor_right_pwm, motor_right_a, motor_right_b | Right motor driver's PWM, IN1, IN2 |
| servo | Steering servo signal |
| trig, echo | Front ultrasonic trigger and echo |

Confirm IMU/power addresses, actual shunt resistance and servo pulse range.

### Board 2 GPIO worksheet

| Config key | Wire goes to |
| --- | --- |
| uart_tx | Board 1's configured uart_rx |
| uart_rx | Board 1's configured uart_tx |
| gas_adc | Compatible analog gas output through any required protection/divider |
| temp_adc | Confirmed compatible temperature sensor output |
| fan | Fan MOSFET driver's control input |

- [ ] Confirm the temperature model: current driver supports **TMP36 only**.
  Set `temperature_model` to `TMP36` only when that is the actual part.
- [ ] Confirm gas warmup, circuit and thresholds for the actual gas sensor.
  Existing thresholds are raw ADC demo values, not calibrated ppm.
- [x] Generate a local AP password and operator token for board 2. Both are in
  that board's local configuration; do not publish or commit the file.

## Upload with Thonny — once wiring/configuration are confirmed

- [ ] Disconnect motor and fan load power for initial upload and logic tests.
- [ ] Connect the intended board using the USB data cable. In Thonny select
  MicroPython (ESP32) and the actual available USB serial port.
- [ ] Enable **View -> Files**. In the computer pane navigate into that board's
  upload folder. Upload its contents to the MicroPython device filesystem root,
  preserving folder names. Upload main.py last, then restart only when ready.

Board 1 device root:

```text
/main.py
/config.local.json
/shared/                 (all files in this folder)
```

Board 2 device root:

```text
/main.py
/config.local.json
/gateway.py
/shared/                 (all files in this folder)
/dashboard/              (all files in this folder)
```

Do not upload an outer `2026-12-02-motion` or `2026-12-02-hazard` folder as the
device's application directory. `config.example.json` is only a template and
does not replace the required root `/config.local.json`.

## Connect and test

- [ ] Wire crossed UART TX/RX and common ground with load power disconnected.
- [ ] Verify normal sensor readings, warmup and fresh two-board telemetry.
- [ ] On board 2, read `Dashboard address:` in Thonny. Connect the laptop/phone
  to its configured `Hazmat-Rover` Wi-Fi, using its local `ap_password`.
- [ ] Open the printed address in a browser and enter `operator_token` in the
  dashboard. Neither a router nor internet is required for this connection.
- [ ] Test the fan driver separately, then lifted-wheel motor and steering
  tests, stop, UART disconnect and sensor faults using `docs/bench-test.md`.
- [ ] Only after these checks, test a straight clear mock tunnel and explicitly
  enable reverse on the motion board if the rear path is confirmed clear.

Still needed from the physical setup: exact part models and a pin/wire mapping
or clear photographs of both boards and their connections. GPIO values cannot
be determined from USB connectivity alone.
