# Live hazard status

The local dashboard must show the rover's actual environmental classification,
using Normal, Warning, Danger, Warming up or Sensor fault. A low temperature
alone must not force a Safe result. Keep raw MQ-2 values and uncalibrated quality
visible; these thresholds do not establish ppm or certified air safety.

Use the user's chosen rover profile: temperature warning35C/danger40C; gas
warning30000 raw16-bit ADC/danger45000. Warning retains the five-sample gas
average; danger retains the instantaneous reading. Clearing requires temperature
strictly below33C and averaged gas strictly below27000 for three seconds.
The RCWL-1601 range driver and existing below25cm obstacle guard stay unchanged.

Publish the existing onboard Hazard result independently of actuator readiness.
Keep bench/production authority separate: false hardware confirmations, bench
arming rejection, emergency stop, sensor gates, leases and watchdogs stay intact.
An alternative temperature-only browser label would ignore gas and duplicate
classification; forcing Safe would misrepresent missing/uncalibrated data.

Temperature thresholds are explicit rover configuration, validated before GPIO.
Legacy profiles without them retain35/45C defaults. Readout freshness must not
outlive either environmental input. Actual fault messages remain visible when a
measurement is missing. No automatic fan/motor behavior changes are authorized
by this status fix; current fan-test mode remains bounded and manual.

Verify boundaries, averaging, hysteresis, invalid settings/samples, stale status,
bench propulsion rejection and browser rendering. Back up the live rover before
upload, verify hashes/config, restore radio telemetry and observe the real page.
No physical heating or alcohol exposure is performed by automated tests.
