# ESP32 repository check — 2026-12-02

Inspected GitHub main at 263fb0f5ceeb3b7c073fbb4237d7e2ab9e822915.
Baseline: 26 Python tests passed; both firmware packages built; Python and
dashboard JavaScript syntax checks passed. Physical hardware was not tested.

## Gas sensor and turbine/fan

Present: `firmware/shared/hardware.py` reads an analog gas ADC and TMP36
temperature. `Hazard` in `firmware/shared/control.py` implements warmup, raw gas
thresholds, warning/danger, hysteresis and fan demand. `firmware/hazard/gateway.py`
samples these sensors and commands the fan GPIO. A MOSFET/load driver is assumed.

Limits: gas sensor model and calibration are unconfirmed; readings are raw ADC,
not ppm. The fan code is on/off, with no speed/tachometer feedback. If "turbine"
means a different actuator or a flow/power sensor, no dedicated driver was found.

## Connecting the two ESP32s

Present: `firmware/shared/protocol.py` and `runtime.py` implement bidirectional
UART at 115200 baud, versioned JSON frames, acknowledgments, boot sessions,
replay rejection, telemetry freshness, command expiry and stop priority.
Connect TX to the other board's RX in both directions plus common ground.
This is wired UART; no ESP-NOW or wireless board-to-board link was found.

## Car controls and autonomous entry/exit

Present: two rear-motor H-bridge PWM/direction outputs, steering servo, front
ultrasonic, IMU/power checks, manual dashboard driving, arming and latched stop.
Baseline autonomy drove indefinitely in normal conditions and only performed a
fixed two-second reverse after a hazard. A direct fake-clock probe confirmed
normal entry was still driving after 30 seconds and accepted a repeated start.

The approved change adds a bounded normal trip: configurable entry, stopped
turnaround, opt-in reverse for elapsed entry time, finish/disarm. Hazards stop
entry and add five seconds ventilation. Repeated starts cannot reset the trip.
See the 2026-12-02 design and `tests/test_mission.py` for acceptance criteria.

## Hardware readiness

Firmware targets MicroPython and assumes an ESP32-S3 TFT Feather arrangement.
The exact Feather revision, sensor/driver models and GPIO assignments remain
unconfirmed; the example deliberately has null pins and hardware_confirmed=false.
No board has been flashed or motors activated by this repository check. Use the
hardware worksheet and bench checklist before a physical movement test.
