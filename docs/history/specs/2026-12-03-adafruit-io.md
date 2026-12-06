# Adafruit IO telemetry

User-authorized goal: implement cloud IoT telemetry and configure the signed-in Adafruit IO account for the December 5 submission. Preserve all current firmware behavior.

Only Hazard ESP32 connects to internet Wi-Fi and Adafruit IO. Keep UART and protected local AP dashboard. Publish gas-level (raw MQ2 ADC), temperature (DS18B20 Celsius), hazard-status, fan-status every 10000 ms when online. Preserve warming/fault status rather than inventing normal readings. Omit unavailable sensor values. No cloud actuator/control subscription.

Use MQTT over validated TLS or HTTPS, isolating DNS, connection and retry work from the control loop. A dedicated ESP32 network worker is acceptable only with bounded work, a single latest-value mailbox and verified MicroPython GIL/socket behavior; use cooperative nonblocking transport where practical. Never run synchronous network calls in hazard/control loop. Backoff without queued replay bursts; target 24 points/minute.

Optional cloud configuration in ignored config.local.json; public templates contain disabled placeholders only. Preserve existing physical confirmation flags and GPIO settings. Do not flash or actuate hardware. Configure private feeds and a monitoring dashboard without actuator controls in existing account. Do not put credentials into commits, logs, reports or screenshots. Document setup and bench tests, and distinguish host verification from physical proof.
