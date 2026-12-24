# Float buoyancy model

Static buoyancy model for ALAMO and ALTO floats. Given a float's mass, volume and bladder size and a temperature and salinity profile, it estimates:

- the **reserve buoyancy at the surface** with the bladder fully inflated, and
- the **maximum (equilibrium) depth** with the bladder fully retracted,

plus the oil needed to hover at the surface or hold a target pressure, and the effect of adding mass or volume.

## Files

- [`float_buoyancy_explorer.html`](float_buoyancy_explorer.html): interactive page with an ALAMO/ALTO switch, a what-if panel for added mass and volume, and Plotly charts. Open it in a browser. It loads Plotly from a CDN, so unlike the mission simulator it needs an internet connection. Bladder size, hull compressibility, thermal expansion and diameter are fixed for each float type.
- [`float_buoyancy_sources.html`](float_buoyancy_sources.html): every equation, a worked reproduction of the #9291 ballast test, where each input came from, where sources disagree, and the references.
- [`float_buoyancy.py`](float_buoyancy.py): the same model from the command line (needs numpy and matplotlib; uses `gsw` if installed, otherwise a built-in EOS-80).
- [`example_profile.csv`](example_profile.csv): a synthetic profile for trying the tools. It is not a measurement.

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
- Not compared with telemetry from a real dive.
