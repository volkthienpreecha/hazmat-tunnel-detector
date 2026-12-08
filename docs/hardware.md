# Legacy UART hardware and wiring for the supplied diagram

**Current ESP-NOW build:** use [the combined rover wiring table](espnow-deployment.md).
This historical diagram splits motion and sensors across two onboard boards.
The new gateway has no GPIO loads; channel A uses rover GPIO16/17/18
and channel B uses GPIO8/14/15. STBY is hardwired to3.3V in the current build. Never connect GPIO14 to the old
hardwired 3.3V STBY net. The live rover also has RCWL-1601 on GPIO11/12.

This historical worksheet followed an earlier inventory with both motors in
parallel on channel A and no ultrasonic sensor. The current assembled rover has
one motor per TB6612 channel and an RCWL-1601, as documented above. The old pin
and wiring tables below are retained for the legacy UART applications only.

Use [the diagram matching guide](diagram-corrections.md) and [staged bench tests](bench-test.md). This worksheet describes the selected circuit, not evidence that the physical build has passed its checks.

## Select the actual Feather variant

Choose the matching file in `firmware/configs/` for each board; regular and Reverse boards may be mixed. The diagram uses classic ESP32 GPIO numbers that are incompatible with these ESP32-S3 Feather layouts. Firmware retains exposed, valid GPIOs instead of trying to drive USB, memory or unavailable pads. Confirm actual PCB markings before selecting a profile. [Regular pinouts](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/pinouts), [Reverse pinouts](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/pinouts)

## Motion board: shared rear drive and steering

| Config key / connection | Regular and Reverse GPIO | Destination |
| --- | ---: | --- |
| `motor_pwm` | 5 | TB6612 PWMA |
| `motor_a` | 9 | TB6612 AIN1 |
| `motor_b` | 10 | TB6612 AIN2 |
| `servo` | 18 (A0) | Steering servo signal, 50Hz |
| No GPIO | — | TB6612 STBY tied to VCC=3.3V, as drawn |
| Driver output AO1 / AO2 | — | Both rear motors in parallel, as drawn |
| Driver VCC / GND | — | Motion 3.3V / common GND |
| Driver channel B | — | Outputs unused; hold unused PWMB/BIN1/BIN2 low |

Settings: `motor_driver: "TB6612FNG"`, `motor_layout: "single_channel_parallel"`, `motor_standby_mode: "hardwired_high"`. Firmware never drives STBY in this profile; **do not attach GPIO14 to the hardwired 3.3V net**. The old six motor GPIOs and GPIO14 standby are not the current wiring.

A single shared inversion (`motor_inverted`) and duty limit (`motor_pwm_limit`) apply to the parallel group. The motors cannot be controlled or reversed independently. If mirrored motors turn the wheels in opposite vehicle directions, correct one motor's physical lead polarity before operating; software cannot invert only one parallel motor. PWM is 1kHz, with a 100ms reversal delay by default. Stop requests set PWMA and both directions low; there is no independent GPIO standby cutoff in this circuit. Do not assume that this is a high-impedance/coasting stop. Verify actual stopping, reset and power-loss behavior. [Toshiba TB6612FNG truth table and ratings](https://toshiba.semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG)

Center the servo at 1500µs with the linkage detached. Start with 1400–1600µs bounds and adjust in small steps with clearance at both ends. Supply servo power from the verified external rail, not the Feather regulator.

## Hazard board: gas, temperature and fan

| Config key | GPIO on either variant | Connection |
| --- | ---: | --- |
| `gas_adc` | 5, ADC1 | MQ-2 AO or DOUT through a protective divider, selected by `gas_output` |
| `temp_onewire` | 6 | DS18B20 DQ with 4.7kΩ to 3.3V |
| `fan` | 9 | IRLZ44N gate through 220Ω |

**MQ-2.** The supplied diagram has AO -> **10kΩ** -> ADC junction -> **20kΩ** -> GND. Its nominal inverse scale is 1.5; at 5V AO it produces about 3.33V, which can exceed the useful ADC measurement range and leaves little voltage margin. This circuit needs measurement/protection verification before connecting GPIO5. If changed to 20kΩ top and 10kΩ bottom, nominal scale becomes 3 and 5V becomes about 1.67V. Record the circuit actually built; do not mix the two ratios. Physical templates record the drawing's resistor values but leave `gas_adc_scale` and thresholds null pending measurements. VCC is verified 5V and GND is common. The original drawing used AO. The current rover has been rewired to DOUT through the same divider; the prepared digital mode uses a12,500-count active-low threshold from reported clear~20,000/triggered~5,000 readings. This is a threshold indication, not ppm calibration. ADC1 avoids the Wi-Fi/ADC2 conflict. [Espressif ADC guidance](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/adc/adc_oneshot.html)

Condition the sensor according to its actual manufacturer/module instructions. Winsen specifies at least48h preheat under standard test conditions; the drawing's30–60s note is not equivalent to initial conditioning. Establish subsequent startup stabilization and raw warning/danger thresholds for the installed circuit. `gas_raw` and ADC voltage are not calibrated ppm. [Winsen MQ-2 specifications](https://www.winsen-sensor.com/product/mq-2.html)

**DS18B20.** VDD and the DQ pull-up go to3.3V; GND common. Confirm lead order rather than trusting probe colors. Exactly one externally powered DS18B20 is supported, with ROM/scratchpad CRC checking and nonblocking750ms conversion. Startup/stale values are null; faults request fan on and inhibit motion. A reading of exactly85°C is conservatively rejected as a possible power-up value. Verify `import onewire, ds18x20` in the installed MicroPython. [DS18B20 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/ds18b20.pdf), [MicroPython example](https://docs.micropython.org/en/v1.28.0/esp32/quickref.html#onewire-driver)

**IRLZ44N fan stage.** Source to GND, drain to fan negative, fan positive to5V. GPIO9 reaches gate through220Ω; fit10kΩ gate-to-source on the gate side of that resistor. Verify package pinout. Diode band/cathode goes to+5V, anode to drain/fan negative; verify the diode's suitability for this fan. `fan_active_high: true` matches the drawn N-MOSFET circuit. This records logical polarity, not verified switching performance: IRLZ44N on-resistance is not guaranteed at3.3V gate drive in the cited specification. Measure startup/drop/heating or use a suitable gate driver/MOSFET. Never expose the ESP32 GPIO to a higher gate-driver voltage. [Infineon IRLZ44N](https://www.infineon.com/part/IRLZ44N)

Production requests fan off when normal and on for warming, warning, danger or sensor fault. The gate pull-down makes it off with an unpowered/reset controller; software cannot guarantee airflow through loss of power.

## Connect the two boards

The drawing omits the UART wires needed by the existing firmware. Connect Motion TX -> Hazard RX, Hazard TX -> Motion RX and common GND, at3.3V/115200baud.

| Board variant | TX GPIO | RX GPIO |
| --- | ---: | ---: |
| Regular TFT | 1 | 2 |
| Reverse TFT | 39 | 38 |

Use each board's own row if variants differ. No I²C, ultrasonic or additional motion sensor wiring is required in `timed_demo`. Internal TFT/SPI, USB, memory, buttons and rail-control pins stay reserved. TFT display is optional and disabled by default; selecting a board profile does not prove the physical revision.

## Five hardware checks from the supplied assessment

| Required check | Acceptance evidence still needed |
| --- | --- |
| TT voltage and stall current | Verify actual motor ratings and **combined** startup/stall demand through channel A. The IC's peak rating is not continuous current. The diagram's raw2S feed can reach8.4V; a75% duty cap does not make that safe for3–6V motors. Use an appropriate motor rail if ratings require it. |
| Stable5V under load | Verify exact buck, output setting, actual current/cooling capacity and transients with both Feathers, servo, fan and MQ heater. Use rated power distribution, not breadboard rails. |
| Correct GPIOs | Match the table, selected regular/Reverse profile and assembled wiring; never copy classic ESP32 GPIO25/26/27,19 or34 from the drawing onto these Feathers. |
| Fan switching at3.3V | Establish startup, voltage drop, temperature, off state and reset behavior of the IRLZ44N stage; add gate drive or select a compatible device if required. |
| Battery/fuse/wire ratings | Verify pack chemistry/protection/discharge, charger, switch, connectors, wiring and fuse against aggregate load/inrush. The drawing's5–10A fuse range is not a verified selection. |

Disconnect battery/USB before soldering. Keep raw positive,5V and GND separate. Check capacitor voltage rating/polarity and local decoupling. Keep load returns out of Feather signal wiring. Feed each Feather only through its verified5V USB/VBUS path; **never raw2S into BAT/JST**. Disconnect external5V before host USB unless power isolation is verified. [Regular power guide](https://learn.adafruit.com/adafruit-esp32-s3-tft-feather/power-management), [Reverse power guide](https://learn.adafruit.com/esp32-s3-reverse-tft-feather/power-management)

## Explicit timed demonstration

Public Motion profiles select `motion_mode: "timed_demo"` and `timed_demo_confirmed: false`. After checking the actual supervised setup, set the local confirmation plus `hardware_confirmed`; keep reverse opt-in. Entry is bounded to at most5s at20% throttle, then0.5s stopped, and optional reverse lasts the elapsed entry time. Hazards add the existing5s ventilation pause. Manual output is limited to±20%, expires after500ms without renewal, and peer hazard telemetry expires after1000ms. Emergency stop latches. Failures stop/disarm and do not resume automatically.

**There is no obstacle, tilt, battery-voltage or motor-current protection in this hardware mode.** These measurements appear as unavailable, never healthy synthetic values. Timed return does not measure position. Use a short, clear supervised mock tunnel and accessible physical cutoff. Legacy sensor-guarded mode still requires its real sensors; switching to it without installing them fails closed.

## Unresolved physical specifications

Exact PCB/module revisions, combined motor current and suitable motor rail, buck transients, gate drive, fan/diode ratings, battery/fuse/wires, gas input protection/conditioning/calibration, servo travel and stop/reset behavior require bench evidence. Current code and host tests do not establish any of these measurements.
