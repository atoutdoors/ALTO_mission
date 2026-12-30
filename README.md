# ALTO_mission

## ▶ Start here: [`alto_mission_sim.html`](alto_mission_sim.html)

**`alto_mission_sim.html` is the ALTO mission simulator: the page you use.** It is one self-contained file. It needs no install, no server and no internet connection, and it runs in Chrome, Edge or Firefox on any computer.

**To use it:**
1. Click [`alto_mission_sim.html`](alto_mission_sim.html) above, then the **Download raw file** button (↓) at the top right of the file view.
2. Open the downloaded file in your browser (double-click it, or drag it into a browser window).
3. Click **Open mission file…** (or drag a mission file onto the page), or **Load RBR mission** for the standard ALTO/RBR Argo mission (it also opens by default).

**What it does:**
- Loads an ALTO mission command file (`CODE [phase] value ; comment`).
- Plots what the float would do: pressure against time, cycle by cycle.
- Shows every parameter with what it means, and a sampling schematic for each phase.
- Raises a **red alarm** for settings that could lose or damage the float (MDS not below the park depth, deeper than rated, Iridium off, an ascent pump that can't bring it up, malformed commands and more), and warnings for settings that look wrong.
- Lets you edit any setting and see the effect at once, then save the result as a new mission file.

Every rule it checks, and where it comes from, is in [`ALTO_MISSION_SIM_README.md`](ALTO_MISSION_SIM_README.md).

## The other files

You don't need these to use the page.

- [`ALTO_MISSION_SIM_README.md`](ALTO_MISSION_SIM_README.md): every rule the simulator checks, with its source.
- [`failure_testing.pdf`](failure_testing.pdf): the report from testing the alarms: 105 missions that could lose a float (35 of them bad ideas a novice pilot might try), then 500 missions with random settings (every alarm caught, in the page and the Python tool).
- [`buoyancy/`](buoyancy): a static buoyancy model for ALAMO and ALTO floats: surface reserve buoyancy, maximum depth and ballast what-ifs, as one interactive page with its method and sources, and a command-line script.
- [`python/`](python): the command-line tools behind the page and the test. Python 3.10 or later, standard library only.
  - `alto_mission_sim.py`: the same simulator and checks from the command line: `python python\alto_mission_sim.py mission.txt`.
  - `alto_pressure_test.py`, `alto_random_test.py`: rerun the failure testing (the 105 fixed cases, and the random-value test) (see [`ALTO_MISSION_SIM_README.md`](ALTO_MISSION_SIM_README.md#failure-testing)).
  - `make_bounds.py`: copies alamo-cmd's command limits from its `CmdTable.cpp` into the page and `mission_bounds.py`.
  - `mission_params.py`, `mission_sampling.py`, `mission_bounds.py`, `baseline_json.py`: helpers that `alto_mission_sim.py` uses.
