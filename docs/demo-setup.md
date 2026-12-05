# Legacy UART demo setup

For the current combined rover and external USB gateway, use
[ESP-NOW demo and deployment instructions](espnow-deployment.md). Both boards
now run disabled-output ESP-NOW bench applications; the UART installation and
AP instructions below describe the preserved earlier architecture.

The configurable demo is prepared in source and packages. Real motor/servo operation is **not enabled**: both boards still have the previous communication-only bench installation, and the driver, regulated load supply, fuse and wiring checks are pending. Physical UART integration was deferred by the user. Host/simulator checks do not establish physical motor behavior.

## Software preview now

From the repository root:

```sh
python3 -m simulator.server --port 18766 --timed-demo --demo-profile
```

Open [the local simulated dashboard](http://127.0.0.1:18766). The simulator token is `demo-token`. No ESP32 is contacted. To preview the optional return in simulation, add `--allow-retreat`; this switch affects the simulator only.

## On demo day, after physical acceptance

Use the rover's **local Field console** on Hazard's protected Wi-Fi network, at its printed Dashboard address. The Vercel page continues to show cloud environmental readings; it does not send control commands.

1. Enter the local operator token and select **Connect controls**.
2. Set **Forward time (seconds)** and **Sampling time (seconds)**. Prepared defaults are **8** and **5**.
3. Optionally select **Return after sampling** only when Motion's separately approved rear-path setting enables that checkbox. Leave it off to finish stopped at the sampling location.
4. Select **Arm rover**, then **Start inspection**. Arming alone does not start movement.
5. Watch the phase and remaining time. Motion drives straight at the existing20%duty command, stops for the sampling interval, then returns for actual elapsed forward time if requested and permitted. It stops/disarms at completion.
6. Use **Emergency stop** or Escape at any point. A stop latches; clear the underlying condition, reset, and arm for a new trip. Reconnection or page reload never starts/restarts a run.

With return enabled, the normal8s/5ssequence takes about21seconds. Without return it takes about13seconds. These are timing commands, not measured distance/position. The new prepared profile permits0.1–10sforward and0.1–30ssampling; settings beyond Motion's advertised limits are rejected. Existing legacy configs and empty inspect commands retain their prior durations and5snon-sensor-guarded entry limit. Timing settings persist in that browser; tokens, arming and return selection do not persist across reloads. During an active run the displayed settings/return sequence are the values accepted by Motion, not a new tab's draft.

Sensors keep sampling throughout, including the stopped interval, and remain visible on the local dashboard. This does not add a dedicated stopped-sample log or a Motion cloud feed. Environmental cloud publishing still has its existing15scadence; a5sdwell may not line up with a cloud update. Use the live local readings for the demo.

## Firmware preparation

Both Motion board templates now contain:

```json
"demo_timing": {
  "forward_ms": 8000,
  "dwell_ms": 5000,
  "max_forward_ms": 10000,
  "max_dwell_ms": 30000
}
```

Public hardware/bench/timed-demo confirmations and reverse permission remainfalse. No pin assignments were changed. After physical acceptance, include this timing profile in the calibrated private Motion config. Routine timing changes then happen in the dashboard; they do not require editing/reuploading firmware.

Build both boards from this same source revision into new directories:

```sh
python3 tools/package_firmware.py motion /tmp/hazmat-demo-motion
python3 tools/package_firmware.py hazard /tmp/hazmat-demo-hazard
```

The new `shared/demo.py` is part of the explicit package manifest and is required by `shared/control.py`. Update the shared files on **both** boards together. Hazard also needs the updated `gateway.py` and `dashboard/` files so it can validate/display the timing capability. Old/missing/stale Motion capabilities disable the new dashboard Start action. Old Motion firmware must not be paired with a new UI that assumes it understood a timing request.

Private, ignored prepared packages are in `artifacts/configurable-demo-20261204/`. They preserve `bench_mode: communication_only`, false hardware/bench confirmations and reversefalse. They are **not newly deployed**. Keep existing board backups; back up current application/configuration again before future uploads, verify board IDs and write/readback hashes, main last. Before activating production, complete [electrical and deployment acceptance](motion-deployment.md), calibrate/install required Hazard gas/fan hardware, choose the proper Motion sensing mode, and remove the bench selector only from the accepted production configuration. Do not set confirmation flags to bypass missing hardware.

## Preserved interruption behavior

Manual drive lease500ms, valid Hazard peer timeout1000ms, queued movement-command expiry200ms, watchdog2000ms and motor reversal dead time≥100ms are unchanged. Warning/danger immediately stops entry; the hazard pause is at least5seconds and can be longer if the selected sampling interval is longer. Other faults, peer loss/restart and emergency stop disarm/abort. The operator cannot use a timing request to enable the physical rear-path permission or alter motor duty/safety thresholds.

## Verified software checks

145Python tests,6cloudAPI tests, the existing manual/hazard/emergency-stop browser suite, and the new desktop/mobile configurable-demo browser suite pass. New checks cover decimal-comma locales, fractional-second values, accepted reverse state after page reload, field locking, stale/unknown/diagnostic restrictions and simulated stop. Timing telemetry/ACK frames fit the1024byteprotocol limit. These are software checks; no new firmware upload, physical UART verification, waveform measurement or movement test was performed for this timing feature.
