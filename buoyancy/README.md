# Float buoyancy model

Static buoyancy model for ALAMO and ALTO floats. Given a float's mass, volume and bladder size and a temperature and salinity profile, it estimates:

- the **reserve buoyancy at the surface** with the bladder fully inflated, and
- the **maximum (equilibrium) depth** with the bladder fully retracted,

plus the oil needed to hover at the surface or hold a target pressure, and the effect of adding mass, volume or syntactic foam. A calculator gives the BZ-24 foam volume that makes a float neutral at a chosen depth.

## Files

- [`float_buoyancy_explorer.html`](float_buoyancy_explorer.html): one self-contained page. It has an ALAMO/ALTO switch, a what-if panel for added mass, added volume and BZ-24 syntactic foam, Plotly charts, and, at the bottom, the full method and sources (every equation, a worked example, where each input came from, where sources disagree, checks and references). Open it in a browser. It loads Plotly from a CDN, so unlike the mission simulator it needs an internet connection. Bladder size, hull compressibility, thermal expansion and diameter are fixed for each float type.
- [`float_buoyancy_simple.html`](float_buoyancy_simple.html): a short version of the page for ballasting one float. Enter the tank weighing and target, and it gives the weight or foam change. Same model block as the explorer (copy it across if the model changes). Works offline.
- [`float_buoyancy.py`](float_buoyancy.py): the same model from the command line (needs numpy and matplotlib; uses `gsw` if installed, otherwise a built-in EOS-80).
- [`example_profile.csv`](example_profile.csv): a synthetic profile for trying the tools. It is not a measurement.

## Float log and learned model

**Save float** writes the inputs, predictions and any uploaded profile to an Excel log. In desktop Chrome or Edge it writes to the file you pick; other browsers download a copy. Add the outcome after ballasting, and the page compares it with the saved entry.

The **STANDARD / LEARNED** switch is on STANDARD by default. LEARNED adds a gram offset from logged outcomes, and adjusts hull compressibility only when one weighed float has outcomes at least 500 dbar apart. Tested with simulated floats only.

## Command line

```
python float_buoyancy.py --mass-kg 8.5081 --volume-ml 8214.6 --bladder-ml 390 \
    --t-ref 25.272 --profile example_profile.csv --target-dbar 500 --diameter-m 0.1238
```

Profile CSVs need the columns `pressure_dbar` (or `depth_m`), `temp_C`, `salinity_psu`.

## Status of the numbers

- ALAMO preset: the #9291 tall-tank test (8508.1 g dry, 145 g wet) and a 390 mL bladder.
- ALTO preset: **placeholders** (18.9 kg, 18.3 L, 700 mL bladder) taken from the WHOI APIG depth-control report. Replace mass and volume with your float's measured values.
- The ALAMO and ALTO hull compressibilities differ (3.3 and 2.42 x 10^-6 /dbar); see the sources page.
- BZ-24 foam: ESS data sheet values (0.39 g/cc, 2000 m service depth). Foam compressibility is an assumption, taken from the printed 220 ksi modulus.
- The command-line script has no foam option; the foam model is only in the page.
- Not compared with telemetry from a real dive.
