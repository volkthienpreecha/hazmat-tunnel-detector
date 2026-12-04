# Adafruit IO on the Hazard board

The local dashboard, UART and Motion firmware work without an internet connection. Optional cloud publishing uses one outbound [HTTPS group request](https://io.adafruit.com/api/docs/http.html#create-group-data) per fifteen-second sample period. No commands are read from the cloud. The fan status describes the controller's requested output, without mechanical feedback.

## Configure the account

1. Sign in at [Adafruit IO](https://io.adafruit.com/). In **Feeds**, create five private feeds in the **Default** group. Check each key against the following table.
2. Create a private dashboard. Add line charts for the three numeric feeds and stream or text display blocks for the two status feeds. Omit buttons, toggles and sliders.
3. Find the username and active key under **View AIO Key**. Never share a key screenshot, console dump, or the device configuration. A dashboard viewer needs account access for a private dashboard.

| Feed key | Value |
| --- | --- |
| gas-level | Raw MQ2 ADC counts. Rail values and missing readings are omitted. This is not a calibrated gas concentration. |
| temperature | Degrees Celsius from the installed temperature sensor. Select DS18B20 for the tunnel build. |
| hazard-status | warming, normal, warning, danger, fault or unavailable (stationary diagnostics) |
| fan-status | ON, OFF, NOT_INSTALLED or OUTPUT_DISABLED; commanded state, no feedback |
| obstacle-distance | Fresh front ultrasonic distance in cm (2–450); physical calibration still required. |

Missing numeric samples create gaps. A dashboard may retain an older number. Check its timestamp and the hazard-status feed before interpreting it.

## Prepare the board files

1. Follow the board-specific setup in the README. For a fresh board, build an empty staging directory with `python3 tools/package_firmware.py hazard output/hazard-cloud` and create the private file with `python3 tools/configure_board.py hazard adafruit_feather_esp32s3_tft output/hazard-cloud/config.local.json`. Substitute the reverse-TFT profile when appropriate. For an existing board, preserve its private configuration, physical confirmations and GPIO mapping.
2. In **Hazard's** ignored `config.local.json`, set the nested `cloud` fields `wifi_ssid`, `wifi_password`, `username` and `key`. Use a supported 2.4 GHz password-protected network without a captive portal. Set `enabled` to the JSON boolean `true` for a supervised bench run. Keep the operator token and AP password separate from the cloud credentials. To revert to offline operation, set `enabled` to `false` and restart. Leave Motion unchanged.
3. During authorized bench setup, copy the **contents** of the staging directory to Hazard's MicroPython filesystem root, including `aio-root.der`, `shared/`, `dashboard/` and the private configuration. Use the existing README upload procedure. Back up the board first.
4. Set and verify the board's UTC clock after a cold boot before expecting authenticated TLS. On a disarmed bench, use `TZ=UTC mpremote rtc --set` with the correct serial device selected, then check `mpremote rtc` against UTC. The firmware does not fetch network time. Recheck after power loss.
5. Connect a local client to the protected rover AP. The local HTTP listener binds to that AP's address. Wi-Fi association can move the AP to the router's radio channel. A local client may need to reassociate.

The packaged DER trust anchor is DigiCert Global Root G2, SHA-256 `cb3ccbb76031e5e0138f8dd39a23f9de47ffc35e43c1144cea27d46a5ab1cb5f`. The observed Adafruit endpoint chain used the GeoTrust TLS RSA CA G1 intermediate. If the chain changes, verify the new root independently before updating it. Leave certificate and hostname verification enabled.

The firmware also pins the leaf certificate and checks UTC against the overlap of **all** dates in the host-verified chain. The current window is **2026-07-14 00:00:00 through 2027-01-28 23:59:59 UTC**. Adafruit may renew sooner. Renewal or an unknown certificate stops publishing until a maintainer runs `python3 tools/refresh_aio_pin.py` with Python 3.13+ and OpenSSL, reviews the three public constants it prints, updates them in `firmware/shared/telemetry.py`, updates the window and boundary tests, then repackages and deploys the Hazard firmware. The helper connects with the packaged root, performs hostname and chain verification, and reads the verified chain without using account credentials.

[ESP-IDF certificate time checks](https://github.com/espressif/esp-idf/blob/v5.5.1/components/mbedtls/Kconfig#L605-L618) default off, so the application checks the window itself. [MicroPython 1.28](https://github.com/micropython/micropython/blob/v1.28.0/extmod/modtls_mbedtls.c#L659-L672) and [1.29](https://github.com/micropython/micropython/blob/v1.29.0/extmod/modtls_mbedtls.c#L784-L797) expose the leaf DER through `getpeercert(True)` when peer retention is enabled. [ESP-IDF defaults retention on](https://github.com/espressif/esp-idf/blob/v5.5.1/components/mbedtls/Kconfig#L212-L218). The connected firmware must actually expose it. The worker sends just the public first letter of the HTTP method to finish the handshake. No account information is written if the DER is unavailable, the pin differs, or the RTC is outside the window.

## Verify on the bench

Keep wheels clear and propulsion power isolated. Observe telemetry with a real MQ2 and DS18B20. Compare valid numbers with the local dashboard. Capture feed timestamps over at least two minutes, with no account keys or Wi-Fi credentials visible. Five valid values every fifteen seconds target 20 data points per minute. Record warming/fault transitions and missing readings. Save the board profile, MicroPython build and serial timestamps.

Record gateway step gaps and UART heartbeat spacing during successful TLS, unavailable DNS, network loss, bad credentials, a server that accepts TCP but stalls TLS, and reconnection. Check continuous local sensor updates, local AP availability, motion heartbeat timeout when UART is interrupted, absence of watchdog resets and absence of replay bursts. Test rejection with an unrelated trust anchor, an incorrect pin, and UTC clocks on either side of the certificate window. Restore accurate UTC before continuing. Record observed maxima against the project's timing limits before allowing field use.

The Hazard task only replaces a snapshot in memory. A single worker owns station association, HTTPS and exponential backoff. [ESP32 socket source for 1.28](https://github.com/micropython/micropython/blob/v1.28.0/ports/esp32/modsocket.c) and [1.29](https://github.com/micropython/micropython/blob/v1.29.0/ports/esp32/modsocket.c) release the interpreter lock around the native resolver. DNS duration is controlled by lwIP. A stalled call occupies only the one worker. After DNS resolution and a TCP connection attempt with a four-second timeout, the nonblocking stream has separate six-second budgets for the TLS handshake and the HTTP exchange. The [mbedTLS wrapper](https://github.com/micropython/micropython/blob/v1.28.0/extmod/modtls_mbedtls.c) still performs native cryptographic work under the interpreter lock. GC, crypto and shared-radio latency require physical measurement. Host tests cannot establish a worst-case control-loop time.

## Hazard 2101 stationary diagnostics

Use `adafruit_feather_esp32s3_tft.hazard.json` as the template and save private settings in ignored `config.local.json`. Set `diagnostic_confirmed: true` only after checking wiring. GPIO6 is DS18B20 DQ with 4.7kΩ pull-up to 3.3V; GPIO11/12 are RCWL TRIG/ECHO at 3.3V; MQ2 AO is GPIO5 through an equal 4.7kΩ divider, inverse scale2.0; future fan control is GPIO9. All sensors require powered supply rails and common ground. Keep `gas_powered: false`, `fan_installed: false`, `fan_powered: false` for the present USB bench setup. This mode does not allocate UART, gas ADC or fan GPIO and rejects movement commands. Production remains separately gated by hardware confirmation and gas calibration.

Independent bounded REPL tests: `temperature_test.run(8)` and `ultrasonic_test.run(12)` from the corresponding bringup modules. Gas test requires actual external regulated5V and explicit gas power confirmation; fans require installed/powered confirmation. Never energize a 5V rail from the 3.3V output. Disconnect external ESP32 VIN before laptop USB. No physical motor/fan/gas performance is established by these sensor tests.

Motion101 is the car board; Hazard2101 is the sensor board. Paths may renumber. Future `hazard_range_guarded` Motion mode requires `range_guard_confirmed: true`, Hazard-side range telemetry and source-plus-receive age≤500ms. It stops on missing, invalid, stale or close front range, uses20% manual throttle and a maximum5-second entry. No IMU/power monitor/rear sensor is available. Updating Hazard alone does not enable that mode on Motion. Keep all movement disabled during this bringup.
