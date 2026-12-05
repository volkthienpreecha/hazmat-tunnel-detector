# Connected-board bench results — December 4, 2026

Current assembled motor wiring supersedes the earlier shared-channel/STBY14
proposal: see [final bring-up](final-bringup-results.md).


These are communication and software checks. They do not establish motor,
servo, fan, supply, gas calibration or tunnel-range acceptance.

## Identification and preservation

| Role | Queried chip / station MAC | USB serial | Port during testing | MicroPython |
| --- | --- | --- | --- | --- |
| Rover, former Hazard | `d0cf130981ac` | `d0cf130981ac0000` | `/dev/cu.usbmodem1101` | 1.28 |
| External gateway, former Motion | `d0cf130ae464` | `d0cf130ae4640000` | `/dev/cu.usbmodem2101` | 1.29 |

Port numbers changed from earlier sessions. Both actual station MACs were queried;
the USB suffix was not used to select a role.

Before writes, all 28 rover and 21 gateway filesystem files were copied and
remote SHA-256 verified. Private backups and manifests are under
`artifacts/espnow-bringup-20261204/hazard-before-redesign` and
`gateway-board-before-redesign`. Earlier working Hazard/Motion backups are also
retained under `artifacts/motion-bringup-20261204`. These ignored local files
contain credentials and must not be pushed. They are filesystem backups, not
raw flash images. Existing interpreters were retained.

The new applications were uploaded with exact role/identity checks, per-file
SHA-256 comparison, private confirmation flags false and `main.py` last. Runtime
configuration and authenticated packet encode/decode were exercised on each
installed MicroPython version. An initial upload's combined imports exceeded the
existing 2-second watchdog before replacing main; staged imports with watchdog
feeds resolved this without relaxing production watchdogs.

## Real radio and application checks

- RAM-only encrypted fixed-channel 6 probes: each board received 10 unique pings
  and 10 matched pong replies. Peer encryption was queried as enabled. Both old
  apps restarted afterward; this first probe changed no firmware files.
- Full production-format application test after the USB repairs: **10 safe-stop
  requests, 10 matched accepted rover acknowledgments**. Arming and reset both
  returned `fresh non-bench rover required`. The host received 41 state frames,
  40 with fresh radio telemetry, and no device errors.
- Real DS18B20 readings were around 21.5°C in that test. Real RCWL-1601 readings
  included roughly 36–38 cm; stale/invalid distance remained null. This is data
  path evidence, not calibrated sensor accuracy.
- Every checked linked state reported bench mode, disarmed, throttle zero and
  outputs disabled. Emergency stop was latched. No actuator verification flags
  were enabled and no motor/servo/fan outputs were initialized.

Earlier large USB frames were truncated or delayed acknowledgments beyond the
200 ms lease. Intermediate tests returned 8/10, 9/10 and 19/20 stop replies, with
lease dropouts. The final fix uses compact numeric state payloads, 64-byte native
USB writes with a 256-byte tick budget, 5 Hz USB state and no unnecessary
heartbeat acknowledgments. Hello and command acknowledgments remain. The final
10/10 result does not imply a lossless radio or certify latency under motor load.
Deadlines were not increased to obtain this result.

Private evidence: `{rover,gateway}-radio-probe.log`, deployment manifests and
`full-application-link-compact.log` in the same artifacts directory. Failed and
intermediate logs were retained rather than replaced with success claims.

## Cloud and browser path

The gateway could not join its saved Wi-Fi network in an 8-second bounded probe
(`WIFI_CONNECTED False`, status 201). Direct gateway cloud publishing is therefore
not verified on the available network; its private publisher is disabled for the
fixed-channel demonstration. No password or network name was printed.

The laptop fallback was exercised with the actual gateway serial stream and
existing private cloud credentials. Adafruit IO returned new real temperature
and distance samples at `2026-12-05T00:44:16Z` and later samples at
`00:44:31Z`; hazard/fan samples also advanced to `00:44:46Z`. These UTC times are
the afternoon of December 4 locally. Hazard stayed `unavailable`, fan stayed
`NOT_INSTALLED`, and gas was not fabricated. The five existing feeds do not
include motion status; motion is visible in the live USB panel instead.

Actual Chromium connected to the physical gateway through the localhost bridge
and displayed `Live · CH 6`, `USB live · Stationary bench`, real front distance,
`Stop latched`, and disabled Arm, with no JavaScript errors. This uses the real
serial/radio path, independently of the simulated browser regression suite.

## Software verification

181 Python tests pass, including legacy UART behavior, authenticated replay
protection, receiver-issued expiry permits, USB owner/lease/sequence handling,
local range checks, queue priority, cloud snapshot expiry, packaging and inert
bench hardware. Six cloud API tests and desktop/mobile Chromium tests cover
keyboard/release/focus/unplug, malformed/stale state, queued versus rover ACKs,
timing controls, session correlation and localhost bridge selection.

Independent review findings were reproduced and repaired. A targeted follow-up
found malformed compact flags could normalize to safe browser values; strict
binary flags and matching inner/outer bench status now reject those frames.
The rover's independent hardware gates remain authoritative.

The standalone signal package is prepared for the new rover pin map and host
tested for PWM/direction/50 Hz servo setup and cleanup. It was **not run on the
connected GPIOs**. See [deployment and electrical acceptance](espnow-deployment.md).

## Remaining physical acceptance

External regulated power, TB6612, fuse/buck, fan and MQ-2 were unavailable.
Combined motor voltage/current suitability, potential separate channels,
standby pull-down, actual PWM waveforms, wheel direction, servo travel, loaded
stopping, airflow and tunnel range remain unverified. The build stays in bench
mode until those measurements are recorded. Timed return has no position sensor
or rear obstacle sensor and cannot guarantee return to the entrance.
