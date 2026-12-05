# Final hardware bring-up implementation plan

> **For agentic workers:** Use superpowers:executing-plans for tightly coupled rover/gateway/UI changes; one fresh final review, no parallel edits to shared core.

**Goal:** Correct dual-channel firmware, isolated actuator testing and usable local controls on the identified pair.
**Architecture:** Existing MicroPython rover, encryptedESP-NOW, USBgateway and localhostpanel. Sensorbench first; explicitfan-onlybench, short standalone servo/channel tests; normalproduction gates retained.
**Tech Stack:** MicroPython1.28/1.29,stdlibPython/mpremote/pyserial,vanillaJS/Chromium.
**Spec:** docs/superpowers/specs/2026-12-04-final-bringup.md

## Constraints
- MotorA16/17/18, B8/14/15, STBYhardwired3.3V, servo35/TFTdisabled, fan9.
- No initial simultaneous actuators; no motor supply approval from duty limit; no fabricated sensor/physical results.
- Preserve USB200ms/receiverpermit250ms/manual450ms/2sWDT/reversal100ms and estop latch.
- Public/default configs false flags and sensorbench; private secrets/backups never pushed.

## Review focus
- Mixed old GPIO14standby/newBIN1 map must fail beforeGPIO.
- Inert bench touches no actuators; fan-only mode cannot arm/drive/steer or request automatic fan demand.
- Fanbench expires/off on all stop, lease, peer/channel and fault paths; normal auto fan cannot be suppressed.
- Motor A/B startup and errors clear both PWMs/directions despite hardwiredSTBY.
- Configuration/ACK success is not a physical rotation/current/voltage measurement.

### Task1: dual-channel profile and fan-only control
- [ ] RED tests for exactpins,productiongates,defaultinertness,dualchannels50Hzservo35 and fan-only bounded behavior/noarm.
- [ ] Implement profile/validators/standalonesignal support and fanbench capability, existing UIforceon/offtestlabels.
- [ ] GREEN fullPython/browser suites; freshreview/repair.
### Task2: actual board integration
- [x] Identify actualUSBserial/chip IDs and SHA-verify backups.
- [ ] Package/upload identified boards sensorbench only, mainlast/hashes; preserve sensor/cloud/radiokeys.
- [ ] Actual temperature,range,rawMQ2,ESP-NOWack/USB and localcards checks.
- [ ] After requested physical confirmations, individual fan,servo,A/B pulses; collect actual observations.
- [ ] Verify fan-onlybrowsercontrols and safety; production motion/ground test only when required physical/calibration gates actuallymet.
- [ ] Docs/results,sourcepush/CI,scopedlearn/readback and boundedconsolidation.
