# ALTO mission simulator: safety rules

`alto_mission_sim.html` loads an ALTO mission file, simulates what the float would do, and checks the settings against the rules below. The Python tool `python/alto_mission_sim.py` applies the same rules from the command line, apart from the factory-set edit check, which only the page can make because it knows what you changed.

The rules come from three sources:
- the ALAMO/S2-H User's Manual v3.6 (**manual**);
- the ALAMO/ALTO Deployment & Piloting Guide v2.0 (**guide**);
- the ALAMO/ALTO Piloting Manual v0.7 (**piloting manual**).

Rules marked **judgment** use a threshold chosen for this tool, not a number from those documents.

## The float: ALTO

This version is for the ALTO only. Its limits are fixed in one block, `const FLOAT` in the page and `FLOAT` in `python/alto_mission_sim.py`:

| Value | ALTO | Used for |
|---|---|---|
| Rated depth | 2000 dbar | The limit for park, profile, diagnostic and trigger depths. |
| Deepest allowed MDS | 2100 dbar | The limit for MDS. The ALTO may set MDS to 2100 dbar. |
| Default APM | 2400 s | The ascent pump warning (the manual's S2-H default, which ALTO missions use). |
| Recommended APS | 100 s | The APS warning for profiles near the rated depth (guide). |

**Making a version for another float type** (for example ALAMO, rated 1200 dbar, APM 1020 s, APS 40 s):
1. Copy `alto_mission_sim.html` to `<float>_mission_sim.html`, and `python/alto_mission_sim.py` to `python/<float>_mission_sim.py`.
2. Change the `FLOAT` block in each. Change the page title and heading, and the `STORE` key (it keeps each page's saved state separate).
3. Copy this README and `python/alto_pressure_test.py`, and point the test at the new module. Change the depth cases to the new rated depth.
4. `python/make_bounds.py` updates the alamo-cmd bounds in every `*_mission_sim.html`. `mission_params.py`, `mission_sampling.py`, `mission_bounds.py` and `baseline_json.py` are shared by all versions.

## How problems are shown

| Level | Where it appears | Meaning |
|---|---|---|
| **Alarm** | Red banner pinned to the top of the page. The offending inputs are outlined in red. | The float is likely to be lost or damaged, or to stop sending data. Fix these before deploying. |
| **Warning** | ⚠ list under the mission summary. | Something is odd, against the manual, or not doing what it looks like. Check it. |
| **alamo-cmd note** | ℹ in grey at the end of the warnings list. | A value alamo-cmd accepts but hasn't sent before, and bench-only commands. See [alamo-cmd bounds](#alamo-cmd-bounds). |
| **Cycle note** | Notes column of the cycle-by-cycle timeline. | What happened to the float in a particular simulated dive. |

## Settings the rules use

Besides the mission file, some rules depend on these page settings (Python flags in brackets).

| Setting | Default | Used for |
|---|---|---|
| Water depth at the site (`--water-depth`) | blank (unknown) | Seabed checks. These are skipped when it's blank. |
| Descent speed (`--descent-cms`) | 10 cm/s | Descent-timing checks. |
| CTD (`--sensor`) | RBR | RBR sampling-period checks. |

When the mission doesn't set a parameter, the rules use the manual's default. For example: MDS 2000, DTD 300, ASD 2, APS 10, ARR 10, MTD 10, SET 15, SGT 15.

## Alarms

### 1. MDS is not deeper than the park or profile depth
- **Trigger:** in any phase, `DTD ≥ MDS`, or `PFM = 1` and `PFD ≥ MDS`.
- **What happens:** the float checks MDS during the descent. Once it is deeper than MDS it aborts straight to ascent, so it never parks, and every cycle in that phase bails out. A fall to a PFD at or below MDS aborts the same way.
- **Source:** guide ("DTD should always be less than MDS").

### 2. Deeper than the float is rated for
Fires on any of:
- `MDS` deeper than the deepest allowed MDS;
- any `DTD` deeper than the rated depth;
- any `PFD` with `PFM = 1` deeper than the rated depth;
- `DDP` deeper than the rated depth, unless the diagnostic dive is skipped (`DDB 1`);
- `MTD` deeper than the rated depth.

**Source:** guide. MDS is the safety limit that keeps the float above its rated depth: 2000 dbar for an ALTO.

### 3. The surface stay ends before Iridium starts
- **Trigger:** `SST > 0` and `SST < SSP + air assist + SGT×60 + SPT`. Air assist is `SAO` when `SAM = 1`.
- **What happens:** the surface sequence runs SSP, then air assist, GPS, surface CTD samples, and only then Iridium. If each step runs to its timeout, SST ends the surface stay before anything is sent.

### 4. ASD is too shallow
- **Trigger:** `ASD < 1` dbar.
- **What happens:** the pressure reading may never get under the threshold, so the float never enters the Surface state. It gets no GPS fix and sends no data.
- **Source:** manual: "the granularity of the depth threshold can cause conditions where the sensor readings prevent transition to the surface state".

### 5. The start trigger is not shallower than MDS
- **Trigger:** `MTD ≥ MDS`.
- **What happens:** after the self-test the float sinks and waits until it is deeper than MTD. It would have to sink past its bailout depth before the mission starts, or never get there and wait for MTS.
- **Note:** this assumes MDS isn't checked before the mission starts. The manual doesn't say.

### 6. The rise rate is too low
- **Trigger:** `ARR < 1` cm/s.
- **What happens:** the float only pumps again when it rises slower than ARR. With ARR near 0 it never tops up its buoyancy, so it can stall at depth.
- **Source:** manual range for ARR is 1 to 20.

### 7. Iridium is off
- **Trigger:** `SET = 0`.
- **What happens:** the manual says SET 0 means no satellite. The float never sends data and can't receive a remote command, including one to fix this setting.

### 8. The first ascent pump is too short
- **Trigger:** `APS ≤ 10` s, and the deepest park or profile depth in the phases the float goes through (MPS, then each phase's MNS) is 1000 dbar or deeper. This includes phases a long park keeps out of the simulated days.
- **Source:** guide: APS 10 "is insufficient to bring the float back to the surface from depths of 1000 meters or more". MRV recommends APS 100 for an ALTO near 2000 m.

### 9. ASD is not shallower than the park depth
- **Trigger:** `ASD ≥` the shallowest `DTD` of any phase.
- **What happens:** the float enters the Surface state while still under water, and tries GPS and Iridium there. It gets no fix, sends no data and receives no commands.

### 10. The ice threshold is above 0 °C
- **Trigger:** `ICM` on and `ICT > 0`. ICT is stored as °C × 100.
- **What happens:** the float declares ice whenever the near-surface water is at or below ICT, and stays under. Above 0 °C that is most of the ocean. It may not surface until the urgency rule allows it, after ILT days without sending (180 by default).

### 11. Commands the float won't take as meant
- **Trigger:** any line of a mission command file without exactly the arguments alamo-cmd's table gives for that command, or with a value that isn't a number in the form alamo-cmd expects. For example:
  - `DST 750` (phase settings take the phase first: `DST 0 750`);
  - `MDS 0 2100` (mission-wide settings take the value alone: `MDS 2100`);
  - `CPB 2310` (CTD-table settings take the period first: `CPB 1 2310`);
  - `MDS 2l00` (a letter in the number), `CPB 1 nan`, or `ARR 0.5` where alamo-cmd takes a whole number.
- **What happens:** the line isn't a valid v10.x command, so the float rejects it or reads it wrongly, and keeps whatever value it had before. Older firmware (User Manual v2.2) had no phase argument, which is where the wrong-count forms come from. The simulation **ignores** these lines, so the plot shows the mission without them.
- **Source:** alamo-cmd's argument forms, from the Deployment and Piloting Guide.
- **Note:** two old ALTO ice-algorithm test missions give `IST 0.20` and `IST 0.00`. IST is in 0.01 PSU, so alamo-cmd takes a whole number. These now raise this alarm.

### 12. The ascent pump can't bring the float up
- **Trigger:** `APM = 0`, `APM < APS`, or `APN = 0`.
- **What happens:** during the ascent the float pumps for APS, then in APN-on / APF-off cycles whenever it rises slower than ARR, until it reaches ASD or the pump has run for APM in total. With APM 0 the pump can't run. With APM shorter than APS it stops before the first pump is done. With APN 0 there are no top-ups after the first pump, so the float can stall on the way up.
- **Source:** manual v3.6, Determining Surface Conditions and the APM command ("should not be modified in normal operation").

Alarms 13 to 18 came from a check of the checker against the manual v3.6 (2026-12-30).

### 13. MIC 99 comes after other settings
- **Trigger:** a `MIC 99` line after any other command in the file.
- **What happens:** MIC 99 sets every parameter to its default and stores that. Every setting above it is lost, so the float runs a mission you didn't write.
- **Source:** manual, MIC.

### 14. Commands that stop or disable the float
- **Trigger:** `MIS 0` (halt), `PWR 2` (low power state), `PUD 1` (oil pump off) or `EET` (EEPROM test) anywhere in the file.
- **What happens:** the float stops running missions, sleeps until a magnet swipe, can't rise, or has its stored data corrupted. None of these can be undone at sea.
- **Source:** manual, MIS, PWR, PUD and EET. Other console commands still get only the grey "fine on the bench" note.

### 15. The start depth check is off
- **Trigger:** `MTC 0`.
- **What happens:** the float doesn't check for the start depth MTD. After deployment it waits for the startup timeout MTS (often 180 days) with no MDS bailout.
- **Source:** manual, Figure 2 and MTC.

### 16. The start stage can take the float past MDS
- **Trigger:** in any phase, `min(DSD, descent speed × DST)` is at or below MDS, or deeper than the rated depth.
- **What happens:** in the start stage the oil valve is open until the float is deeper than DSD or DST runs out, and MDS is only checked after the fall stage. So the float can sink past MDS, and past its rated depth, unchecked.
- **Source:** manual, Descend state and MDS ("the maximum depth is checked after the fall stage").

### 17. The park can't end
- **Trigger:** a `PTH` that isn't 0 but has none of the hour bits 0 to 23 set (for example `PTH 2 16777216`); or a `PTD` more than a year after the start.
- **What happens:** a PTH other than 0 replaces PTO, and no hour ever matches. PTD overrides PTH and PTO, so the float stays parked until that date. A year is a **judgment** threshold.
- **Source:** manual, PTH and PTD.

### 18. The ice surface check can never pass
- **Trigger:** `ICM` on, the salinity bit set in `ISM` (0x02), and `IST ≤ 0`.
- **What happens:** the float decides it is at the surface only if the salinity it measures is below IST. Nothing is below 0, so every surfacing looks like ice and the float stays under.
- **Source:** manual, Determining Surface Conditions, ISM and IST.

**Every phase in the file.** The depth alarms (1, 2, 9, 16, 17) check every phase the file sets anything for, not only phases with an `MNM` line. So a remote update such as `DTD 1 2500` on its own is checked. A file with no `MNM` lines isn't simulated, but its alarms still run. For a partial file, settings it leaves out are taken at the manual's defaults, which may not be what the float has.

**Season-first ice commands.** `ICD`, `ICR`, `ICA`, `ICB`, `ISS`, `ILT`, `IMT`, `IUE`, `ICO` and `ICG` take the season first (0 summer, 1 winter): `ILT 1 150`. The ice checks look at each season.

## Warnings

### Depths and MDS
| Rule | Trigger | Why |
|---|---|---|
| Park or profile deeper than MDS | `DTD` or `PFD` > `MDS` | Also raises alarm 1 or 2. Listed so each setting is named. |
| Diagnostic dive deeper than MDS | `DDP > MDS` | The diagnostic dive would pass the bailout depth. |
| DTD close to MDS (**judgment**: 100 dbar) | `MDS − DTD < 100` | An overshoot during the DCT calibration wait can reach MDS and abort the dive. Guide: the default DCT "may be too long for situations where DTD is close to MDS". |
| Deep start trigger (**judgment**: 100 dbar) | `100 < MTD < MDS` | The float sinks this deep on its own before the mission starts. The default is 10. |
| Seabed (only with a water depth set) | any `DTD`, `PFD` (PFM 1), `DDP` (DDB 0) or `MTD` ≥ water depth | The float would land on the bottom, where it can stick in mud or snag. The manual notes that seeks won't adjust DFT on the bottom. |

### Ascent and surface
| Rule | Trigger | Why |
|---|---|---|
| Deep ASD (**judgment**: 10 dbar) | `ASD > 10` | The Surface state starts well under water. The float relies on SSP and air assist to reach the surface, and the top of the profile isn't recorded the usual way. |
| APS below recommendation | `10 < APS < 100`, with profiles from 80 % of the rated depth or deeper | Guide recommendation. |
| APM changed from the default | `APM` set and not 2400 | Manual: APM "should not be modified in normal operation". Higher can run the oil pump dry. Lower can run out of pump time before the surface. |
| Short Iridium window (**judgment**: 5 min) | `0 < SET < 5` | Shorter than any SET sent to a float before (5–120 min in alamo-cmd's uploads). Likely too short to send a profile. |
| No GPS | `SGT = 0` | No positions. |
| Beacon mode | `SBM = 1` | Per the manual, the float stays at the surface sending GPS until a remote command ends it. This is not simulated. |

### Mission phases
| Rule | Trigger | Why |
|---|---|---|
| Phase never loaded | `MNM = 0` for a phase | Per the manual, when a phase with MNM 0 is due, an error is logged and the current phase keeps running. |
| Phase never runs | the MPS → MNS chain never reaches a phase | The phase's settings are unused. Check MNS. |
| Start phase missing | `MPS` names a phase with no settings | The simulation starts in the first defined phase. |
| No MNM at all | the mission has no MNM settings | There are no dive cycles. |
| No contact for over 30 days (**judgment**) | a simulated cycle longer than 30 days | The float only hears remote commands at the surface, so a mistake can't be fixed for that long. |
| Cycle takes no time | a simulated cycle shorter than 1 s | Timeouts and speeds are all zero. The simulation stops. |

### Descent
| Rule | Trigger | Why |
|---|---|---|
| DSD deeper than DTD | `DSD > DTD` | The start stage always waits the full DST. |
| Descent too slow for the timeouts | at the descent speed, `DTD / speed` > start stage + `DFT` + `DCT` + seeks × `DSW` | The float only reaches park depth during the park state. |

### Park and profile
| Rule | Trigger | Why |
|---|---|---|
| PTH overrides PTO | `PTH` and `PTO` both set | PTO is ignored. |
| PTD set | `PTD` has a date | It ends the next park only and then resets, overriding PTH and PTO. If it is before the simulation start, it is never used. |
| No park samples | `PSI` (ms) longer than `PTO` (s), in a phase that runs where PTO ends the park (PTH 0, PTO > 0) | The float takes no pressure samples while parked. |
| Seeks back to back | `PSM = 1` and `PSW ≥ PST` | Park seeks run continuously, so the float never just drifts. |
| Park longer than PTO | the last park seek's PSW wait runs past PTO | The manual: PTO and PTH don't cut the PSW wait short. |
| No fall | `PFM = 1` and `PFD ≤ DTD` | There is nothing to fall to. |
| PFD ignored | `PFM = 0` and `PFD > DTD` | The profile starts from park depth. |
| PFV overrides PFD | `PFM = 1`, `PFV > 0` and `PFD > DTD` | The fall time is fixed, so the profile may not start at PFD. |

### Sampling and timing
| Rule | Trigger | Why |
|---|---|---|
| Not a multiple of the sample interval | `DSW`, `DDT`, `DFT`, `DST`, `DCT` vs `DSI`; `APN`, `APF`, `ADT` vs `ASI`; `PDT` vs `PSI` | The manual: stage timeouts "must be an interval of the sampling time for that state". |
| Outside the manual's range | a parameter that alamo-cmd's table doesn't cover but the v3.6 manual gives a range for | The float may refuse the value or behave in ways the manual doesn't cover. Where alamo-cmd has bounds, those are used instead (see below). |
| RBR fast sampling | a CTD period under 1000 ms other than 500, 333, 250, 200, 167 or 83 ms | The manual allows only these periods for RBR sampling faster than 1 Hz. |
| Raw samples lost | `CRS > 0` with `CST = 2` | Raw samples from CRD are only returned in bin-average mode. |
| Too much motion data | `MAT a b` with `a × b > 300` s | The float stores only about 5 minutes. The rest is dropped. |

### Start-up
| Rule | Trigger | Why |
|---|---|---|
| Short MTS | `0 < MTS < 86400` s | Left powered on the bench, the float starts the diagnostic dive and the mission by itself after MTS. |

### Ice avoidance
| Rule | Trigger | Why |
|---|---|---|
| Ice mode on | `ICM` on | It is not simulated. The guide warns it "should not be used without first consulting MRV". With ice found, the float can stay under for up to ILT days. |
| Hold depth too shallow | `ICD ≤ ICX` | The manual: ICD must be greater than ICX. |
| Hold timeout too short | `ICR` (minutes) shorter than the time to sink to ICD at the descent speed | The manual: ICR must give the float time to reach its hold pressure. |

### Novice mistakes
| Rule | Trigger | Why |
|---|---|---|
| Very short park | `0 < PTO ≤ 3600` s in a phase without PTH | PTO is in seconds. `PTO 2 10` parks for 10 s, not 10 days, and the float profiles nonstop. |
| Park samples under a minute | `0 < PSI < 60000` | PSI is in milliseconds: `PSI 7200` samples every 7.2 s, not every 2 h. |
| PTH looks like an hour | `0 < PTH < 24` | PTH is a bit mask of UTC hours: `PTH 2 12` profiles at 02:00 and 03:00. For 12:00 alone use 4096. |
| Ice threshold looks like °C | `ICM` on and `ICT` between -10 and 10, not 0 | ICT is in 0.01 °C: `ICT -2` is -0.02 °C. For -2 °C write -200. |
| CTD profile off | `CPS 0` | The float sends no profile data. |
| No MIC 99 | a command file without `MIC 99` | Settings the file leaves out keep the float's old values, not the defaults. |
| Setting given twice | the same command (and phase) on two lines | The float uses the last one. Common when a line is added at the bottom instead of edited. |

A command with its phase stuck on, such as `DTD2 1500` for `DTD 2 1500`, is part of alarm 11: the float rejects it, so the change is lost. Lower-case commands (`mds 2100`) are fine: the float takes either case.

### Factory-set parameters (page only)
You get a warning if you change any of these. The piloting manual marks them "Factory-set – do not use":

`ACL AHD AHR APF APM ARC ASN CTF CTI CTL CTP CTU DCF DCP DCR DCX DDC DDF DDP DDS DNS DPD DPT DRA DUC DUT DVD DVT DVW MDS MSN MTC MTT PBH PBL PFC PFR PNS PSV PSW PVH PVL SAM SAN SAO SAP SAX SDC SFN SPT XAS`

MDS is on this list, so changing it raises this warning as well as any alarm that applies.

## alamo-cmd bounds

The simulator checks every line of the mission against the bounds that **alamo-cmd** uses: the WHOI tool that sends ALAMO/ALTO mission commands to floats over Iridium. The page checks the mission as it would be saved, with your edits. The checks follow alamo-cmd's `CheckCommand()` in `src/CmdDefs.cpp` line for line, and its messages are prefixed `alamo-cmd:`.

alamo-cmd's table (`src/CmdTable.cpp`, 248 commands) gives each argument two ranges:

- **Valid range:** the range documented in the ALAMO/ALTO Deployment and Piloting Guide v1.0. Where User Manual v2.2 or Ice Algorithm v2.3 allow more for a single-value command, the table uses the wider range. Examples: `DTD` 0–3000 dbar, `MDS` 0–3000, `MTD` 0–2100, `ARR` 1–100 cm/s.
- **Range used before:** the values sent in past uploads, 2015–2026. Example: `DFT` 0–870 s.

| Level | Trigger | Example |
|---|---|---|
| Warning | Command not in alamo-cmd's table | `"DMON" is not a known command` |
| **Alarm** (11 above) | Wrong number of arguments | `"DST 750": DST takes 2 argument(s) (phase, value), not 1` |
| **Alarm** (11 above) | Not a valid integer or number. A bitmask may also be bare hex, but not `0x…`. | `"MDS 2l00": MDS value (dbar) "2l00" is not a valid integer` |
| Warning | Enumeration value not allowed | `PFM2 mode 2 is not one of 0 (off), 1 (on)` |
| Warning | Outside the valid range | `DTD2 value (dbar) 3100 is outside the valid range 0 to 3000 (…Guide v1.0)` |
| Note | Outside the range used before | `DFT0 value (seconds) 900 is outside the range used before, 0 to 870 (uploads 2015-2026, n=1056)` |
| Note | Console commands, and `XFS` | `console commands, which alamo-cmd won't send over Iridium (fine on the bench): PNC, PXC` |

Two places where the simulator differs from alamo-cmd, both because a mission file is loaded on the bench rather than sent over Iridium:

- **Console commands** (`PNC`, `PXC`, …) get one note. alamo-cmd gives a warning for each.
- **`XFS`** (the float's file-system command, used in bench missions) isn't in alamo-cmd's table. The simulator lists it in that same note instead of warning that it is unknown.

These checks need a mission **command file** (`CODE [phase] value` per line), which is what alamo-cmd reads. A baseline JSON or MIC 0 log stores values in display units (for example ICT `-1.65` rather than `-165`), so for those the Python report says "not checked".

Where alamo-cmd has bounds for a parameter, they replace the v3.6 manual's range check, so the two never give conflicting warnings. For example, the manual's ARR range is 1–20 but alamo-cmd's is 1–100. The safety alarms are separate and still apply: ARR below 1, for example, is still an alarm.

The page holds a copy of alamo-cmd's table (`const CMDB`, between the `alamo-cmd bounds` markers). So does `python/mission_bounds.py` for the Python tool. After alamo-cmd's table changes, run this to copy it into both:

```powershell
python python\make_bounds.py ..\alamo-cmd\src\CmdTable.cpp
```

With no argument it looks for `alamo-cmd` beside this repository's folder.

## Failure testing

`failure_testing.pdf` is the record of a test of the error catcher against 105 risky ALTO missions. Fifteen more cases (K1 to K15) were added on 2026-12-30 for alarms 13 to 18 and the parser fixes, including a control mission that must raise none of them; the page and the Python tool each catch all 120, but the PDF still shows the first 105. Each was a base ALTO Argo mission with a few lines changed, covering depth, ascent, surface and communications, park, mission flow, command format, combinations, and 35 bad ideas a novice pilot might try, plus two control missions that must raise no alarm. Each case says which level it must raise (alarm, warning or note) and the text that must appear; an alarm that only came out as a warning counted as missed. The page and the Python tool each caught all 105. A random-value test (below) then ran 500 random missions through both; the report for both tests is in `failure_testing.pdf`.

**Running it again:**

```powershell
python python\alto_pressure_test.py --mission path\to\base_mission.txt
```

The cases are written for an ALTO Argo mission command file with MDS 2100, three phases parking at 500 and 1000 dbar, and APS 80; the exact settings are listed at the top of `alto_pressure_test.py`. With a different base mission some cases may not test what they say.

This runs the Python checks and writes `python/failure_testing.html`; print that to PDF (landscape) to update `failure_testing.pdf`. It also writes `python/alto_pressure_test_cases.json`, the same mission texts for the page.

**Page test.** Serve this folder (for example `python -m http.server`) and open `alto_mission_sim.html` from it. In the browser console, run each case through `load(text, id)`, then read `#alarmbody` and `#warns`. Save the results as `{id: {alarms, warns, notes, error}}` and merge them into the report:

```powershell
python python\alto_pressure_test.py --mission path\to\base_mission.txt --page page_results.json
```

### Random-value test

`python/alto_random_test.py` makes random missions: the base mission with 1 to 4 settings changed to values anywhere in alamo-cmd's range, right at an alarm's threshold, at a park or profile depth, or (about 1 in 10) unreadable, such as `2l00`. For each one it works out on its own, from the alarm rules above, which red alarms the mission must raise, and checks that the simulator raises them all, doesn't crash or hang, and never lets the simulated float past 2100 dbar without an alarm. The same `--seed` gives the same missions.

```powershell
python python\alto_random_test.py --mission path\to\base_mission.txt --n 500
```

It writes `python/random_testing.html` and `python/alto_random_test_cases.json`. **Page test:** serve this folder, open `alto_mission_sim.html` from it, and in the browser console run each case through the page's edit handler, then save `{id: {alarms: [titles], saved: buildFile()}}` and merge it with `--page`:

```js
const J = await fetch("python/alto_random_test_cases.json").then(r => r.json()), out = {};
document.getElementById("days").value = 200;
for (const c of J.cases) {
  load(J.base, "base");
  for (const [k, v] of Object.entries(c.edits)) onEdit(k, v);
  rerun();
  out[c.id] = {alarms: [...document.querySelectorAll("#alarmbody .one h2")].map(h => h.textContent.replace(/^\u26a0\s*/, "")), saved: buildFile()};
}
```

The check of the saved file reruns the Python checks on the mission file the page would save, so it also tests that saving keeps every change.

`failure_testing.pdf` holds both reports: the 105 fixed cases first, then the random-value test.

## Cycle notes (from the simulation)

- **Bailout at MDS:** DTD, or the fall to PFD, went past MDS, and the float turned to ascent there.
- **PFD not reached within PFT:** the profile starts from where the fall timed out.
- **Still sinking at the end of the descent:** the descent speed is too slow for the descent timeouts.
- **Surface stay cut off by SST.**

## What isn't checked

- **Battery use and float lifetime:** a mission that drains the battery early isn't flagged.
- **Buoyancy, currents and real ascent behaviour:** the simulator is a kinematic model. The float sinks at the descent speed you set and rises at ARR.
- **Ice avoidance, beacon mode, failed GPS or Iridium:** these are not simulated. Some are flagged, as above.
- **Open questions from the check against the manual (2026-12-30), not alarmed until confirmed with MRV:** whether the fall to PFD stops at MDS (alarm 1 assumes it does), especially when PFV overrides PFD; ICT scaling (the manual says ÷1000 on p.40 and ÷100 on p.67; the checker uses ÷100); whether settings persist after a reset at sea without `MIC 1`; how much `SAM 0` affects GPS and Iridium on an ALTO; `ARR` 21 to 100 (manual range 1 to 20, alamo-cmd takes up to 100); `APM` above 2400 s (the manual says it could run the oil pump dry); a long `MTT` or `DSI`, which lets the float sink further between depth checks.
- **Firmware differences:** where firmware 10.x differs from the manual (CST 1/2/3, DDB, SST), the page follows the firmware's mission file.
