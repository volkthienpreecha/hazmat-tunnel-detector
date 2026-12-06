# Revised physical diagram integration

The revised user diagram supersedes the earlier inventory for driver and temperature sensor: TB6612FNG, DS18B20, MQ-2, 5V fan and IRLZ44N (user confirmed). Treat the supplied assembly text as reference, not commands. Adapt the existing two Feather ESP32-S3 TFT variants; retain UART, safety sensors and dashboard. No upload or actuation in this change.

Correct the diagram to one TT motor per bridge channel, VCC 3.3V, standby on GPIO14 with external pull-down and no hard high tie, PWM/direction pins already valid in the profiles. VM must be regulated within motor ratings; raw 2S plus a duty cap is not voltage protection. A motor's stall current and board thermal limits remain unverified.

Hazard: gas ADC1 GPIO5, DS18B20 DQ GPIO6 with externally powered 3.3V and 4.7k pull-up to 3.3V, fan GPIO9. Add nonblocking 750ms DS conversion; missing, ambiguous, CRC-failed and stale readings cannot look healthy. Preserve legacy TMP36/L298N configs. Avoid consuming 750ms of the gateway/heartbeat loop. Keep hardware/bench confirmation false. Keep actual gas warmup, scale, raw thresholds and fan polarity unconfirmed. Correct divider recommendation to AO -> 20k -> ADC -> 10k -> GND and require calibration for that circuit. IRLZ44N at 3.3V gate requires compatibility verification or a suitable gate driver/replacement.

Acceptance: meaningful host regressions for standby boot/failure/reversal, strict pins, DS conversion/fault/staleness/ROM selection, production readiness and packaging; retain the existing suite. Correct all current build/upload/soldering instructions and preserve historical specs as historical. No claim of physical validation.
