# Bench checklist for the diagram-only rover

No physical checks below have been completed by the software tests. Record board revisions, wiring, measured values and outcomes. Follow [the current wiring guide](hardware.md); earlier dual-channel/extra-sensor instructions are historical.

## 1. Five electrical checks before loads are energized

- [ ] Verify motor ratings and combined startup/stall current of both parallel motors against one TB6612 channel and actual breakout thermal limits. Resolve the raw2S/3–6V motor mismatch with an appropriate rail if needed; duty caps do not establish safe voltage.
- [ ] Verify the5V buck setting and regulation under aggregate startup loads. Keep actuator/heater current off breadboard rails.
- [ ] Identify regular/Reverse Feather and match every actual wire to the profile. VCC/STBY=3.3V, no GPIO14 tied to STBY, unused B inputs low, common ground. Confirm PWM/directions remain inactive at boot/reset/disconnection.
- [ ] Verify IRLZ44N gate drive at the actual fan load, off state, startup, voltage drop and heating. Correct the gate-drive stage if needed; active-high config alone does not prove compatibility.
- [ ] Verify battery/protection/charger and fuse/wire/switch/connectors against load and inrush. Check polarity, shorts, capacitor ratings, physical cutoff and USB power isolation.

## 2. Motion board alone

- [ ] Boot USB-only with motor/servo load power disconnected; replace old startup files only after backup. Blink, import test and confirm zero motion.
- [ ] With wheels raised and verified current-limited motor supply, use `MotorTest().pulse('both',.15,300)` and then a negative bounded pulse. Both motors share A; left/right independent commands must be rejected. Check both wheels propel the vehicle in the same direction; correct physical lead polarity if needed. Record `motor_inverted`.
- [ ] Check1kHz PWM, default100ms reversal deadtime and shutdown on stop/Ctrl-C/errors. Verify actual stopping/braking with STBY held high; no GPIO standby shutdown is available.
- [ ] Test servo detached: explicit1500µs center, then small adjustments within1400–1600µs initially. Attach at mechanical center and record clearance at endpoints.

## 3. Hazard board alone

- [ ] Verify MQ-2 supply/AO/divider before connecting ADC1 GPIO5. Original10k-top/20k-bottom gives nominal scale1.5 and about3.33V at5V AO; establish protection/range margin. Record any resistor change and measured scale.
- [ ] Condition MQ-2 per its actual documentation, measure startup stabilization and establish raw warning/danger thresholds with the installed divider. Do not generate a hazardous atmosphere for testing; use appropriate safe electrical input/simulation.
- [ ] Verify one DS18B20 with3.3V VDD and4.7k DQ pull-up to3.3V, GPIO6, lead order and MicroPython modules. Run the800ms timed two-read example; compare against a reference and check disconnect/reconnect/CRC faults. A pause over2s restarts conversion.
- [ ] Test fan in bounded pulses after gate-drive verification. Check correct airflow/current and5V sag. Check reset/unpowered fan behavior; a fan command is not proof of airflow. Preserve gas/temperature fault inhibition and fan requests.

## 4. Communications and explicit demo startup

- [ ] Test UART115200 with crossed TX/RX and common GND, both boot orders and either-board reset. Test Hazard's offline protected AP alone. Motion does not need Wi-Fi.
- [ ] Fill measured Hazard values in its private config. Verify the diagram-only mode's absent-sensor limitations before setting Motion `timed_demo_confirmed` and each board's `hardware_confirmed`; do not enable flags merely to bypass startup checks.
- [ ] With actuator power disconnected first, load current production packages. Dashboard must show `timed_demo`, no obstacle/tilt/power sensing, and `Not installed` values; it must not display fabricated healthy measurements.
- [ ] With wheels raised, check manual throttle at most20%, release/blur and500ms expiry, peer loss after1000ms plus a loop cycle, emergency-stop latch, explicit reset/rearm and no motion after board restart. Simulated hardware read failures must still inhibit motion.

## 5. Timed demonstration in a clear mock tunnel

- [ ] Use a short straight clear supervised path and accessible physical cutoff. There is no obstacle, tilt, battery/current or position feedback. Verify no binding or obstructions before each trial.
- [ ] Keep reverse disabled initially. Entry at20% lasts at most5s, then stopped turnaround0.5s and finished/disarmed. Repeated Start must not extend the trip.
- [ ] After checking the entire rear path, optionally enable timed reverse for elapsed entry time. A warning/danger during entry stops and adds5s ventilation before any permitted reverse; gas/temperature fault, peer loss or estop prevents movement. Reverse does not measure return to the entrance.
- [ ] Exercise emergency stop, peer loss and hazard sensor faults in every phase. Clear/reset/reconnect without arming must never restart motion. Repeat affected tests after changing wiring/configs. Restore reverse disabled after testing.

Legacy `sensor_guarded` mode retains real ultrasonic/IMU/INA219 protections only when those sensors are installed and configured. It is not selected for this inventory. This is a classroom mock-tunnel demonstrator; sensor/fan operation does not establish safe air for human entry.
