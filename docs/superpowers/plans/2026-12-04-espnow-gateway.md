# ESP-NOW Operator Gateway Implementation Plan

Current assembled motor wiring supersedes the earlier shared-channel/STBY14
proposal: see [final bring-up](../../final-bringup-results.md).


> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for coupled integration; bounded isolated worker patches may be consumed by the integration owner.

**Goal:** Combined rover + encrypted radio/USB externalgateway and browsercontrols, preserving existingcloudfeedvisualization.
**Architecture:** Add new roles and compact authenticatednonce-boundRadioPeer without removinglegacyUARTapps. Roverownsallsafety/sensors/actuators. GatewayownsUSB+idle-onlyWiFi/cloud; browseronlylocalUSB.
**Tech Stack:** existingMicroPython1.28/1.29,stdlibPython,vanillaJS/WebSerial,Playwright.
**Spec:** docs/superpowers/specs/2026-12-04-espnow-gateway.md

## Global Constraints
- Boards subsequently connected; defaultbench/flagsfalse, no physicalactuation orfakehardwareclaims.
- Radio≤250bytes;USBprefixedNDJSON≤2048bytes; cryptographicpairingprivate.
- Combinedpins17/16/10/35/STBY14(TFTdisabledforservo35), sensors5/6/9/11/12;preservelegacyconfig.
- Existing500mscommandlease,1slegacyheartbeat,2sWDTand100msreversalnotrelaxed;newpathstops≤500mslogically.
- Pushnewcodexbranchonly; lateruserauthorizationcoversVercelproductiondeployment, withfirmwarebackupbeforechanges.

## Review Focus
- SpoofedMAC/unencryptedframe/replayafterreboot cannotarm/drive.
- Channelchanges/USBloss/queuedoldcommands cannotresume.
- Cloudthreadcannotreconnect/deactivateSTAandstalllocalradio.
- Missinggas/fan/sensors cannotfabricatenormal/permissions.
- BrowserqueuedACKisnotacceptedACK; stalecloudcannotarm.

### Task1: Protocol/radio/USB boundaries
- [ ] TDDcompactcodec,peer session handshake/queue,encrypted adapter/channelmanagement,USBbridgeidentity+framing+ownerlease.
- [ ] Verifytamper/replay/size/partialUSB/noise/timeout/ACKcorrelation tests.
### Task2: Combinedrover/gateway applications and packaging
- [ ] TDDcombinedpinvalidation/GPIOSTBYmode;benchinert;reusehardware/controlwithlocalrange/fanoverride/failsafes.
- [ ] GatewayUSB↔radio andcloudexternallymanagedSTA;idleWiFiandlaptopfallback.
- [ ] Addroletemplates/pairingCLI/explicitpackaging;simulateend-to-endandpreservelegacytests.
### Task3: VercelWebSerialoperatorpanel
- [ ] TDDbrowsertransport/controllerkeyboard/ACK/focusloss/unplug/offlinecloud;nativecompatibilitymessages;timingandmanualcontrols.
- [ ] Integrateallowlistedassets;inspectdesktop/mobile;existingcloudtests.
### Task4: Review, docs and authorizedpush
- [ ] Fullsuitesandindependentfinalreview;oneRED→GREENrepairpass.
- [ ] README/architecture/wiring/acceptance/pendinghardware docs,privatebackupmanifestverification.
- [ ] Scopedlearn/readback,boundedconsolidation;commit/pushnewbranchandverifyremote/CI. No main merge; later request authorizes Vercel deployment.
