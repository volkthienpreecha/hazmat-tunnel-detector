# Corrected diagram and soldering checklist

The revised drawing identifies TB6612FNG, DS18B20 and MQ-2. The user confirmed **IRLZ44N**, so the assembly notes' STP16NF06L reference is superseded. Use the complete [hardware worksheet](hardware.md) for connections and [bringup guide](bringup.md) for uploading and tests. The proposed pin map below supports both Feather ESP32-S3 TFT variants; confirm the exact variant on each PCB before selecting its file.

## GPIO connections to solder

These numbers are MCU GPIOs, not physical header positions. The same number on separate boards is independent.

| Motion board signal | GPIO | TB6612/servo terminal |
| --- | ---: | --- |
| Left PWM | 5 | PWMA |
| Left direction | 9, 10 | AIN1, AIN2 |
| Right PWM | 6 | PWMB |
| Right direction | 11, 12 | BIN1, BIN2 |
| Driver standby | 14 | STBY, with 10kΩ to GND; remove hard high tie |
| Steering | 18 | Servo signal |

Connect **one motor to AO1/AO2 and the other to BO1/BO2**. VCC is Motion 3.3V; VM is a regulated rail within the actual motor voltage rating. Do not wire both motors in parallel on A for this firmware configuration. Check each motor's stall current and driver thermal budget before energizing it. The diagram's 75% duty cap does not make raw 8.4V appropriate for 3–6V motors. [Toshiba driver datasheet](https://toshiba.semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG)

| Hazard board signal | GPIO | Connection |
| --- | ---: | --- |
| MQ-2 analog | 5 | AO -> **20kΩ** -> GPIO5 junction -> **10kΩ** -> GND |
| DS18B20 data | 6 | DQ, with 4.7kΩ from DQ to **3.3V** |
| Fan switch | 9 | 220Ω to IRLZ44N gate; 10kΩ gate-to-source pull-down |

DS18B20 VDD goes to 3.3V, GND to common ground. Confirm probe wire order. MQ-2 VCC goes to verified 5V, GND to common ground; leave DOUT unused. The corrected gas divider gives AO/3, about 1.67V for a 5V input, rather than the drawing's 3.33V. Measure before attaching the ADC and establish new raw thresholds for this circuit. Initial MQ-2 conditioning is much longer than 30–60 seconds; Winsen's specified preheat is at least 48 hours under its test conditions. Determine subsequent startup stabilization separately. [DS18B20 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/ds18b20.pdf), [Winsen MQ-2](https://www.winsen-sensor.com/product/mq-2.html)

IRLZ44N source goes to GND, drain to fan negative; fan positive goes to 5V. Put the pull-down on the gate side of the 220Ω resistor. Diode band/cathode goes to +5V, anode to fan negative/drain; verify diode current suitability. Direct 3.3V gate drive has no guaranteed on-resistance in the cited IRLZ44N specification. Confirm gate-drive suitability or use an appropriate driver/MOSFET before soldering that stage permanently. Intended polarity is active high; enter `fan_active_high: true` only after checking the actual circuit. [Infineon IRLZ44N](https://www.infineon.com/part/IRLZ44N)

The drawing's GPIO25/26/27, 19 and 34 are not the selected Feather signal pins: they conflict with missing pins, memory, USB or board functions. GPIO4 is not a shared available temperature pin across these variants. Use the maps above and the [official Feather pinouts](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/pinouts), [Reverse pinouts](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/pinouts).

## Connections missing from the drawing

Cross **Motion TX -> Hazard RX**, **Motion RX <- Hazard TX**, and join GND. Regular TFT uses TX=GPIO1/RX=GPIO2; Reverse TFT uses TX=GPIO39/RX=GPIO38. If boards differ, use each board's own row. UART is 3.3V, 115200 baud; there is no need to connect TX to TX.

Production still requires front ultrasonic TRIG=17/ECHO=16, the IMU and INA219 on the Motion I²C bus. Regular SDA/SCL=42/41; Reverse=3/4. Verify 3.3V bus levels and protect any 5V ultrasonic echo. INA219 must monitor the battery bus for the existing 6.4V cutoff, with a suitable current path/shunt. A 5V motor-rail measurement would trigger that battery cutoff. The omitted sensors are not bypassed; standalone tests work while the complete system is unfinished.

## Files to edit and save

Generate the appropriate local file rather than editing Python GPIO constants:

```sh
python3 tools/configure_board.py motion adafruit_feather_esp32s3_tft /tmp/hazmat-motion/config.local.json
python3 tools/configure_board.py hazard adafruit_feather_esp32s3_tft /tmp/hazmat-hazard/config.local.json
```

Create the directories/packages first using the [bringup guide](bringup.md); substitute `adafruit_feather_esp32s3_reverse_tft` for a Reverse board. The generator refuses to overwrite an existing file. Open each generated **config.local.json** in Thonny's **This computer** pane, verify its `pins`, save, then upload the matching board's package contents and local file. Do not reuse an old artifact package or overwrite a previously generated private config without comparing it. The templates in `firmware/configs/` already contain the corrected proposed pins and device selections.

Keep `hardware_confirmed` and `bench_confirmed` false until their checks pass. Hazard production additionally requires measured `gas_warmup_ms`, `gas_adc_scale`, `gas_warning_raw`, `gas_danger_raw`, and `fan_active_high`. Null means unfinished measurement; do not replace nulls just to make startup pass. Verify `import onewire, ds18x20` in Thonny for the installed MicroPython before DS18B20 testing. Exactly one externally powered DS18B20 is supported; parasite power is not supported.

## Before closing the solder joints

- Disconnect battery, USB and all supplies. Dry-fit the harness, label both ends, slide heat-shrink on first, and keep wiring clear of wheels and steering. Solder motor tabs with strain relief; keep insulation clear of hot joints.
- Use rated distribution connectors for motor, servo, fan and heater current. Keep those current paths off solderless breadboard rails. Do not tin wire ends for lever clamps unless their manufacturer permits it; use the specified stripping length and wire range.
- Keep raw battery positive, regulated 5V positive and GND on separate buses. Use a regulated motor rail and verify total buck capacity under startup loads. Choose fuse/wire/switch ratings together; the supplied arbitrary 10A fuse is not a verified selection.
- Check capacitor voltage ratings and polarity: 470µF across the intended raw rail and 1000µF across 5V do not replace local ceramic decoupling. Electrolytic stripe normally marks negative; verify the part. Fit standby and gate pull-downs near their device inputs.
- With all power disconnected, check for unintended low-resistance shorts between positive rails and GND, allowing capacitor charging effects; common GND continuity is expected. Measure regulator outputs before connecting electronics. Disconnect external Feather 5V before host USB. Then follow the staged bench tests with wheels raised and servo linkage detached.

Software checks do not establish actual motor voltage/current, fan switching temperature, gas calibration or solder quality. No firmware has been uploaded or actuator energized as part of this diagram update.
