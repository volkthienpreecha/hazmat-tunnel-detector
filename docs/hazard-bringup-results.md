# Hazard2101 bench verification — 2026-12-04

Hazard2101 is the regular Adafruit ESP32-S3 TFT Feather sensor board; Motion101 is the car board and was unplugged for these tests. Serial paths can renumber. Original Hazard files were backed up privately before uploading. This is stationary diagnostic firmware: no UART, motor, servo, fan or gas ADC activation.

| Item | Observed result |
| --- | --- |
| DS18B20 GPIO6 | Six original conversions26.4375–26.5°C; later integrated runs22.6875–23.125°C. ROM28ea28c900000094. Real conversions, no probe-warming response test yet. |
| RCWL1601 TRIG11/ECHO12 at3.3V |24initial echoes, changing2.65–5.62cm. Later integrated runs17.76–18.09cm. Echoes work; earlier30cm reference did not match and distance accuracy remains unverified. |
| Breadboard rails | User initially omitted ESP32 3.3V/GND connections; both sensors produced readings after those were connected. |
| Wi-Fi | Real iPhone hotspot association verified, station address172.20.10.2. Exact scanned SSID used; credentials remain ignored/private. Hotspot must remain available. |
| HTTPS | Actual Adafruit IO group POST succeeded using verified TLS/root/leaf pin and synchronized UTC. Repeated automatic publishing verified after clean restart and hotspot reopening: UTC08:04:13 temperature23.25°C/distance31.172412cm;08:04:28 temperature23.3125°C/distance31.9655168cm;08:04:43 temperature23.4375°C/distance17.431034cm. Each has fresh Vercel timestamps,15s apart; Safari showed the real temperature/distance cards. |
| MQ2 GPIO5 | External5V rail unpowered; no valid gas test. Equal4.7kΩ divider inverse2.0 configured. |
| Fan GPIO9 | No fan/driver installed; output not initialized. |
| Motion/UART | No motor testing or new UART integration in this session. Earlier two-board nonce PING/PONG10/10 is separate evidence. |

Host verification:122Python tests;6cloud API tests; desktop/mobile cloud browser checks; local diagnostic isolation/freshness and existing simulated manual/autonomous controls. One independent final review found delayed-range transport and cloud age issues; regressions now bound receiver-issued probe roundtrip and expire distance immediately before cloud serialization. Physical deployment verified23file SHA256 hashes; telemetry module was subsequently updated for MicroPython dictionary-subclass compatibility. A passing simulator is not evidence of real motors, steering, fan or calibrated gas performance.

Bounded consolidation: earlier diagram-only inventory is superseded for Hazard by the user-added RCWL1601; permanent101/2101 role labels and prior standalone UART evidence remain valid. Correct powered rails and exact scanned hotspot spelling are confirmed setup lessons. Host tests missed a MicroPython dictionary-subclass copy incompatibility; actual device HTTPS posting verified the explicit-items fix. Retain hardware tests alongside host regressions. These are project-scoped observations; no global workflow changes are justified by this single bringup.
