# radio-serial-control

Fly an FPV drone's sticks from a Mac, through the pilot's own radio, with the pilot able to
take over at any moment.

```
Mac (Python) --USB serial--> n3ctl.lua on the radio --> GV1-GV4 --> Replace mixes --> ELRS --> drone
             <--telemetry--- (Ptch, Roll, Yaw, RxBt, RQly, about 20 Hz)
```

The Mac only flies while the pilot holds a switch (SD down) and fresh commands arrive. Arming,
flight mode and turtle stay on the radio. If the Mac goes silent, the cable comes out, or the
script stops, the radio gives the sticks back within about 0.25 s and vibrates/beeps while the
pilot is still asking for the Mac.

Built for a RadioMaster Pocket on EdgeTX 2.10.6 (B&W screen, internal ELRS) and a BETAFPV
Meteor75 Pro on Betaflight 4.5.1. Part of the `dji-n3-live` project (vision-controlled indoor flight).

**Status 13 Dec 2026:** link, all four axes, the hold switch and the failsafes tested on the
radio with the drone off. Not yet flown.

## Use

No dependencies beyond Python 3.9+ on macOS.

```sh
python3 -m radio_serial_control listen 30        # telemetry and script timing
python3 -m radio_serial_control wave roll 20     # props off! moves CH1 slowly while SD is down
python3 -m radio_serial_control failsafe         # roll sine that survives cable pulls, logs events
pip install -e .                                 # optional: adds the `n3radio` command
```

From code:

```python
from radio_serial_control import Radio

with Radio() as radio:                 # finds /dev/cu.usbmodem*, or Radio("/dev/cu....")
    while flying:
        radio.send(roll=r, pitch=p, thr=t, yaw=y)   # -1000..1000, about 50 Hz
        radio.poll(0.02)
        att = radio.telemetry          # dict: ptch, roll, yaw (rad), rxbt, rqly, age_ms ...
```

Stop calling `send()` and the radio takes the sticks back. Roll/pitch/yaw are scaled to
at most 50 % of stick (about 10° of tilt) and throttle to -100..+10 % in the radio script (`LIM`, `THR_LO`, `THR_HI`; raised 13 Dec from 25 % and 0 % for the first hover).

Tests: `lua tests/test_n3ctl.lua` (the radio script against stand-ins for EdgeTX) and
`python3 -m unittest discover tests`.

## Protocol

- Mac -> radio: `S,<seq>,<roll>,<pitch>,<thr>,<yaw>\n`, values -1000..1000. Only the newest
  line per script run is used.
- Radio -> Mac: `T,<t10ms>,<seq>,<age10ms>,<gap10ms>,<ptch>,<roll>,<yaw>,<rxbt>,<rqly>,<rxBytes>,<good>,<bad>\n`.
  `seq` echoes the last accepted command, so the Mac can time the round trip.

## Files

- `radio/n3ctl.lua`: EdgeTX telemetry script. On the radio at `/SCRIPTS/TELEMETRY/n3ctl.lua`.
- `radio/models/model06-n3ctl.yml`: model N3 CTL as it is on the radio (`/MODELS/model06.yml`,
  EdgeTX 2.10.6 format, with the alarm). It is a copy of the pilot's own model plus the parts below.
- `radio/make_model.py`: builds the same N3 CTL logic from another EdgeTX 2.10 model file
  (`make_model.py <your model.yml> <out.yml>`). Your own model files stay out of this repo.
- `radio_serial_control/`: Python package (`link.py`: port and protocol; `cli.py`: test modes).
- `tests/`: Lua and Python tests.
- `tools/voiced_telem.sh`, `tools/analyse_telem.py`: hands-on telemetry run with spoken (Turkish)
  cues so nobody needs a watch, and its summary.

## The radio and drone

- RadioMaster Pocket, **EdgeTX 2.10.6** (official, flashed 13 Dec 2026), internal ELRS. Model POCKET: AETR, CH5-CH9 = SA, SB, SC, SD, SE.
  It already has sensors Ptch, Roll, Yaw, RxBt, FM, so Betaflight telemetry arrives.
- Betaflight 4.5.1 (from a CLI backup of 23 Feb 2026):
  arm on CH5 (SA) high; Angle or Horizon on CH6 (SB); turtle on CH7 (SC) high; beeper on CH8 (SD) high. No baro.

## Firmware: why it had to be updated

The radio came with RadioMaster's factory build "RS Factory 1fdb58ba" (EdgeTX dev code of
26 Jul 2023; `radio.yml` said 2.10.0, which misled us). In that code `serialRead()` always
returns an empty string when the firmware has the CLI built in (EdgeTX issue #4605, fixed by
#4644 in Feb 2024, first release 2.10.0). Symptom: script telemetry reached the Mac, the
script received 0 bytes, the CLI on the same port worked. After flashing 2.10.6 it works.
The factory file is still on the SD card (`FIRMWARE/POCKET-V2.9.0-PROD-2023.7.27-C.bin`),
and the whole card was backed up first (kept outside this repo, in `dji-n3-live/private/`).

## Link measurements (EdgeTX 2.10.6, drone off, 13 Dec 2026)

- Commands at 50 Hz: 200 of 200 script runs got a valid command, 0 bad lines.
- Command -> radio -> back: median 20 ms, p95 30 ms, max 42 ms (n = 200).
- Script runs every 50 ms; no gap over 90 ms in several minutes of runs.
- Telemetry to the Mac at 20-40 lines/s.

## Channel tests (drone off, channel monitor, 13 Dec 2026)

- Roll, 30 s: CH1 follows the Mac only with SD **down**; SD up gives the stick back at once;
  when the Mac stops sending with SD down, CH1 returns to the stick by itself. 600/600 commands
  received, round trip median 23 ms, max 52 ms. (**measured**, seen on the radio)
- Pitch, throttle, yaw, 20 s each, SD down: CH2, CH3, CH4 each moved alone; throttle stayed
  between -100 % and 0 %; CH5-CH8 never changed. (**seen on the radio**)
- Failsafe, one run (11:58-11:59), SD held down, roll moving:
  - Cable pulled at 10.9 s: CH1 back to the stick, alarm (haptic + Wrn1 every 1 s) on.
    Plugged back in at 17.3 s: alarm off, Mac back in control.
  - ELRS tool opened at 26.1 s (script unloaded, telemetry stopped): alarm on.
    Closed at 34.2 s: script reloaded, commands accepted at once, alarm off.
  - SD down with no Mac sending: alarm on.
  (Mac timeline **measured**; channels and alarm **seen on the radio**.)
- Drone-on, props-off check in Betaflight was skipped on purpose (13 Dec 2026).

## Telemetry over ELRS (drone on, props off, 13 Dec 2026)

`telem` mode, Mac listening only. Attitude is what the state estimator needs.

| ELRS setting | Attitude updates while moving | Arm switch -> flight mode in telemetry |
|---|---|---|
| 50 Hz, telem ratio Std (as found) | every **4.5 s** (battery, current too) | 2.0 s (disarm about 5 s) |
| **250 Hz, telem ratio 1:2, 25 mW** (now) | **8.4/s**, median 96 ms apart, max 160 ms | about 60 ms (disarm about 100 ms) |

(**measured**; times have +-50 ms resolution because the script runs every 50 ms.)
At 250 Hz 1:2 attitude arrives at about 10 Hz, Betaflight's own limit, so faster ELRS rates
would not help telemetry. Model Match is off. Flight mode text from Betaflight: `STAB` = Angle,
`HOR` = Horizon, `*` = disarmed. Battery, current and mAh update every 1-2 s.

## Why GVARs and not a mix script

Read in the EdgeTX 2.10.0 source:
- **The stock Pocket firmware has no Lua mix scripts**, in 2.10.0 or in any later version up to
  2.12.6 (`LUA_MIXER` is off by default and only some radios, such as the MT12, turn it on).
- Telemetry scripts do run. Their `background` runs every 50 ms while their screen is not shown,
  and `run` runs instead while it is. `n3ctl.lua` does the same work in both.
- `model.setGlobalVariable` marks the model as changed. The model is saved to the SD card only
  after GVARs stop changing for a while, so nothing is written during control.
- A GVAR as a mix source: 1024 = full stick. Logical switch values for a GVAR source are raw.

Other facts from the 2.10.0 source:
- USB-VCP can be set to LUA; the USB driver feeds `serialRead`. Receive buffer 256 bytes.
- A crashed script leaves its GVARs where they were. Opening a tool script (for example the
  ELRS menu) unloads it, with the same effect.
- Logical switch `|d|>=x` stays true for 100 ms after each change. Logical switches are
  evaluated every 10 ms.

## Model N3 CTL (copy of POCKET plus these)

1. GV5 is a heartbeat: it steps by 100 on every script run while commands are fresher than
   150 ms. L1 = `|d|>=x` on GV5, 50. L1 goes false about 100 ms after GV5 stops, for any of
   three reasons: the Mac goes silent, the script crashes, or the script is unloaded.
2. L2 = L1 AND SD down.
3. CH1-CH4 each have a second mix line: source GV1-GV4, multiplex **Replace**, switch L2.
   Without L2 the sticks fly as normal.
4. In the script: `LIM` = max roll/pitch/yaw (50 %), `THR_LO`..`THR_HI` = throttle range the
   Mac may use (-100..+10 %, so at most a little above mid-stick). Edit the file to change them.
5. **CH8 is gone**, so SD only means "Mac flies". The beeper has no switch in this model.
6. CH5 (arm) and CH7 (turtle) are never touched. The startup switch warning wants SD up.
7. L3 = SD down AND NOT L1. While on, SF1 vibrates and SF2 plays Wrn1 every second:
   the pilot asked for the Mac but it is not in control.
8. Screen 1 shows the link state, the values and the script's run gap. The old values screen is screen 2.

Possible problem: if Lua sometimes runs later than 100 ms, L1 flickers and the sticks get
control back for a moment. `listen` counts gaps over 90 ms. If they happen, add a
Delay Down on the Replace mix lines.

## Setup on the radio

1. Restart the radio so it reads the new model. MDL select: **N3 CTL**. It is bound to the same
   ELRS module, so the drone answers it like POCKET (unless ELRS Model Match is on).
2. SYS > Hardware > USB-VCP: **LUA**. This is a radio-wide setting; it only changes what the
   USB serial port is for (CLI goes away). USB Storage still works.
3. Plug in, choose USB Serial (VCP).

## Tests, in order, drone off

1. `python3 -m radio_serial_control listen 30`: telemetry arrives at about 20 lines/s; check the gap numbers.
2. `python3 -m radio_serial_control wave roll 20`, SD down: the channel monitor shows CH1 moving.
   SD up: the stick comes back. Ctrl-C: the stick comes back within about 0.25 s.
   **Check which way SD has to go.** If CH1 follows the Mac with SD up, change L2 to SD0.
3. Same for pitch, thr, yaw. Then `failsafe`: pull the cable mid-wave; open the ELRS tool mid-wave.
4. Drone on, props off, Betaflight Receiver tab: same checks.
