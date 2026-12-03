# Physical bench-test checklist

Record each board’s product and PCB markings, MicroPython version, configuration, measured values, test setup, and pass/fail result. The entries below are acceptance checks for the physical build. Keep the wheels raised and the hardware cutoff within reach until the floor test. Use the [hardware worksheet](hardware.md) and [bring-up packaging and upload guide](bringup.md).

Read [diagram corrections](diagram-corrections.md) first. The supplied drawing and assembly notes contain power, GPIO and motor-topology errors.

## 1. Power and wiring before actuation

- [ ] Disconnect pack and host USB while wiring. Identify each Feather, TB6612FNG, buck and IRLZ44N terminals and jumpers. Confirm the battery is an adequately rated protected 2S pack.
- [ ] Inspect polarity, fusing, switch, wire and connector ratings, strain relief and common ground. Confirm raw-positive, 5 V-positive and ground lever blocks are separate, and keep actuator current off breadboard rails.
- [ ] Use a current-limited supply to confirm the buck’s 5 V setting and regulation before connecting loads. Keep raw pack voltage off Feather BAT/JST and keep 5 V off GPIO. Disconnect external 5 V from each Feather before attaching host USB unless VBUS isolation is verified.
- [ ] With motors and servo disconnected, remove the hard STBY high tie, fit the GPIO14 STBY pull-down, and verify TB6612 VCC=3.3V and regulated VM within motor ratings. Wire one motor per A/B channel. Check with a meter or scope that STBY remains low at power-on, on hard and soft reset, and with the controlling Feather disconnected.
- [ ] Boot the Motion Feather over USB with its actuator power disconnected. Run `blink` to verify the board and REPL. Confirm that the uploaded `boot.py` leaves Wi-Fi idle.

## 2. Motion Feather alone

- [ ] Identify the TT motors’ rated voltage and confirm the driver supply, peak current and thermal envelope before energizing them. Begin with a current-limited motor supply. Connect the left motor to AO1/AO2 and the right to BO1/BO2.
- [ ] Run `motor_test` with wheels raised. Confirm boot and import produce zero motion. Command one motor at a time at low forward and reverse duty in short bursts, then stop both. Record the independent left and right inversion settings.
- [ ] Verify 1 kHz PWM on PWMA/PWMB, separate channel duty limits and the configured reversal dead time. Check that each PWM goes low before direction changes and remains low during the reversal delay, and STBY drops when both channels are stopped. Confirm expiry, stop, interrupt, and setup or command errors leave both PWM signals and STBY low.
- [ ] Run `servo_test` with the linkage disconnected and the servo on the verified 5 V rail. Center by explicit command at 1500 µs and verify 50 Hz. Attach the horn at mechanical center. Test the linkage in small steps within 1400–1600 µs initially, recording clear endpoints and steering orientation. Keep clear of mechanical stops and leave full-range sweeps disabled with the linkage attached.
- [ ] Connect the Motion sensors one at a time and run `sensor_test` for each. Verify ultrasonic echo level before hookup, then compare measured distance with a ruler. Confirm IMU identity, axes and level orientation. Confirm the INA219 shunt and placement, zero current reading, and voltage and current against a meter under a known load.
- [ ] Exercise both motor channels and steering on the verified supply with the wheels raised. Check rail sag and controller resets on initial motion and direction changes. If the shared supply browns out, correct the power arrangement and repeat before integrating.

## 3. Hazard Feather alone

- [ ] Boot the Hazard Feather alone and run `blink`. Identify the gas and temperature sensor parts. Verify DS18B20 3.3V VDD/DQ pull-up and MQ-2 AO protection (20k top/10k bottom) before connecting GPIO6/GPIO5. Check one probe, asynchronous conversion, disconnect/reconnect and fault recovery; verify the MicroPython 1-Wire modules are installed.
- [ ] Run `sensor_test` one sensor at a time. Record gas raw counts and ADC voltage where the firmware supports it at ambient conditions and through the sensor’s specified warmup. Check temperature against a reference. Establish thresholds for the installed gas sensor and divider. Use a simulator or a bounded electrical input approved for the ADC to exercise thresholds. Do not create a toxic, flammable, or oxygen-displacing atmosphere.
- [ ] Verify the MOSFET trigger side with the fan load isolated. Confirm a 3.3 V signal can select both states and that the trigger cannot drive excess voltage back into the Feather. Connect the fan to the switched 5 V supply with its correct polarity, then use `fan_test` for deliberate off/on commands. Verify IRLZ44N gate drive, voltage drop and temperature; add a suitable gate driver or part specified at 3.3V if needed. Record active-high polarity before setting `fan_active_high: true`. Measure startup and running current, check 5 V regulation, and record fan state with the Feather booting, reset, disconnected, and unpowered. Repeat with actuator power off and then on. A firmware request cannot establish airflow when the fan supply or controller is down.
- [ ] With the fan and sensors functioning, check response to an unplugged, shorted, or failed sensor using a safe test fixture or simulator where appropriate. Record which analog wiring failures the installed hardware reliably distinguishes. An open analog input can float. Treat a plausible reading on an open input as a detection gap, and retain the production readiness gate.

## 4. UART, access point and production startup

- [ ] Run `uart_test` at 115200 baud. Verify both crossed signal wires and the common ground. Check traffic in both directions, boot in both orders, and verify recovery after resetting each board independently.
- [ ] Run `wifi_test` on Hazard alone. Record its actual AP address, join it without external network access, and repeat after a soft reset. Check the analog sensors again with the AP active. The Motion Feather should boot and operate without Wi-Fi.
- [ ] Reinstall the production packages and verified local configs. Keep retreat disabled. With actuator power disconnected first, confirm both production apps start disarmed, show readiness and data freshness correctly, and maintain safe output when a required sensor is absent. Confirm the fan requests off in normal state and on during warmup, warning, danger and sensor fault. Check actual fan operation separately from the reported command.
- [ ] If the TFT is enabled, check orientation, offset, text, and update timing with the AP and UART active. Confirm the display does not delay safety responses.
- [ ] With wheels raised and power restored, confirm the battery, current, obstacle, and tilt checks stop motion at their configured thresholds. Check output shutdown on watchdog reset, the independent physical motor-power cutoff, emergency-stop latching, and that all faults require explicit rearming after recovery.

## 5. Production motion and inspection

- [ ] Hold manual forward, then release, cancel touch, blur the browser, and disconnect Wi-Fi in separate trials. Measure output shutdown within 500 ms of the last valid manual command plus one control-loop cycle. Motor coast and stopping distance are separate measurements.
- [ ] Disconnect UART during drive. Verify output shutdown at the 1000 ms peer timeout plus one loop cycle. Heartbeats alone must not keep the manual command alive. Reset and reconnect each board and verify outputs stay disarmed until explicitly rearmed.
- [ ] Activate emergency stop during each inspection phase while browser polling and UART are active. Confirm the stop latches. Release, reset, and reconnect without rearming and verify there is no motion.
- [ ] Trigger a hazard with safe electrical input or simulator injection. Verify immediate motion inhibition and the existing gas filtering and clearing hysteresis. Use simulator injection only with the simulated system. Confirm clearing a hazard does not rearm motion.
- [ ] In a short, straight, clear mock tunnel, leave retreat disabled. Verify Inspect (default 5 s) → Turnaround (default 0.5 s) → Finished with the rover stopped and disarmed. Repeat Start during each phase to confirm it cannot restart or extend the trip. Check configured `inspection_ms` and `turnaround_ms` and centered steering throughout.
- [ ] As a separate optional check after verifying a clear rear path, enable retreat and confirm Inspect → Turnaround → Retreat → Finished. Motion uses 20% throttle on the measured-time legs. Record actual travel and stopping distance. An injected hazard during entry must stop immediately and ventilate for 5 s before any permitted reverse. Verify reverse duration is capped at the elapsed entry time, and that a hazard before initial movement produces no reverse pulse.
- [ ] Inject tilt, low voltage, sensor fault and peer loss during ventilation and retreat. Verify no reverse movement on fault. Restore retreat to disabled after testing and repeat affected checks after changing wiring, configuration, or drivers.

This acceptance test covers a classroom demonstrator in a mock tunnel. Sensor readings and operation of the fan do not establish that air is safe for entry.
