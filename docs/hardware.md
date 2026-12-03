# Hardware and wiring

Updated for the revised TB6612FNG / DS18B20 / MQ-2 diagram and the user-confirmed IRLZ44N. Use this corrected worksheet for assembly; see [diagram corrections and soldering checklist](diagram-corrections.md). The older inventory and design spec are historical. The pin assignments match the published Feather designs. The actual board revisions, component labels, wiring, and electrical measurements still need bench confirmation. Keep `hardware_confirmed: false` in the examples and in each local configuration until its physical checks pass.

## Selected components

| Part | Quantity | What to verify on the bench |
| --- | ---: | --- |
| Adafruit ESP32-S3 TFT Feather | 2 | Identify regular TFT product 5483 or Reverse TFT product 5691/6303 on each board. Record the PCB markings and firmware version. |
| Cokoino CKK0020 RC chassis | 1 | Check steering clearance, rear motor orientation, and secure mounts. |
| TT brushed DC gear motor, 1:48 | 2 | Record the exact motor variant, voltage range, no-load current, stall rating, and polarity. The gear ratio does not identify the motor winding. |
| MG90S 180° steering servo | 1 | Verify supply range, current, connector order, 3.3 V signal compatibility, and safe linkage travel. |
| TB6612FNG dual H-bridge breakout | 1 | Verify VCC/VM/STBY terminals, breakout bias and decoupling, one motor per channel, per-motor stall current and thermal budget. |
| UMLIFE 120 × 120 × 25 mm nominal 5 V brushless fan | 1 | Confirm lead functions, supply voltage, current at startup and in operation, and airflow direction. |
| IRLZ44N N-channel MOSFET, user confirmed | 1 | Verify actual package pinout, gate drive compatibility, fan startup current and dissipation. Gate threshold does not establish full turn-on at 3.3V. |
| Mini560 or identified 5V buck, nominal 5A in supplied notes | 1 | Verify exact module, input range, output setting, real continuous current, cooling and transient regulation; a label alone does not establish capacity. |
| ALLWIN five-port lever connectors | As needed | Use separate blocks for raw battery positive, regulated 5 V positive, and ground. Confirm connector and wire ratings. |
| 7.4V nominal 2S LiPo battery from revised diagram | 1 pack | Confirm chemistry, discharge rating, protection, connector and compatible 2S balance charger. |
| MQ-2 analog module and DS18B20 probe | 1 each | Confirm module/probe labels and lead order. MQ-2 uses verified 5V heater supply and protected AO input; DS18B20 uses 3.3V VDD and DQ pull-up. |
| Course ultrasonic sensor, IMU, and INA219 | 1 each if available | Verify ultrasonic model and echo level. Confirm IMU and INA219 availability, I²C addresses, voltage, and ratings. |
| Fuse, master switch, insulated harness, and strain relief | As needed | Rate for the expected steady and transient loads and the harness. Keep the physical power cutoff accessible. |

Mount the Feathers on insulated standoffs. Position the ultrasonic module at the front, clear of the chassis. Mount the IMU rigidly and match its reported axes to the chassis, with +Z up when level. Keep the gas and temperature sensors away from motor heat and direct fan exhaust. Secure the battery and route harnesses clear of the steering and wheels.

## Battery and load power

```text
2S battery + -> fuse near pack -> master switch -> RAW + distribution
   RAW + -> verified 5V regulator input
   regulated motor supply within actual TT rating -> TB6612 VM
              (5V rail only if its current/transient capacity is established)
   5V + -> servo, fan +, MQ-2 VCC, isolated Feather USB/VBUS power paths
   Motion Feather 3V -> TB6612 VCC (logic, not VM)
   Hazard Feather 3V -> DS18B20 VDD and DQ pull-up

2S battery - -> common GND distribution
   GND -> all regulators, driver, both Feathers, servo, MOSFET source and sensors
```

Do not connect raw 2S directly to the diagram's 3–6V TT motors. A 75% PWM cap does not limit pulse voltage or establish motor safety; full pack voltage can reach 8.4V. The firmware keeps conservative duty limits, but voltage regulation is a hardware requirement.

Use different labeled ALLWIN connector blocks for the three buses. A multiport lever block joins its ports. If a bus needs more ports, link two blocks **on that same bus** with a jumper rated for the aggregate downstream current. Keep raw positive and 5 V positive physically separate. Use wire, connectors, switches, and terminations rated for the load and route actuator returns to the power distribution ground so the Feather signal ground carries little load current. Size the fuse for normal inrush and the lowest relevant wiring or hardware current rating. Secure the harness and use the local decoupling called for by the driver and regulator documentation. Verify both rail voltages during fan starts and representative motor and steering loads. If the shared supply browns out, test a separate logic regulator and actuator regulator with a common signal ground. Do not parallel their outputs.

Verify the battery label and actual fully charged voltage. Use pack protection and a charger appropriate to its chemistry and series count. The firmware voltage cutoff does not replace cell protection. Confirm the buck's input range covers the loaded pack range and verify regulation before connecting loads. Never treat the previous ZTW UBEC inventory as confirmation of the new module.
- **Keep raw 2S voltage off the Feather BAT pin and single-cell JST.** Both variants use a single-cell charging circuit.
- **Keep external 5 V away from the Feather's 3V pin and GPIOs.** Never power motors, the fan, or the servo from a GPIO or a Feather regulator.
- **Prevent USB backfeed.** For early logic tests, use computer USB with the regulator 5 V feed physically disconnected from that Feather. For rover power, feed regulated 5 V through the board’s USB power path, using either a dedicated 5 V USB power lead or the verified USB/VBUS header with no host cable attached. Disconnect the external 5 V feed before plugging in host USB unless the USB setup has verified VBUS isolation. Adafruit calls out the backfeed risk on both USB header designs. [Regular power guide](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/power-management), [Reverse power guide](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/power-management)
- **Keep actuator power off breadboard rails.** Use a current-limited bench supply for initial actuation, with wheels lifted, the servo linkage disconnected, and the master cutoff within reach.

## Identify each Feather

Use the profile matching each board, even if they differ. The regular board is `adafruit_feather_esp32s3_tft`. The Reverse board is `adafruit_feather_esp32s3_reverse_tft` and has three user buttons on the display side. The regular product has LC709203F or MAX17048 fuel-gauge revisions. Adafruit prints the gauge name on the board. The two Reverse product variants share a schematic. The published maps agree on the external pads listed below for their respective boards. [Regular pinouts](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/pinouts), [Reverse pinouts](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/pinouts), [Reverse schematic and fabrication variants](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/downloads)

### Motion Feather signal worksheet

Each row names the Feather silkscreen pad, MCU GPIO, config key, and wire destination. Connect one UART wire from Motion TX to Hazard RX and the other from Hazard TX to Motion RX. Use the appropriate profile on each end. Both variants fit the 14 motion signals including standby without an expander. A3/GPIO15 and A5/GPIO8 remain available; A4/GPIO14 now controls standby.

| Config key | Regular pad / GPIO | Reverse pad / GPIO | Destination |
| --- | --- | --- | --- |
| `uart_tx` | TX / 1 | TX / 39 | Hazard RX |
| `uart_rx` | RX / 2 | RX / 38 | Hazard TX |
| `sda` | SDA / 42 | SDA / 3 | IMU SDA and INA219 SDA |
| `scl` | SCL / 41 | SCL / 4 | IMU SCL and INA219 SCL |
| `motor_left_pwm` | D5 / 5 | D5 / 5 | TB6612 PWMA |
| `motor_left_a` | D9 / 9 | D9 / 9 | TB6612 AIN1 |
| `motor_left_b` | D10 / 10 | D10 / 10 | TB6612 AIN2 |
| `motor_right_pwm` | D6 / 6 | D6 / 6 | TB6612 PWMB |
| `motor_right_a` | D11 / 11 | D11 / 11 | TB6612 BIN1 |
| `motor_right_b` | D12 / 12 | D12 / 12 | TB6612 BIN2 |
| `motor_standby` | A4 / 14 | A4 / 14 | TB6612 STBY, 10k pull-down to GND; remove hard 3.3V tie |
| `servo` | A0 / 18 | A0 / 18 | MG90S PWM signal |
| `trig` | A1 / 17 | A1 / 17 | Ultrasonic TRIG, check accepted logic level |
| `echo` | A2 / 16 | A2 / 16 | Ultrasonic ECHO, level-shift if above the Feather’s limit |
| `i2c_power` | Internal / 21 | Internal / 7 | Onboard TFT and STEMMA QT regulator enable, no external wire |
| Common ground | GND | GND | Hazard GND and common signal reference |
| Driver motor output | TB6612 AO1 / AO2 | TB6612 AO1 / AO2 | Left TT motor’s two leads |
| Driver motor output | TB6612 BO1 / BO2 | TB6612 BO1 / BO2 | Right TT motor’s two leads |

I²C uses 3.3 V pull-ups. Verify any pull-ups fitted on the sensor modules before connecting them. Enable `TFT_I2C_POWER` in firmware for the STEMMA QT rail. Connect the IMU and INA219 logic VCC to 3.3 V if their breakouts support it, and both grounds to the common reference. For a STEMMA QT connection, the cable also provides the switched 3.3 V and ground. Connect ultrasonic VCC to the verified supply for its module and GND to the common reference.

The INA219 current path is separate from its I²C and logic supply. If the breakout and shunt can carry the required load, run the monitored positive path from the source through VIN+, the shunt, and VIN− to the load. Use the measured shunt resistance, document which loads it monitors, and check the reading against a meter. To enforce the battery cutoff, the measured bus must represent battery voltage. A breakout that cannot carry the total expected current needs a suitable monitor or revised measurement path. [TI INA219 datasheet](https://www.ti.com/lit/ds/symlink/ina219.pdf), [ST LSM6DSOX datasheet](https://www.st.com/resource/en/datasheet/lsm6dsox.pdf)

### Hazard Feather signal worksheet

| Config key | Regular pad / GPIO | Reverse pad / GPIO | Destination |
| --- | --- | --- | --- |
| `uart_tx` | TX / 1 | TX / 39 | Motion RX |
| `uart_rx` | RX / 2 | RX / 38 | Motion TX |
| `gas_adc` | D5 / 5, ADC1 | D5 / 5, ADC1 | MQ-2 AO through corrected divider (see below) |
| `temp_onewire` | D6 / 6 | D6 / 6 | DS18B20 DQ, 4.7k pull-up to 3.3V |
| `fan` | D9 / 9 | D9 / 9 | IRLZ44N gate through 220 ohm (gate drive verification required) |
| Common ground | GND | GND | Motion GND and trigger/sensor reference |

Use ADC1 GPIO5 for MQ-2 while Wi-Fi is active. Connect MQ-2 VCC to verified 5V, GND to common ground and leave DOUT disconnected. Correct the divider to **AO -> 20kΩ -> GPIO5 junction -> 10kΩ -> GND**. Its ideal ADC voltage is AO/3 (5V becomes about 1.67V); verify resistor values/tolerance, maximum AO and actual ADC voltage before hookup. The drawing's 10k/20k divider produces 3.33V at 5V AO and leaves inadequate margin. `gas_adc_scale` is the measured inverse ratio, nominally 3 for the corrected divider; it documents the circuit, not ppm conversion. Raw warning/danger thresholds must be established for this divider; the old demonstration thresholds are not calibration.

Winsen specifies at least 48 hours of preheat under its standard test conditions. Do not substitute the diagram's 30–60 seconds for initial conditioning. After proper conditioning, establish a repeatable startup stabilization time and baseline for this module and enter that measured runtime warmup. `gas_warmup_ms`, `gas_adc_scale` and both raw thresholds remain null until verified. [Winsen MQ-2 specifications](https://www.winsen-sensor.com/product/mq-2.html), [Espressif ADC limitations](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/adc/adc_oneshot.html)

Connect DS18B20 VDD to 3.3V, GND to common ground, and DQ to GPIO6 with 4.7kΩ from DQ to **3.3V**, never 5V. Verify probe lead order rather than trusting colors. This is an externally powered 1-Wire sensor, not I²C or analog. Only one DS18B20 is supported on this bus. Temperature conversion runs asynchronously with a 750ms wait; startup/stale readings are null, and errors inhibit motion and request fan on. A power-up-style 85°C reading is conservatively faulted, including a real temperature of exactly 85°C. The device must include MicroPython `onewire` and `ds18x20`; run `import onewire, ds18x20` in Thonny with actuator power isolated. Legacy explicitly selected TMP36 configs remain supported but do not match this probe. [DS18B20 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/ds18b20.pdf), [MicroPython 1-Wire example](https://docs.micropython.org/en/v1.28.0/esp32/quickref.html#onewire-driver)

### Pins reserved for the board

| Board function | Regular GPIO | Reverse GPIO |
| --- | --- | --- |
| TFT SCK / MOSI, shared with SPI header | 36 / 35 | 36 / 35 |
| SPI header MISO, reserve with the display bus | 37 | 37 |
| TFT CS / DC / RESET / BACKLIGHT | 7 / 39 / 40 / 45 | 42 / 40 / 41 / 45 |
| TFT and STEMMA QT rail enable, active high | 21 | 7 |
| Red status LED, NeoPixel data, NeoPixel power | 13 / 33 / 34 | 13 / 33 / 21 |
| BOOT, user buttons | 0 | 0 / 1 / 2 |
| Native USB D− / D+, hardware debug TX | 19 / 20 / 43 | 19 / 20 / 43 |
| Flash/PSRAM range reserved by the profiles | 26–32 | 26–32 |

Keep the TFT pins reserved even when software display output is disabled. The Reverse SDA GPIO3 is a chip strapping pin wired by Adafruit for I²C. Preserve the intended pull-up behavior and avoid any external circuit that drives the line during reset. `RST` resets the Feather and header `EN` controls the main 3.3 V regulator. Neither is an application GPIO. [Regular CircuitPython pins](https://github.com/adafruit/circuitpython/blob/main/ports/espressif/boards/adafruit_feather_esp32s3_tft/pins.c), [Reverse CircuitPython pins](https://github.com/adafruit/circuitpython/blob/main/ports/espressif/boards/adafruit_feather_esp32s3_reverse_tft/pins.c), [Reverse button mapping, merged as a487b8dafe2962ab5826f9626839a0aebf336c85](https://github.com/adafruit/circuitpython/pull/7526), [Espressif GPIO and memory reservations](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/peripherals/gpio.html)

For physical layout and power-net verification, use Adafruit’s [regular Eagle schematic](https://github.com/adafruit/Adafruit-ESP32-S3-TFT-Feather-PCB/blob/main/Adafruit%20ESP32-S3%20TFT%20Feather.sch) or [Reverse Eagle schematic](https://github.com/adafruit/Adafruit-ESP32-S3-Reverse-TFT-Feather-PCB/blob/main/Adafruit%20ESP32-S3%20Reverse%20TFT%20Feather.sch). Espressif’s Arduino variants independently confirm the [regular electrical mapping](https://github.com/espressif/arduino-esp32/blob/master/variants/adafruit_feather_esp32s3_tft/pins_arduino.h) and [Reverse electrical mapping](https://github.com/espressif/arduino-esp32/blob/master/variants/adafruit_feather_esp32s3_reversetft/pins_arduino.h).

## Actuator wiring and calibration

**TB6612FNG.** Use `motor_driver: "TB6612FNG"`. Connect one rear motor to AO1/AO2 and the other to BO1/BO2, not both in parallel on A. Connect VCC to Motion 3.3V and VM to a regulated motor rail within the motor rating; common ground is required. Remove any STBY-to-3.3V jumper/tie before attaching GPIO14. Fit 10kΩ from STBY to GND and verify low at startup, reset and with the Feather disconnected. Firmware asserts standby only for an active drive command and drops it on stop/fault; PWM is 1kHz and reversal has a 100ms minimum off time by default. Low standby disables outputs and permits coasting. Verify output orientation with lifted wheels and one bounded motor pulse at a time. Check each motor's stall demand against continuous, pulse and thermal limits of the actual breakout: the IC's 3.2A short pulse figure is not a continuous rating. The datasheet operating table gives 1A at VM ≥4.5V; thermal conditions can limit both channels further. Add the local ceramic/bulk decoupling specified by the breakout and IC documentation. [Toshiba TB6612FNG datasheet](https://toshiba.semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG)

**Legacy L298N.** Existing explicitly selected L298N configurations retain six-pin operation without STBY (omitted `motor_driver` defaults to L298N for compatibility). They are not the new build's wiring. Their enable shunts, regulator and external enable pull-downs require their own validation.
**MG90S.** Feed its supply from the verified 5 V rail and connect its ground to the common reference. Establish electrical center at 1500 µs and 50 Hz with the linkage detached. Attach the horn at mechanical center, then check the linkage in small steps. Start from 1400–1600 µs and keep asymmetric endpoints if required by the mechanism. Stop at the first sign of binding and leave clearance at both extremes. Commands from −1 to +1 stay within the saved minimum and maximum.

**IRLZ44N fan switch.** Verify package pinout against the actual manufacturer's datasheet. Source goes to GND, drain to fan negative, fan positive to verified 5V. GPIO9 drives gate through 220Ω; fit 10kΩ from the **gate side** of that resistor to source/GND. Fit the protection diode across the fan only after confirming suitability for its current and electronics: band/cathode to +5V, anode to drain/fan negative. Verify diode current/surge rating rather than assuming every fan suits 1N4007.

The intended bare N-MOSFET switch is active high. Leave `fan_active_high: null` until bench verification, then set true for the verified circuit. Infineon specifies on-resistance at gate voltages above 3.3V; the gate threshold is not a full-on rating. Use a suitable 3.3V-input gate driver or a MOSFET specified for the available gate drive unless measured startup, voltage drop and temperature establish the circuit's suitability for this load. Never apply a higher gate-driver voltage back to the ESP32. [Infineon IRLZ44N data](https://www.infineon.com/part/IRLZ44N)

Firmware switches on/off without fan speed PWM. It requests off in normal operation and on in warning, danger, warmup or sensor fault. The pull-down makes the fan off with an unpowered/reset controller; software cannot guarantee ventilation through power loss. Verify airflow, startup current, rail sag and transistor heating with the actual fan.
## Initial settings to record

| Local settings | Initial values |
| --- | --- |
| `motor_left_inverted`, `motor_right_inverted` | `false`, `false`. Change each after checking physical forward direction. |
| `motor_left_pwm_limit`, `motor_right_pwm_limit`, `motor_reversal_dead_ms` | 0.5, 0.5, 100 ms. Manual throttle remains limited to ±0.5 and autonomous throttle starts at 0.2. |
| `servo_min_us`, `servo_center_us`, `servo_max_us`, `servo_inverted` | 1400, 1500, 1600 µs, `false`. Record the measured clearance and direction. |
| `fan_active_high` | `null`. Set `true` or `false` only after testing. |
| `safety.min_voltage`, `safety.max_current_a`, `safety.obstacle_cm`, `safety.max_tilt_deg` | 6.4 V, 3 A, 25 cm, 30°. Verify against actual hardware. |
| `gas_warning_raw`, `gas_danger_raw` | `null` in revised physical templates. Enter measured ordered raw thresholds after conditioning and divider calibration; legacy simulation values are not suitable evidence. |
| `gas_warmup_ms`, `gas_adc_scale` | `null` in physical Hazard templates until the actual sensor, heater requirements and input circuit are identified. Production requires explicit values. |

Use the [standalone bring-up guide](bringup.md) to package and load each test. Keep local credentials and settings out of Git. Follow the [bench sequence](bench-test.md) before enabling production motion or setting `hardware_confirmed`.

## Unresolved physical specifications

Identify each regular/reverse PCB revision, actual MQ-2 module/probe lead order,
ultrasonic model, IMU/INA219 availability, actual motor voltage/current ratings,
cell chemistry/discharge and protection, connector/wire/fuse ratings, MOSFET 3.3V
trigger polarity and 5V load compatibility, buck input range and measured output
regulation, USB power isolation, sensor output voltage/protection, mechanical
servo endpoints and fan inrush. None is established by a software test.

Production still requires the ultrasonic, IMU, INA219 and hazard measurements.
If a required part is unavailable, use the independent bench tests while it is
obtained or a separately reviewed replacement is designed; missing sensors do
not become healthy and no production interlock is disabled.
