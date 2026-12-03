# Hardware and wiring

Use this worksheet for assembly. The pin assignments match the published Feather designs. The actual board revisions, component labels, wiring, and electrical measurements still need bench confirmation. Keep `hardware_confirmed: false` in the examples and in each local configuration until its physical checks pass.

## Selected components

| Part | Quantity | What to verify on the bench |
| --- | ---: | --- |
| Adafruit ESP32-S3 TFT Feather | 2 | Identify regular TFT product 5483 or Reverse TFT product 5691/6303 on each board. Record the PCB markings and firmware version. |
| Cokoino CKK0020 RC chassis | 1 | Check steering clearance, rear motor orientation, and secure mounts. |
| TT brushed DC gear motor, 1:48 | 2 | Record the exact motor variant, voltage range, no-load current, stall rating, and polarity. The gear ratio does not identify the motor winding. |
| MG90S 180° steering servo | 1 | Verify supply range, current, connector order, 3.3 V signal compatibility, and safe linkage travel. |
| WWZMDiB L298N dual H-bridge module | 1 | Identify ENA/ENB shunts, regulator-enable jumper, logic supply terminal function, clamp protection, and module current and thermal limits. |
| UMLIFE 120 × 120 × 25 mm nominal 5 V brushless fan | 1 | Confirm lead functions, supply voltage, current at startup and in operation, and airflow direction. |
| Dual MOSFET trigger switch module, ASIN B0DZP1NCVW | 1 | Identify trigger and load terminals, polarity, idle bias, 3.3 V trigger and 5 V load compatibility, and current ratings. |
| ZTW selectable 6 A continuous / 10 A peak UBEC | 1 | Match the label and variant to its datasheet. Verify the input range and measure the output after selecting 5 V, first unloaded and then under load. |
| ALLWIN five-port lever connectors | As needed | Use separate blocks for raw battery positive, regulated 5 V positive, and ground. Confirm connector and wire ratings. |
| Two nominal 3.7 V 18650 cells and holder | 1 pack | Confirm cell chemistry, series wiring, discharge capability, holder rating, pack protection, and charger. |
| Existing gas sensor and course temperature sensor | 1 each | Identify parts and supply/output limits. Verify gas heater current, maximum analog voltage, warmup and calibration. Confirm the temperature driver matches the identified part. |
| Course ultrasonic sensor, IMU, and INA219 | 1 each if available | Verify ultrasonic model and echo level. Confirm IMU and INA219 availability, I²C addresses, voltage, and ratings. |
| Fuse, master switch, insulated harness, and strain relief | As needed | Rate for the expected steady and transient loads and the harness. Keep the physical power cutoff accessible. |

Mount the Feathers on insulated standoffs. Position the ultrasonic module at the front, clear of the chassis. Mount the IMU rigidly and match its reported axes to the chassis, with +Z up when level. Keep the gas and temperature sensors away from motor heat and direct fan exhaust. Secure the battery and route harnesses clear of the steering and wheels.

## Battery and load power

```text
2S battery + -> fuse near pack -> master switch -> RAW + lever block
   RAW + -> L298N motor supply (VS/VM) when compatible with the TT motors
   RAW + -> ZTW UBEC input +
              ZTW UBEC 5 V output + -> 5 V + lever block
                5 V + -> MG90S supply +
                5 V + -> fan circuit through the confirmed MOSFET load wiring
                5 V + -> each Feather's permitted 5 V input, with USB VBUS isolated
                5 V + -> gas sensor supply only if its model calls for 5 V
                5 V + -> confirmed L298N external logic input, regulator disabled

2S battery - -> GND lever blocks
   GND -> driver, UBEC input/output grounds per its wiring, both Feathers,
          servo, fan switch/load return per its wiring, and all sensor grounds
```

Use different labeled ALLWIN connector blocks for the three buses. A multiport lever block joins its ports. If a bus needs more ports, link two blocks **on that same bus** with a jumper rated for the aggregate downstream current. Keep raw positive and 5 V positive physically separate. Use wire, connectors, switches, and terminations rated for the load and route actuator returns to the power distribution ground so the Feather signal ground carries little load current. Size the fuse for normal inrush and the lowest relevant wiring or hardware current rating. Secure the harness and use the local decoupling called for by the driver and regulator documentation. Verify both rail voltages during fan starts and representative motor and steering loads. If the shared supply browns out, test a separate logic regulator and actuator regulator with a common signal ground. Do not parallel their outputs.

Verify the holder really produces a series pack and record each cell’s rating. For conventional cells rated 3.7 V nominal and 4.2 V fully charged, that pack is 7.4 V nominal and 8.4 V full. Use suitable 2S protection and a charger matched to the cells and pack. The firmware voltage cutoff does not replace cell protection. Confirm the UBEC label and jumper against its own documentation and verify that its input range covers the measured loaded battery range. ZTW publishes 6–25 V input for its listed 6 A model, but the physical variant and regulation need confirmation before connection. [ZTW 6 A UBEC data](https://www.ztwshop.com/product/accessory/2017/0814/ZTW-6A-UBEC.html)

- **Keep raw 2S voltage off the Feather BAT pin and single-cell JST.** Both variants use a single-cell charging circuit.
- **Keep external 5 V away from the Feather's 3V pin and GPIOs.** Never power motors, the fan, or the servo from a GPIO or a Feather regulator.
- **Prevent USB backfeed.** For early logic tests, use computer USB with the UBEC 5 V feed physically disconnected from that Feather. For rover power, feed regulated 5 V through the board’s USB power path, using either a dedicated 5 V USB power lead or the verified USB/VBUS header with no host cable attached. Disconnect the external 5 V feed before plugging in host USB unless the USB setup has verified VBUS isolation. Adafruit calls out the backfeed risk on both USB header designs. [Regular power guide](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/power-management), [Reverse power guide](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/power-management)
- **Keep actuator power off breadboard rails.** Use a current-limited bench supply for initial actuation, with wheels lifted, the servo linkage disconnected, and the master cutoff within reach.

## Identify each Feather

Use the profile matching each board, even if they differ. The regular board is `adafruit_feather_esp32s3_tft`. The Reverse board is `adafruit_feather_esp32s3_reverse_tft` and has three user buttons on the display side. The regular product has LC709203F or MAX17048 fuel-gauge revisions. Adafruit prints the gauge name on the board. The two Reverse product variants share a schematic. The published maps agree on the external pads listed below for their respective boards. [Regular pinouts](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/pinouts), [Reverse pinouts](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/pinouts), [Reverse schematic and fabrication variants](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/downloads)

### Motion Feather signal worksheet

Each row names the Feather silkscreen pad, MCU GPIO, config key, and wire destination. Connect one UART wire from Motion TX to Hazard RX and the other from Hazard TX to Motion RX. Use the appropriate profile on each end. Both variants fit all 13 motion signals on dedicated GPIOs without an expander. A3, A4 and A5 remain available.

| Config key | Regular pad / GPIO | Reverse pad / GPIO | Destination |
| --- | --- | --- | --- |
| `uart_tx` | TX / 1 | TX / 39 | Hazard RX |
| `uart_rx` | RX / 2 | RX / 38 | Hazard TX |
| `sda` | SDA / 42 | SDA / 3 | IMU SDA and INA219 SDA |
| `scl` | SCL / 41 | SCL / 4 | IMU SCL and INA219 SCL |
| `motor_left_pwm` | D5 / 5 | D5 / 5 | L298N ENA |
| `motor_left_a` | D9 / 9 | D9 / 9 | L298N IN1 |
| `motor_left_b` | D10 / 10 | D10 / 10 | L298N IN2 |
| `motor_right_pwm` | D6 / 6 | D6 / 6 | L298N ENB |
| `motor_right_a` | D11 / 11 | D11 / 11 | L298N IN3 |
| `motor_right_b` | D12 / 12 | D12 / 12 | L298N IN4 |
| `servo` | A0 / 18 | A0 / 18 | MG90S PWM signal |
| `trig` | A1 / 17 | A1 / 17 | Ultrasonic TRIG, check accepted logic level |
| `echo` | A2 / 16 | A2 / 16 | Ultrasonic ECHO, level-shift if above the Feather’s limit |
| `i2c_power` | Internal / 21 | Internal / 7 | Onboard TFT and STEMMA QT regulator enable, no external wire |
| Common ground | GND | GND | Hazard GND and common signal reference |
| Driver motor output | L298N OUT1 / OUT2 | L298N OUT1 / OUT2 | Left TT motor’s two leads |
| Driver motor output | L298N OUT3 / OUT4 | L298N OUT3 / OUT4 | Right TT motor’s two leads |

I²C uses 3.3 V pull-ups. Verify any pull-ups fitted on the sensor modules before connecting them. Enable `TFT_I2C_POWER` in firmware for the STEMMA QT rail. Connect the IMU and INA219 logic VCC to 3.3 V if their breakouts support it, and both grounds to the common reference. For a STEMMA QT connection, the cable also provides the switched 3.3 V and ground. Connect ultrasonic VCC to the verified supply for its module and GND to the common reference.

The INA219 current path is separate from its I²C and logic supply. If the breakout and shunt can carry the required load, run the monitored positive path from the source through VIN+, the shunt, and VIN− to the load. Use the measured shunt resistance, document which loads it monitors, and check the reading against a meter. To enforce the battery cutoff, the measured bus must represent battery voltage. A breakout that cannot carry the total expected current needs a suitable monitor or revised measurement path. [TI INA219 datasheet](https://www.ti.com/lit/ds/symlink/ina219.pdf), [ST LSM6DSOX datasheet](https://www.st.com/resource/en/datasheet/lsm6dsox.pdf)

### Hazard Feather signal worksheet

| Config key | Regular pad / GPIO | Reverse pad / GPIO | Destination |
| --- | --- | --- | --- |
| `uart_tx` | TX / 1 | TX / 39 | Motion RX |
| `uart_rx` | RX / 2 | RX / 38 | Motion TX |
| `gas_adc` | D5 / 5, ADC1 | D5 / 5, ADC1 | Gas analog output through model-appropriate protection |
| `temp_adc` | D6 / 6, ADC1 | D6 / 6, ADC1 | Confirmed temperature sensor analog output |
| `fan` | D9 / 9 | D9 / 9 | One identified channel’s MOSFET trigger input |
| Common ground | GND | GND | Motion GND and trigger/sensor reference |

Use ADC1 for the two analog inputs while the Hazard AP is active because Wi-Fi shares ADC2. Both variants expose D5, D6, A5, D9 and D10 as ADC1 pads apart from the designated UART and I²C nets. Confirm each sensor’s voltage at its actual supply and temperature range before connecting it. If necessary, choose a divider or protection circuit that keeps the worst-case voltage within the ADC input and measurement range even at startup or on cable disconnection. Connect each sensor VCC to its verified supply and its GND to the common reference. The firmware’s analog temperature conversion expects TMP36. Keep an unidentified or different temperature sensor unresolved until its conversion is supported. Establish the actual gas warmup, baseline and thresholds for the installed sensor and divider. Preserve raw ADC counts. Use ppm only with a defensible sensor-specific calibration. [Espressif ADC one-shot limitations](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/adc/adc_oneshot.html), [Analog Devices TMP36 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/tmp35_36_37.pdf)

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

**L298N.** Remove both ENA and ENB shunts before connecting Feather PWM. Install an external pull-down at each enable input to keep it low when the Feather outputs are undriven, including during boot, reset, and cable removal. Verify the chosen resistors hold both channels disabled on the actual module. The driver uses 1 kHz PWM and disables drive before changing direction. EN low disables bridge drive and can leave the motor coasting. Verify the module’s logic supply direction and separate onboard-regulator jumper against its instructions and by measurement. For external 5 V logic, disable the onboard regulator first and connect only to the terminal verified as a logic input. Keep competing 5 V outputs disconnected. A low supply or hot driver can change its voltage drop. Before using the raw battery branch, verify that the TT motor’s rating covers the possible drive voltage over the full battery range. If it does not, use a motor supply appropriate to the actual rating and confirm that the L298N module operates on it. Duty limits and voltage drop alone cannot establish voltage safety. [ST L298 datasheet](https://www.st.com/resource/en/datasheet/l298.pdf)

**MG90S.** Feed its supply from the verified 5 V rail and connect its ground to the common reference. Establish electrical center at 1500 µs and 50 Hz with the linkage detached. Attach the horn at mechanical center, then check the linkage in small steps. Start from 1400–1600 µs and keep asymmetric endpoints if required by the mechanism. Stop at the first sign of binding and leave clearance at both extremes. Commands from −1 to +1 stay within the saved minimum and maximum.

**Fan.** Feed the fan from the verified 5 V rail through one load channel of the MOSFET board. Follow that board’s verified input and output terminal functions for power, fan leads, and return, including any protection the driver or fan requires. Keep the Hazard GPIO on the trigger input only. Check whether high or low triggers the switch at 3.3 V and whether the module applies any voltage to an undriven or unpowered Feather pin. Confirm a compatible bias for the desired reset state. Leave `fan_active_high` at `null` until the test identifies polarity. The firmware uses on/off switching, with no speed PWM. In production it commands off in normal operation and on in warning, danger, warmup, or sensor fault. The actual fan state during boot, reset, cable loss, or power loss depends on the measured hardware behavior and supply.

## Initial settings to record

| Local settings | Initial values |
| --- | --- |
| `motor_left_inverted`, `motor_right_inverted` | `false`, `false`. Change each after checking physical forward direction. |
| `motor_left_pwm_limit`, `motor_right_pwm_limit`, `motor_reversal_dead_ms` | 0.5, 0.5, 100 ms. Manual throttle remains limited to ±0.5 and autonomous throttle starts at 0.2. |
| `servo_min_us`, `servo_center_us`, `servo_max_us`, `servo_inverted` | 1400, 1500, 1600 µs, `false`. Record the measured clearance and direction. |
| `fan_active_high` | `null`. Set `true` or `false` only after testing. |
| `safety.min_voltage`, `safety.max_current_a`, `safety.obstacle_cm`, `safety.max_tilt_deg` | 6.4 V, 3 A, 25 cm, 30°. Verify against actual hardware. |
| `gas_warning_raw`, `gas_danger_raw` | 30000 and 45000 raw counts. These are demonstration thresholds until the sensor test establishes appropriate values. |
| `gas_warmup_ms`, `gas_adc_scale` | `null` in physical Hazard templates until the actual sensor, heater requirements and input circuit are identified. Production requires explicit values. |

Use the [standalone bring-up guide](bringup.md) to package and load each test. Keep local credentials and settings out of Git. Follow the [bench sequence](bench-test.md) before enabling production motion or setting `hardware_confirmed`.

## Unresolved physical specifications

Identify each regular/reverse PCB revision, gas and temperature part numbers,
ultrasonic model, IMU/INA219 availability, actual motor voltage/current ratings,
cell chemistry/discharge and protection, holder/wire/fuse ratings, MOSFET 3.3V
trigger polarity and 5V load compatibility, UBEC input range and measured output
regulation, USB power isolation, sensor output voltage/protection, mechanical
servo endpoints and fan inrush. None is established by a software test.

Production still requires the ultrasonic, IMU, INA219 and hazard measurements.
If a required part is unavailable, use the independent bench tests while it is
obtained or a separately reviewed replacement is designed; missing sensors do
not become healthy and no production interlock is disabled.
