# ALTO_mission

## ▶ Start here: [`alto_mission_sim.html`](alto_mission_sim.html)

**`alto_mission_sim.html` is the ALTO mission simulator: the page you use.** It is one self-contained file. It needs no install, no server and no internet connection, and it runs in Chrome, Edge or Firefox on any computer.

**To use it:**
1. Click [`alto_mission_sim.html`](alto_mission_sim.html) above, then the **Download raw file** button (↓) at the top right of the file view.
2. Open the downloaded file in your browser (double-click it, or drag it into a browser window).
3. Click **Open mission file…** (or drag a mission file onto the page), or **Load example** to try it.

**What it does:**
- Loads an ALTO mission command file (`CODE [phase] value ; comment`).
- Plots what the float would do: pressure against time, cycle by cycle.
- Shows every parameter with what it means, and a sampling schematic for each phase.
- Raises a **red alarm** for settings that could lose or damage the float (MDS not below the park depth, deeper than rated, Iridium off, an ascent pump that can't bring it up, malformed commands and more), and warnings for settings that look wrong.
- Lets you edit any setting and see the effect at once, then save the result as a new mission file.

Every rule it checks, and where it comes from, is in [`ALTO_MISSION_SIM_README.md`](ALTO_MISSION_SIM_README.md).

## The other files

You don't need these to use the page.

| File | What it is |
|---|---|
| `alto_mission_sim.py` | The same simulator and checks from the command line: `python alto_mission_sim.py mission.txt`. |
| `ALTO_MISSION_SIM_README.md` | Every rule the simulator checks, with its source. |
| `alto_pressure_test.py`, `alto_pressure_test_report.html` | The pressure test of the error catcher (70 risky missions) and its latest report. |
| `mission_params.py`, `mission_sampling.py`, `baseline_json.py` | Parameter table, sampling scheme and MIC 0 log parser used by `alto_mission_sim.py`. |
| `mission_bounds.py`, `make_bounds.py` | alamo-cmd's command bounds, and the script that copies them from alamo-cmd's `CmdTable.cpp` into `mission_bounds.py` and the page. |

The Python files need Python 3.10 or later and use the standard library only.
