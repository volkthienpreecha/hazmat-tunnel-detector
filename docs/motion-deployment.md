# Motion bring-up and later deployment

The car board is currently Motion101: USB serial `d0cf130ae4640000`, MicroPython ID `d0cf130ae464`, MicroPython1.29. Hazard2101 is `d0cf130981ac0000` / `d0cf130981ac`, MicroPython1.28. USB path numbers can change. Match IDs, role and physical labels before every upload. Both use the regular Adafruit Feather ESP32-S3 TFT profile.

## How the motor code works

`shared/control.py` owns arm, drive, inspection, stop and timeouts. `shared/runtime.py` receives Hazard UART data/commands, samples inputs, applies the controller snapshot and schedules telemetry every200ms. `shared/actuators.py` converts throttle and steering into GPIO signals.

| Signal | GPIO | Existing production behavior |
| --- | --- | --- |
| TB6612 PWMA |5|1kHz PWM; `int(min(abs(throttle), motor_pwm_limit)*65535)` |
| AIN1 / AIN2 |9 /10|Positive throttle:1/0. Negative:0/1. Inversion option reverses polarity. |
| Stop |5,9,10|PWM duty0; both direction outputs low. Stop attempts all outputs even after failures. |
| Reversal |5,9,10|Disable first; wait at least100ms before opposite direction. Caller repeats the request during normal20ms loop. |
| Steering |18|50Hz (20ms period), neutral1500µs, initial endpoints1400/1600µs; configured inversion supported. |
| Board UART |TX1 / RX2|UART1,115200baud,8N1,3.3V logic; crossed TX/RX and common ground. |

The regular Motion template selects TB6612FNG, `single_channel_parallel`, and `hardwired_high` standby. Both motors therefore receive the same channel-A drive; channelB is unused and there is no independent wheel speed or differential steering. The steering servo supplies steering. No standby GPIO is allocated in this layout. STBY wiring is an unverified production proposal, not an instruction to connect it during USB tests.

The actuator cap is50% duty. The template's `timed_demo` controller accepts manual commands only within±20%; inspection uses+20%. Inspection drives straight for up to5000ms, pauses500ms, and stays stopped/disarmed with retreat disabled (the default). An explicitly enabled retreat uses−20% for elapsed entry time; a warning/danger during a mission first stops in ventilation for5000ms. It does not turn the vehicle around using the servo.

Preserved protections: command lease500ms, peer telemetry timeout1000ms, queued movement-command expiry200ms,2s hardware watchdog, explicit arming, latching emergency stop, healthy reset, session-change disarm and bounded framing. `sensor_guarded` additionally needs real ultrasonic/IMU/current/voltage data; `hazard_range_guarded` needs fresh Hazard distance with source/roundtrip age≤500ms. `timed_demo` omits obstacle/tilt/power protections and requires separate confirmation. Current bench mode enters none of these production controllers.

## Installed communication-only bench

Both private configs have `bench_mode: "communication_only"`, `hardware_confirmed: false`, `bench_confirmed: false`. Motion initializes UART only, reports disarmed/zero throttle/zero steering and `outputs_enabled: false`, and never constructs MotorBank or ServoOutput. It rejects arm/drive/inspect/reset; safe stop is acknowledged. No signal tests run automatically. The1s link freshness and2s watchdog remain active.

Hazard stays in its existing stationary diagnostic mode, with gas unpowered and fan absent. The optional bench selector enables UART while keeping HTTP motion commands disabled. It sends `hazard: "fault"` to Motion because safe gas sensing is unavailable; its local/cloud hazard remains `unavailable`. It sends one safe-stop probe per second and exposes `bench_link` in local `/api/state`. A successful `stop_acknowledged` requires the current probe's matching sequence, a fresh Motion session/link, a fresh ACK and a disarmed snapshot explicitly reporting disabled outputs. A hello or stale link invalidates the result. An ACK is communication evidence, not an electrical measurement.

Remove the bench selector from Hazard's config to restore the prior UART-isolated diagnostics. Do not remove it from Motion and set confirmation flags just to make production boot: the electrical checks below are still required.

## Backups and packages

Private, ignored backups and packages are in `artifacts/motion-bringup-20261204/`:

- `motion101-backup/`: all4original files, including original boot and course INA219 scripts.
- `hazard2101-backup/`: all27working files including cloud credentials/config, firmware, certificate and dashboard.
- Each `MANIFEST.json` records device ID, MicroPython version, file sizes and remote/local SHA256 comparisons.
- `motion-package/` and `hazard-package/`: deployed communication bench applications; local config stays private.
- `signal-package/`: separate, inert standalone signal test. **It is prepared but has not been uploaded or physically exercised.**

These are application filesystem backups, not raw bootloader/interpreter flash images. The interpreter was not reflashed. An interrupted early backup attempt is not an accepted backup; use the specifically named folders above. Never publish any private backup/package. The original Motion boot was an inert MicroPython template; unrelated course files were left on Motion, and no filesystem erase was used. All uploaded application files were verified, main last.

Rebuild credential-free packages into new directories with the existing tools:

```sh
python3 tools/package_firmware.py motion /tmp/hazmat-motion-new
python3 tools/package_firmware.py hazard /tmp/hazmat-hazard-new
python3 tools/package_firmware.py bringup /tmp/hazmat-signals-new --test signal_test
```

Use the preserved private config for Hazard; add only the communication bench selector for UART tests. Use the regular Motion template plus that selector for USB-only bench; leave all hardware/bench/timed-demo/range confirmation flags false. These packages do not contain personal credentials by default. Use `mpremote connect list` and verify MicroPython unique ID before choosing a port. Close Thonny/other serial clients first. Back up before subsequent updates too. Upload boot, explicit shared files, private config and main last; Hazard also needs gateway, certificate and dashboard. Copying the outer package folder does not install it correctly. Reboot after upload so cached modules cannot mask changes.

## Standalone USB signal measurements

Physically disconnect **all driver input and servo signal leads** from the Motion GPIOs before using these commands. Keep motor/servo load power disconnected; use USB only. Connect the instrument ground to ESP32 GND. Never connect a meter in current mode across a GPIO. Do not claim physical wiring confirmation based on software results.

Upload the separate `signal-package` (its main only prints readiness; it has no watchdog/control loop). This replaces the bench startup temporarily; back up and retain its config/main first. Production MotorTest/ServoTest are different, load-driving helpers and still require confirmed hardware. These signal-only helpers need no global confirmation flag. After physically disconnecting the loads, explicitly acknowledge that fact in the REPL:

```python
from bringup.signal_test import SignalTest
signal = SignalTest(loads_disconnected=True)
signal.motor_pwm(0.25, 2000) # GPIO5:1kHz,25%;9 and10 held low; all low afterward.
signal.direction(1, 2000)   # GPIO9 high,10 low;5 held low; both low afterward.
signal.direction(-1, 2000)  # GPIO9 low,10 high;5 held low; both low afterward.
signal.servo(1500, 2000)    # GPIO18:50Hz,1.5ms high /20ms period; disabled afterward.
signal.servo(1400, 2000)
signal.servo(1600, 2000)
signal.stop()
```

A DC meter may show approximately0.825V at25% PWM with3.3V logic, and about0.248V at1500µs/50Hz. These are ideal averages; meter bandwidth/settling can differ. A meter cannot establish frequency, pulse width or reversal dead time. On a scope verify approximately3.3V high,1ms motor period,250µs high at25%, and20ms servo period with the requested1.4/1.5/1.6ms high. Each signal call is bounded to2000ms and cleans up on completion/error/Ctrl-C. Invalid duty/direction/pulse/duration is rejected before output setup. Cleanup failures latch a fault, retain failed resources for retry, and block further signal generation; disconnect USB and inspect before resuming. No sweeps or automatic centering occur. Reinstall the retained Motion bench main/shared/config afterward.

## Electrical release gate when parts arrive

1. Identify each motor and its **rated voltage**. At the intended regulated motor voltage, obtain or safely measure each motor's running, startup and stall current. Record source, supply and conditions. Do not infer stall current from no-load current.
2. For parallel channelA, add both motors' currents, including simultaneous start/stall. Compare against the actual breakout's continuous current, pulse-duration limits and thermal capability, with margin. Toshiba lists1.2A per channel and3.2A only as a10ms single-pulse absolute maximum;3.2A is not a continuous allowance. [Toshiba TB6612FNG datasheet](https://toshiba.semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG).
3. If the combined load is unsuitable, use one motor per independent channel **only if each load and the package's shared thermal limit are suitable**. The existing dual-channel adapter supports this, but it needs an approved revised pin map/wiring and per-motor calibration. It does not double the chip's thermal budget. Select a higher-current driver if needed. Do not parallel driver outputs as an improvised current upgrade.
4. Match motor supply to motor rating. PWM switches the full rail voltage and is not a voltage regulator/current limiter. A50% duty cap does not make an excessive VM safe. Toshiba's normal VM range tops out at13.5V;15V is an absolute maximum, not a target. Confirm logic supply, decoupling, standby behavior and common ground from the actual breakout documentation.
5. Fit the fuse, rated wiring and buck converter. Verify regulator voltage/polarity unloaded first, then under realistic load and transients. Use a regulated servo rail appropriate to its specification; do not power the servo or motors from an ESP32GPIO or the3.3V regulator. Check USB/external5V isolation before connecting either. External regulated5V, the driver, converter and fuse are currently pending.
6. With loads disconnected, scope the logic signals using the separate package above. Verify safe boot, low disabled outputs, emergency-stop path, reversal dead time and real neutral/endpoints. Record actual measurements. Then validate one raised-wheel/current-limited motor at a time and servo with linkage detached; keep an accessible power cutoff. These future load tests have **not** been authorized or performed in the current USB task.
7. Install/calibrate MQ2 and fan circuitry before Hazard production; validate ultrasonic accuracy and fail-safe behavior. Select the intended Motion production safety mode explicitly. With no local IMU/current/voltage sensors, the current demo cannot claim those protections. Keep reverse disabled until its path is independently safe.
8. Only after documented physical acceptance, create a new private production config with the appropriate confirmations and **remove** `bench_mode`; preserve the USB bench config separately. Do not edit shared production safety code or reduce timeouts to pass a test. Package production, back up both boards again, upload main last, verify hashes, reboot with load power off, then follow [bench acceptance](bench-test.md).

## Cloud support boundary

The current cloud publisher/Vercel reader support gas-level, temperature, hazard-status, fan-status and obstacle-distance only. Motion status and `bench_link` are available through Hazard's local `/api/state`; there is no Motion Adafruit IO feed or Vercel Motion card in this revision. Environmental cloud verification proves those feeds survived the bench update, not Motion status propagation to the cloud. Adding Motion cloud support would require a feed definition/publisher change and corresponding Vercel API/UI update with freshness handling.
