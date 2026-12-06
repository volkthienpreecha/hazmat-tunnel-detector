# Task: Adapt Hazmat Tunnel Detector firmware to finalized physical hardware

Work in the existing `volkthienpreecha/hazmat-tunnel-detector` repository. Implement the changes, not merely propose them.

## Objective

Prepare the existing dual-ESP32 MicroPython firmware for physical assembly and hardware bring-up. Preserve the current dashboard, simulator, UART protocol, autonomous inspection behavior and safety architecture.

Do not rewrite working subsystems unnecessarily.

## 1. Updated hardware inventory

The selected physical hardware is:

- Two Adafruit ESP32-S3 TFT Feather boards.
- Cokoino CKK0020 RC chassis.
- Two TT brushed DC gear motors, 1:48 reduction ratio.
- MG90S 180-degree steering servo.
- WWZMDiB L298N dual H-bridge motor driver.
- UMLIFE 120 × 120 × 25 mm nominal 5V brushless DC fan.
- Dual high-power MOSFET trigger switch module, Amazon ASIN B0DZP1NCVW.
- ZTW UBEC regulator, 6A continuous / 10A peak, selectable output, configured to 5V.
- ALLWIN five-port lever connectors for power distribution.
- Two 3.7V 18650 cells in a series holder, subject to physical verification.
- Existing gas sensor and other course-provided sensors.

The following component selections and exact electrical specifications still require physical confirmation:

- Regular versus reverse TFT Feather revision.
- Gas sensor model and maximum analog output voltage.
- Temperature sensor model.
- Ultrasonic sensor model.
- IMU and INA219 availability.
- Battery discharge capability.
- MOSFET compatibility with a 3.3V trigger and 5V load.
- UBEC input range and measured output regulation.

Do not invent specifications or mark hardware as confirmed without evidence.

## 2. Inspect the existing implementation

Review:

- `firmware/shared/hardware.py`
- `firmware/shared/control.py`
- `firmware/shared/runtime.py`
- `firmware/shared/protocol.py`
- `firmware/motion/main.py`
- `firmware/hazard/main.py`
- `firmware/hazard/gateway.py`
- `firmware/config.example.json`
- `tools/package_firmware.py`
- `docs/hardware.md`
- `docs/bench-test.md`
- `README.md`
- Existing tests and simulator.

The current Hardware class already implements two motor PWM channels, four motor direction outputs, servo PWM and fan GPIO switching.

Extend this implementation rather than creating a competing hardware architecture.

## 3. Adapt motor control for the L298N

Explicitly document and support the following mappings:

- Left motor PWM → ENA.
- Left motor direction A/B → IN1/IN2.
- Right motor PWM → ENB.
- Right motor direction A/B → IN3/IN4.
- Left motor → OUT1/OUT2.
- Right motor → OUT3/OUT4.

Keep the initial motor PWM frequency at 1 kHz.

Document that ENA and ENB jumpers must be removed when using external PWM control.

Document the L298N logic supply and onboard regulator jumper configuration. If supplying regulated 5V externally, disable the onboard regulator according to the actual module documentation. Never connect competing 5V outputs together.

Add configurable independent motor polarity settings because the left and right motors may be physically mirrored.

Add configurable motor PWM limits. Preserve the existing manual throttle limit of ±0.5 and autonomous throttle of 0.2 unless justified by measured hardware results.

Ensure both channels initialize disabled. Disable PWM before changing direction and implement a configurable, nonblocking reversal dead time where appropriate.

Add external enable pulldown requirements to the wiring documentation so motors remain disabled during boot and reset.

Do not depend on software PWM limits or the driver's voltage drop alone to guarantee motor voltage safety.

## 4. MG90S steering servo

Use 50 Hz PWM.

Extend the configuration with explicit minimum, center and maximum steering pulse widths in microseconds.

Start with conservative mechanical travel around the 1500 µs center position, such as 1400–1600 µs for the initial calibration.

Allow asymmetric steering endpoints and inverted steering direction.

Clamp every steering command to calibrated mechanical limits.

Do not automatically sweep through the full 180-degree servo range with the steering linkage attached.

Preserve the existing normalized steering command range of -1 to +1.

## 5. ESP32-S3 TFT Feather GPIO assignments

Research the official Adafruit pinouts for the regular and reverse TFT Feather variants.

Create board-specific GPIO assignment templates and a wiring worksheet.

Reserve GPIOs used internally by the TFT, flash, PSRAM, USB, buttons, board power-control circuitry and other onboard components.

Use ADC-capable exposed pins for analog sensors.

Do not copy generic ESP32 DevKit pin assignments from the Gemini conversation.

Validate:

- Valid GPIOs for the selected board.
- Input/output capabilities.
- ADC compatibility.
- Duplicate assignments.
- Conflicts with enabled display pins.
- Reserved or unavailable pins.
- Role-specific peripheral requirements.

Retain `hardware_confirmed: false` in example configurations.

If the selected peripherals exceed the available GPIOs, report the conflict explicitly and propose the minimum practical resolution. Do not silently remove sensors or safety functionality.

## 6. Fan and MOSFET control

The Hazard ESP32 controls the fan through the MOSFET module.

The fan receives power from the regulated 5V supply, never directly from an ESP32 GPIO.

Add configurable active-high/active-low fan polarity, defaulting to the verified behavior of the actual module.

Preserve the current environmental control policy:

- Normal: fan off.
- Warning: fan on.
- Danger: fan on.
- Sensor warmup: fan on.
- Sensor fault: fan on when the controller is operating.

Preserve existing gas filtering and clearing hysteresis.

Ensure the hardware documentation distinguishes between firmware-commanded fan state and the fan's actual electrical state during boot, reset or power failure.

Do not assume a two-wire brushless fan supports high-frequency PWM speed control. Use simple on/off control initially.

## 7. Implement independent hardware bring-up scripts

Create a `firmware/bringup/` directory containing standalone MicroPython tests.

Suggested files:

- `blink.py`
- `motor_test.py`
- `servo_test.py`
- `fan_test.py`
- `sensor_test.py`
- `uart_test.py`
- `wifi_test.py`

These tests must run independently of the full production firmware and must not require unrelated sensors or the second ESP32 to be connected.

### Motor test

Allow explicit REPL/operator commands to:

- Test left motor independently.
- Test right motor independently.
- Stop both motors.
- Test forward and reverse at low throttle.
- Confirm polarity.

Use short, bounded activation durations and default to stopped.

Do not automatically start motors when importing the module or rebooting the board.

Ensure exceptions and KeyboardInterrupt disable motor outputs.

### Servo test

Center the servo on explicit command.

Allow small pulse-width adjustments around center.

Make calibration values easy to record and transfer into the board configuration.

### Fan test

Allow explicit fan on/off commands.

Verify the MOSFET polarity.

### Sensor test

Print raw gas ADC values, ADC voltage where supported, temperature, ultrasonic distance, IMU readings and power measurements for individually selected sensors.

Do not require every sensor to be connected before testing one sensor.

### UART test

Test communication between the two ESP32s at the existing 115200 baud rate.

Verify TX/RX crossing, common ground, message transmission and recovery after one board resets.

### Wi-Fi test

Test the Hazard ESP32 access point independently.

Print the actual dashboard IP address.

The Motion ESP32 must not require Wi-Fi.

## 8. Fix startup and Wi-Fi handling

The team previously encountered `OSError: Wifi Internal State Error` because an old course `boot.py` repeatedly attempted to connect to Berkeley-IoT.

Provide a minimal project-owned `boot.py` that does not initiate Wi-Fi connections.

Document how to back up and remove incompatible files already present on each board before uploading the new firmware.

Initialize networking only in the appropriate Hazard ESP32 runtime.

Preserve the existing offline access-point architecture.

Make AP startup robust against soft resets, using bounded initialization and recovery rather than repeated uncontrolled connection attempts.

Verify the networking APIs against the selected MicroPython firmware version.

Never commit Wi-Fi credentials or operator tokens.

## 9. Preserve production safety behavior

Do not weaken the existing motion safety checks to make bench testing easier.

Preserve:

- Disarmed startup.
- 500 ms manual command expiry.
- 1000 ms peer timeout.
- Emergency-stop latching.
- Sensor readiness checks.
- Obstacle and tilt stopping.
- Battery voltage and current checks.
- Watchdog behavior.
- Hazard-triggered motion inhibition.
- Explicit rearming after faults.
- Disabled autonomous retreat by default.

Use the independent bring-up scripts when not all sensors are available.

Move configurable voltage, current and obstacle thresholds into configuration where appropriate, while preserving existing defaults and validating ranges.

Review whether sensor failures, disconnected analog inputs and startup exceptions are correctly represented as faults.

Ensure startup failures leave motor outputs disabled, including exceptions before the main control loop begins.

Do not report missing sensors as healthy or substitute fabricated readings in physical hardware mode.

## 10. Update gas sensor integration

Identify the actual sensor before selecting voltage scaling, warmup time or calibration.

Preserve raw ADC telemetry.

Make gas warning and danger thresholds configurable, with validated ordering and range.

Do not label raw ADC measurements as ppm without a legitimate calibration model.

Document the required voltage divider or level protection if the sensor output can exceed the ESP32 ADC's permitted voltage.

Keep simulated hazard injection separate from physical hardware operation.

## 11. Update power and wiring documentation

Update `docs/hardware.md` with the selected components and a complete pin-to-pin wiring table.

The proposed shared-battery topology is:

Battery → fuse → master switch → raw battery distribution.

Raw battery distribution supplies the L298N motor supply and ZTW UBEC input.

UBEC configured to 5V → regulated power distribution.

The regulated distribution supplies:

- MG90S servo.
- Both ESP32s through their permitted 5V power inputs.
- Gas sensor if its specifications require 5V.
- MOSFET-controlled 5V fan.
- L298N logic supply if required by the module configuration.

All grounds share a common reference.

The ALLWIN lever connectors replace a dedicated passive power distribution board.

Document how multiple connectors form separate battery-positive, regulated-positive and ground buses.

Explicitly prohibit:

- Connecting raw 7.4–8.4V battery voltage to the Feather's single-cell battery connector.
- Feeding 5V into a 3.3V GPIO.
- Powering motors, fan or servo directly through GPIO.
- Routing high-current actuator power through breadboard rails.
- Backfeeding USB power from the external supply.

Include battery protection, fuse selection, regulator verification, decoupling, wire ratings and strain relief.

If shared-supply testing reveals brownouts, document the option to isolate actuator and logic regulators rather than claiming the shared supply is validated.

## 12. Packaging and flashing

Extend `tools/package_firmware.py` to support packaging standalone bring-up tests separately from the motion and hazard production applications.

Include a minimal boot file.

Provide exact commands for:

- Creating the motion firmware package.
- Creating the hazard firmware package.
- Packaging individual bring-up tests.
- Uploading files using Thonny or mpremote.
- Creating separate local board configurations.
- Restoring production firmware after bench testing.

Do not embed credentials into generated packages.

## 13. Tests and acceptance criteria

Add or extend automated tests for:

- L298N direction and PWM behavior.
- Independent motor inversion.
- PWM clamping.
- Safe startup states.
- Direction reversal sequencing.
- Servo pulse-width calibration and clamping.
- Fan polarity.
- GPIO conflict detection.
- Invalid configuration rejection.
- Startup failures.
- Existing UART timeout and emergency-stop behavior.
- Gas threshold configuration.
- Firmware packaging.

Use mocked MicroPython hardware for host-side tests.

Run the existing Python unit tests and simulator integration tests. Run the browser tests if dashboard behavior changes.

Preserve backward compatibility with the simulator.

## 14. Required deliverables

Finish with:

1. Implemented firmware changes.
2. Independent hardware bring-up scripts.
3. Board-specific configuration templates.
4. Updated hardware BOM and wiring diagram.
5. Exact pin-to-pin wiring worksheet.
6. Flashing instructions.
7. Updated physical bench-test checklist.
8. Automated test results.
9. A concise summary of changed files.
10. A list of unresolved physical hardware specifications.

Clearly distinguish software-tested behavior from physically verified behavior.

Prioritize getting one ESP32 to independently control the two TT motors and MG90S steering servo. Then bring up the second ESP32's gas sensor and fan. Integrate UART and the dashboard only after the individual hardware tests pass.

Do not overengineer the project. This is a functional ME100 classroom demonstrator, not an industrial hazardous-environment robot.