# ALTO_stuff

Tools for MRV ALTO profiling float missions.

| File | What it is |
|---|---|
| `alto_mission_sim.html` | The ALTO mission simulator. One standalone page: open it in a browser, load a mission command file, see the dive cycles, edit settings, get alarms for settings that could lose the float, and save the edited mission. |
| `alto_mission_sim.py` | The same simulator and checks from the command line (`python alto_mission_sim.py mission.txt`). |
| `ALTO_MISSION_SIM_README.md` | Every rule the simulator checks, with its source. |
| `alto_pressure_test.py`, `alto_pressure_test_report.html` | The pressure test of the error catcher (70 risky missions) and its latest report. |
| `mission_params.py`, `mission_sampling.py`, `baseline_json.py` | Parameter table, sampling scheme and MIC 0 log parser used by `alto_mission_sim.py`. |
| `mission_bounds.py`, `make_bounds.py` | alamo-cmd's command bounds, and the script that copies them from alamo-cmd's `CmdTable.cpp` into `mission_bounds.py` and the page. |

Python 3.10 or later, standard library only.
