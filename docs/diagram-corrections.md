# Firmware matched to the supplied diagram

The user confirmed that **only the diagram's components are available**. The current templates now select both rear motors in parallel on TB6612 channel A and STBY hardwired to3.3V. The earlier two-channel/GPIO14 recommendation is superseded for this build. Firmware uses an explicit sensorless `timed_demo`; no ultrasonic, IMU or INA219 is required or reported as healthy.

## Wires and saved GPIOs

| Board | Firmware key | GPIO | Terminal |
| --- | --- | ---: | --- |
| Motion | `motor_pwm` | 5 | PWMA |
| Motion | `motor_a` | 9 | AIN1 |
| Motion | `motor_b` | 10 | AIN2 |
| Motion | `servo` | 18 | Servo signal |
| Motion | No GPIO | — | STBY tied to VCC=3.3V; do not attach GPIO14 |
| Motion | Driver outputs | — | Both motors in parallel on AO1/AO2 |
| Hazard | `gas_adc` | 5 | MQ-2 AO through verified divider |
| Hazard | `temp_onewire` | 6 | DS18B20 DQ,4.7kΩ pull-up to3.3V |
| Hazard | `fan` | 9 | IRLZ44N gate through220Ω |

The diagram's GPIO25/26/27,19,4,34 cannot be copied as the complete shared map onto these Feather S3 variants. The table is the valid remapping. UART additionally needs crossed TX/RX and GND: regular TX1/RX2, Reverse TX39/RX38. Identify each board's actual variant. [Regular pinouts](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/pinouts), [Reverse pinouts](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/pinouts)

Hold unused channel B inputs low and leave its outputs disconnected. One shared motor inversion applies; software cannot reverse just one parallel motor. Verify physical lead polarity produces the same vehicle direction. STBY remains high during stop; firmware stops using PWM/direction, so verify actual braking/reset behavior and retain the physical cutoff.

## Parts unchanged and checks retained

DS18B20 VDD/pull-up remain3.3V; MQ-2 heater and fan remain5V. IRLZ44N is confirmed; source=GND, drain=fan negative, gate via220Ω with10kΩ gate-to-source. Diode cathode/band=+5V. The bare low-side switch is active high, now saved as `fan_active_high: true`, but3.3V gate-drive performance still needs verification.

The original gas divider is10kΩ top/20kΩ bottom, inverse ratio1.5;5V AO gives about3.33V. Verify ADC range/protection before hookup. If changed to20kΩ top/10kΩ bottom, inverse ratio becomes3. Record and calibrate the circuit actually built; firmware leaves the scale and raw thresholds unset. No software setting can correct an over-voltage or clipped ADC input.

The pasted assessment's five checks are retained: **combined motor voltage/stall current; loaded5V stability; correct GPIOs; MOSFET switching; battery/fuse/wire ratings**. The original raw2S motor feed and75% PWM note are not established as safe for the labeled3–6V motors. See [the full hardware worksheet](hardware.md) for the unresolved electrical checks and primary sources. No physical validation has been performed.

## Files to save and upload

Create fresh packages, then generate **config.local.json** for each board using its actual profile. For regular boards:

```sh
python3 tools/package_firmware.py motion /tmp/hazmat-diagram-motion
python3 tools/package_firmware.py hazard /tmp/hazmat-diagram-hazard
python3 tools/configure_board.py motion adafruit_feather_esp32s3_tft /tmp/hazmat-diagram-motion/config.local.json
python3 tools/configure_board.py hazard adafruit_feather_esp32s3_tft /tmp/hazmat-diagram-hazard/config.local.json
```

For Reverse boards substitute `adafruit_feather_esp32s3_reverse_tft` in that board's configure command. Open the resulting local JSON in Thonny, verify `pins` and save. Do not use old packages/private configs. The generator refuses overwrites and creates unique Hazard credentials. Keep all local credentials outside Git.

Keep `bench_confirmed`, `hardware_confirmed`, and Motion `timed_demo_confirmed` false until the corresponding physical checks pass. Hazard still needs measured gas warmup, scale and both raw thresholds. Use [standalone bringup](bringup.md) first; package contents and config go at board root, `main.py` last. Nothing in this update uploads or energizes hardware.

## Simple soldering preparation

Disconnect battery, USB and all supplies. Label wires, slide heat-shrink on before soldering, insulate joints and provide strain relief. Use rated power connectors instead of breadboard rails for motor, servo, fan and heater current. Verify clamp strip length; do not tin lever-clamp wire ends unless the connector permits it. Keep raw positive,5V and GND separate. Check capacitor polarity/rating, gate pull-down and diode orientation; check for unintended shorts with all power removed. Disconnect external Feather5V before attaching computer USB. Follow the [bench sequence](bench-test.md), with wheels raised and servo linkage detached for initial motion.
