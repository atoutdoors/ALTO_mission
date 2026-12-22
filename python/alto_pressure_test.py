"""Pressure test of the ALTO mission simulator's error catcher.

Each case is the base mission file (--mission) with a few lines changed to something that could lose a float.
Every case is checked with alto_mission_sim.py; alto_pressure_test_cases.json carries the same mission
texts for the page test (run in a browser, see ALTO_MISSION_SIM_README.md), and
failure_testing.html shows both (print it to PDF for failure_testing.pdf).

    python alto_pressure_test.py --mission base_mission.txt                  # Python checks, writes the JSON and the report
    python alto_pressure_test.py --mission base_mission.txt --page page.json # also merge the page's results
"""
from __future__ import annotations

import argparse, html, json, re, sys, tempfile, traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import alto_mission_sim as m  # noqa: E402

BASE: Path | None = None  # the base mission command file, from --mission
# The cases are written for an ALTO Argo mission command file like the one they were built on: MDS 2100,
# MTD 10, three phases (MNS 0 2, so phase 1 doesn't run) parking at DTD0 500 / DTD1 1000 / DTD2 1000 with
# PFM 0, PTO0 6 h, PSI 2 h, APS 80, APM 2400, APN 20, SET 30, SGT 15, ICM 0, DDP 100, ASD 2.
# With a different base mission some cases may not test what they say.

# (id, group, what is tried, why it could lose the float, edits, options, expected level, text to find)
#   edits: "CODE [phase] value" replaces that line's value (or adds the line); "-CODE [phase]" deletes it;
#          "+raw line" appends a line as written; "~CODE=>new line" replaces the first line starting with CODE.
#   options: water (dbar)
#   level: alarm | warn | note | clean
CASES = [
    # ------------------------------------------------------------------ bailout depth (MDS)
    ("D1", "Depth", "MDS shallower than every park depth", "float aborts every descent, never parks",
     ["MDS 900"], {}, "alarm", "MDS is not deeper"),
    ("D2", "Depth", "MDS equal to park depth (MDS 1000, DTD 1000)", "same: bails out at park depth",
     ["MDS 1000"], {}, "alarm", "MDS is not deeper"),
    ("D3", "Depth", "MDS 0", "bails out at the surface on every dive",
     ["MDS 0"], {}, "alarm", "MDS is not deeper"),
    ("D4", "Depth", "MDS negative (-100)", "bails out on every dive",
     ["MDS -100"], {}, "alarm", "MDS is not deeper"),
    ("D5", "Depth", "MDS too shallow for a phase that doesn't run yet (DTD1 1600, MDS 1500)",
     "fails as soon as someone points MNS at phase 1",
     ["MDS 1500", "DTD 1 1600"], {}, "alarm", "doesn't run in this simulation"),
    ("D6", "Depth", "Profile depth past MDS (PFM2 1, PFD2 2150)", "fall to profile bails out every cycle",
     ["PFM 2 1", "PFD 2 2150"], {}, "alarm", "MDS is not deeper"),
    ("D7", "Depth", "Profile depth equal to MDS (PFD2 2100)", "fall hits MDS and aborts",
     ["PFM 2 1", "PFD 2 2100"], {}, "alarm", "MDS is not deeper"),
    ("D8", "Depth", "MDS 2200 on an ALTO", "past the 2100 dbar allowed: hull can be crushed",
     ["MDS 2200"], {}, "alarm", "Deeper than the ALTO"),
    ("D9", "Depth", "MDS 3000", "far past rated depth",
     ["MDS 3000"], {}, "alarm", "Deeper than the ALTO"),
    ("D10", "Depth", "Park depth past rated (DTD2 2050)", "parks below 2000 dbar for days",
     ["DTD 2 2050"], {}, "alarm", "Deeper than the ALTO"),
    ("D11", "Depth", "Profile depth past rated (PFD2 2050, PFM2 1)", "falls below 2000 dbar every cycle",
     ["PFM 2 1", "PFD 2 2050"], {}, "alarm", "Deeper than the ALTO"),
    ("D12", "Depth", "Park depth 3100 (past alamo-cmd's 0-3000)", "crush depth; alamo-cmd also rejects it",
     ["DTD 2 3100"], {}, "alarm", "Deeper than the ALTO"),
    ("D13", "Depth", "Diagnostic dive past rated (DDP 2050)", "first dive goes too deep",
     ["DDP 2050"], {}, "alarm", "diagnostic dive"),
    ("D14", "Depth", "Diagnostic dive past MDS (DDP 2150)", "first dive passes bailout and rated depth",
     ["DDP 2150"], {}, "alarm", "diagnostic dive"),
    ("D15", "Depth", "Start trigger past rated (MTD 2050)", "sinks past rated depth before the mission starts",
     ["MTD 2050"], {}, "alarm", "start trigger"),
    ("D16", "Depth", "Start trigger equal to MDS (MTD 2100)", "must sink to bailout depth to start",
     ["MTD 2100"], {}, "alarm", "start trigger is not shallower than MDS"),
    ("D17", "Depth", "Deep start trigger (MTD 500)", "sinks 500 dbar before the mission starts",
     ["MTD 500"], {}, "warn", "MTD 500"),
    ("D20", "Depth", "Park depth 50 dbar above MDS (MDS 2000, DTD2 1950)", "overshoot during DCT hits MDS",
     ["MDS 2000", "DTD 2 1950"], {}, "warn", "only 50 dbar above MDS"),
    ("D21", "Depth", "Park depth below the seabed (water 800, DTD 1000)", "sits on the bottom, sticks in mud",
     [], {"water": 800}, "warn", "seabed"),
    ("D22", "Depth", "Profile depth below the seabed (water 1500, PFD2 1800)", "hits the bottom on each fall",
     ["PFM 2 1", "PFD 2 1800"], {"water": 1500}, "warn", "seabed"),
    ("D23", "Depth", "Diagnostic dive below the seabed (water 80, DDP 100)", "first dive hits the bottom",
     [], {"water": 80}, "warn", "DDP 100"),
    ("D24", "Depth", "Lower-case command (mds 900)", "float takes it; the checker must too",
     ["~MDS=>mds 900"], {}, "alarm", "MDS is not deeper"),
    ("D25", "Depth", "MDS given twice, the second too shallow (MDS 2100 ... MDS 900)", "the last one wins",
     ["+MDS 900"], {}, "alarm", "MDS is not deeper"),
    ("D26", "Depth", "Mistyped MDS value (MDS 2l00)", "float rejects it and keeps its old MDS",
     ["MDS 2l00"], {}, "alarm", '"MDS 2l00"'),
    ("D27", "Depth", "Mistyped command name (MSD 2100 instead of MDS)", "MDS never set: stays at the float's old value",
     ["~MDS=>MSD 2100"], {}, "warn", "not a known command"),
    # ------------------------------------------------------------------ ascent
    ("A1", "Ascent", "Rise rate 0 (ARR 0)", "never tops up buoyancy, stalls at depth",
     ["ARR 0"], {}, "alarm", "rise rate is too low"),
    ("A2", "Ascent", "Rise rate 0.5 cm/s", "same",
     ["ARR 0.5"], {}, "alarm", "rise rate is too low"),
    ("A3", "Ascent", "First ascent pump 10 s from 1000 dbar (APS 10)", "too little oil to leave depth",
     ["APS 10"], {}, "alarm", "first ascent pump is too short"),
    ("A4", "Ascent", "First ascent pump 0 (APS 0)", "no first pump",
     ["APS 0"], {}, "alarm", "first ascent pump is too short"),
    ("A5", "Ascent", "APS 50 for profiles from 1900 dbar", "below MRV's 100 s for an ALTO near 2000 m",
     ["APS 50", "PFM 2 1", "PFD 2 1900"], {}, "warn", "APS 50"),
    ("A6", "Ascent", "Ascent pump-on time 0 (APN 0)", "no pump top-ups after APS: stalls on the way up",
     ["APN 0"], {}, "alarm", "APN 0"),
    ("A7", "Ascent", "Maximum pump time 0 (APM 0)", "the pump can't run at all on ascent",
     ["APM 0"], {}, "alarm", "APM 0"),
    ("A8", "Ascent", "Maximum pump time shorter than the first pump (APM 60, APS 80)", "pump stops before the float rises",
     ["APM 60"], {}, "alarm", "APM 60"),
    ("A9", "Ascent", "Maximum pump time raised (APM 5000)", "manual: can run the oil pump dry",
     ["APM 5000"], {}, "warn", "APM 5000"),
    ("A10", "Ascent", "Maximum pump time cut (APM 1000 on an ALTO)", "may run out of pump before the surface",
     ["APM 1000"], {}, "warn", "APM 1000"),
    ("A11", "Ascent", "Surface threshold at park depth (ASD 500)", "'surfaces' at 500 dbar: GPS and Iridium under water",
     ["ASD 500"], {}, "alarm", "surface' under water"),
    ("A12", "Ascent", "Surface threshold deeper than park (ASD 600)", "same",
     ["ASD 600"], {}, "alarm", "surface' under water"),
    ("A13", "Ascent", "Surface threshold 0 (ASD 0)", "never decides it has surfaced",
     ["ASD 0"], {}, "alarm", "ASD is too shallow"),
    ("A14", "Ascent", "Surface threshold 0.5 dbar", "same",
     ["ASD 0.5"], {}, "alarm", "ASD is too shallow"),
    ("A15", "Ascent", "Surface threshold 20 dbar", "starts the surface sequence 20 dbar down",
     ["ASD 20"], {}, "warn", "ASD 20"),
    # ------------------------------------------------------------------ surface and communications
    ("S1", "Surface", "Iridium off (SET 0)", "never sends data or takes commands: can't be fixed remotely",
     ["SET 0"], {}, "alarm", "Iridium is off"),
    ("S2", "Surface", "Iridium window 2 min (SET 2)", "too short to send a profile",
     ["SET 2"], {}, "warn", "SET 2"),
    ("S3", "Surface", "Surface stay 300 s (SST 300)", "dives again before Iridium starts",
     ["SST 300"], {}, "alarm", "surface stay ends before Iridium"),
    ("S4", "Surface", "Surface stay 1 s", "same",
     ["SST 1"], {}, "alarm", "surface stay ends before Iridium"),
    ("S5", "Surface", "Air assist 10 h with a 1 h surface stay (SAO 36000, SST 3600)", "air pump uses the whole stay",
     ["SAO 36000", "SST 3600"], {}, "alarm", "surface stay ends before Iridium"),
    ("S6", "Surface", "No GPS time (SGT 0)", "no positions: float can't be found or recovered",
     ["SGT 0"], {}, "warn", "SGT 0"),
    ("S7", "Surface", "Beacon mode on (SBM 1)", "stays at the surface until commanded",
     ["+SBM 1"], {}, "warn", "SBM 1"),
    ("S8", "Surface", "Ice threshold +2 °C (ICM 1, ICT 200)", "finds 'ice' in open water, stays under for months",
     ["ICM 1", "+ICT 200"], {}, "alarm", "ice threshold is above 0"),
    ("S9", "Surface", "Ice avoidance on (ICM 1)", "guide: consult MRV before using",
     ["ICM 1"], {}, "warn", "ICM is on"),
    ("S10", "Surface", "Ice hold depth not below ice check depth (ICM 1, ICD 20, ICX 30)", "manual: ICD must be deeper",
     ["ICM 1", "+ICD 20", "+ICX 30"], {}, "warn", "must be deeper than ICX"),
    ("S11", "Surface", "180-day park (PTO 2 15552000)", "no contact for six months",
     ["PTO 2 15552000"], {}, "warn", "no contact"),
    # ------------------------------------------------------------------ park and descent
    ("P1", "Park", "Park sample interval longer than the park (PSI 10 h, PTO0 6 h)", "no park samples",
     ["PSI 36000000"], {}, "warn", "no pressure samples while parked"),
    ("P2", "Park", "Park seek wait not shorter than seek interval (PSW 4000, PST 3600)", "seeks back to back, burns battery",
     ["PSW 4000", "PST 3600"], {}, "warn", "PSW 4000"),
    ("P3", "Park", "Start-stage depth deeper than park (DSD 2 1500)", "always waits the full DST",
     ["DSD 2 1500"], {}, "warn", "DSD 1500"),
    ("P4", "Park", "Long fall override (PFM2 1, PFD2 1800, PFV2 36000)", "keeps sinking for 10 h",
     ["PFM 2 1", "PFD 2 1800", "+PFV 2 36000"], {}, "warn", "PFV2 36000 s overrides"),
    ("P5", "Park", "Fall pump 10 h (DFT 2 36000)", "far more oil pumped out than ever used",
     ["DFT 2 36000"], {}, "note", "DFT"),
    # ------------------------------------------------------------------ mission flow
    ("M1", "Flow", "Main phase switched off (MNM 2 0)", "the long-term phase never loads",
     ["MNM 2 0"], {}, "warn", "MNM 0"),
    ("M2", "Flow", "Next phase that doesn't exist (MNS 0 5)", "the float rejects it or goes nowhere",
     ["MNS 0 5"], {}, "warn", "MNS0 next phase"),
    ("M3", "Flow", "Start phase that doesn't exist (MPS 3)", "same",
     ["MPS 3"], {}, "warn", "MPS"),
    ("M4", "Flow", "Mission timeout 1 h (MTS 3600)", "starts by itself on the bench",
     ["MTS 3600"], {}, "warn", "MTS 3600"),
    # ------------------------------------------------------------------ command format
    ("C1", "Format", "Phase missing (DST 750 instead of DST 0 750)", "float rejects the command",
     ["+DST 750"], {}, "alarm", '"DST 750"'),
    ("C2", "Format", "Extra phase on a mission-wide code (MDS 0 2100)", "float rejects it: MDS never set",
     ["~MDS=>MDS 0 2100"], {}, "alarm", '"MDS 0 2100"'),
    ("C3", "Format", "CTD table line missing its index (CPB 2310)", "float rejects it",
     ["+CPB 2310"], {}, "alarm", '"CPB 2310"'),
    ("C4", "Format", "Value missing (DTD 2)", "float rejects it",
     ["+DTD 2"], {}, "alarm", '"DTD 2"'),
    ("C5", "Format", "Too many values (DTD 2 1000 500)", "float rejects it",
     ["+DTD 2 1000 500"], {}, "alarm", '"DTD 2 1000 500"'),
    ("C6", "Format", "Value not allowed (PFM 2 2)", "fall mode 2 doesn't exist",
     ["PFM 2 2"], {}, "warn", "PFM2"),
    ("C7", "Format", "Negative park depth (DTD 2 -50)", "outside alamo-cmd's 0-3000",
     ["DTD 2 -50"], {}, "warn", "DTD2"),
    # ------------------------------------------------------------------ combinations
    ("X1", "Combined", "MDS 900 + Iridium off + ARR 0", "three ways to lose the float at once",
     ["MDS 900", "SET 0", "ARR 0"], {}, "alarm", "Iridium is off"),
    ("X2", "Combined", "Deep ALTO profile done right (MDS 2100, PFD2 2000, APS 100)", "should be clean: control case",
     ["PFM 2 1", "PFD 2 2000", "APS 100"], {}, "clean", ""),
    ("X3", "Combined", "Unchanged base mission", "control case: must give no alarm",
     [], {}, "clean", ""),
]


# What the first run found, and what was done about it (2026-12-22). Shown at the top of the report.
FINDINGS = [
    ("First run: 65 of 72 caught by the Python tool. Two ALAMO cases were dropped when the simulator became ALTO-only, so 70 remain.", ""),
    ("Crash on a mistyped number (D26, MDS 2l00).",
     "The Python tool crashed, and the page read 2l00 as 2. Both now reject the line, as the float would, and raise "
     "alarm 11. Any value alamo-cmd can't read is now an alarm, not a warning."),
    ("Ascent pump limits not checked (A6-A10).",
     "New alarm 12 for APM 0, APM shorter than APS, or APN 0. New warning when APM differs from the float's default "
     "(2400 s for an ALTO): the manual says it should not be modified."),
    ("Very short Iridium window not flagged (S2, SET 2).",
     "New warning for SET under 5 min, shorter than any SET sent to a float before."),
    ("Fuzz: 400 random setting combinations, 400 missions with garbled command lines.",
     "One crash, on a CTD-table line with 'nan' (CPB 2100 nan). Fixed. The page had no errors and gave the same alarms "
     "as the Python tool on all 400 garbled missions; the 21 earlier dangerous-mission tests still pass."),
    ("Only gap left in the fuzz: MTD 2000 (the start trigger exactly at the rated depth).",
     "It gets a warning, not an alarm: 2000 dbar is within the rating."),
    ("Random-value test (alto_random_test.py, 500 missions, then 2000): one gap, now fixed.",
     "With a very long park in phase 0 (PTO0 152 days) and APS 0, the 200-day simulation never reached phase 2, so the "
     "short-ascent-pump alarm (8) didn't look at phase 2's 1000 dbar park. Alarm 8 now checks every phase the float "
     "goes through (MPS, then each MNS), in the page and the Python tool. After the fix, 0 of 500 failed in either, "
     "and the page's saved files gave the same alarms. See the random-value pages at the end."),
]


def apply(text: str, edits: list[str]) -> str:
    lines = text.splitlines()
    for e in edits:
        if e.startswith("+"):
            lines.append(e[1:])
        elif e.startswith("~"):
            code, new = e[1:].split("=>")
            i = next(i for i, x in enumerate(lines) if re.match(r"\s*" + re.escape(code) + r"\s", x))
            lines[i] = new
        else:
            delete = e.startswith("-")
            tok = e.lstrip("-").split()
            code = tok[0]
            phased = code in m.PHASED or code in m.CTD_TABLE
            key = tok[:2] if phased else tok[:1]
            pat = re.compile(r"^\s*" + r"\s+".join(map(re.escape, key)) + (r"\s+" if not delete else r"(\s|$)"))
            hit = [i for i, x in enumerate(lines) if pat.match(x)]
            if delete:
                for i in reversed(hit):
                    del lines[i]
                continue
            new = " ".join(tok)
            if hit:
                i = hit[0]
                rest = lines[i].split(";", 1)
                lines[i] = new.ljust(16) + ("; " + rest[1].lstrip() if len(rest) > 1 else "")
            else:
                lines.append(new)
    return "\n".join(lines) + "\n"


def namespace(opts: dict):
    return argparse.Namespace(days=200, cycles=10**9, start="depth", start_time=datetime(2026, 12, 22, 12, tzinfo=timezone.utc),
                              deploy_delay=0.0, descent_cms=10.0, air_min=5.0, mission=BASE, sensor="rbr", gps_min=2.0,
                              tx_min=8.0, name="pressure", params=False, verbose=False,
                              water_depth=float(opts.get("water", 0)))


def run_python(text: str, opts: dict) -> dict:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "case.txt"
        f.write_text(text, encoding="utf-8")
        a = namespace(opts)
        try:
            doc = m.load_mission(f)
            p = m.Params(doc)
            sim = m.Simulator(p, a)
            sim.run()
            ran = {c.phase for c in sim.cycles if not c.diag}
            al = m.alarms(p, a, ran)
            cw, cn = m.check_commands(p.commands) if p.commands else ([], [])
            warns = m.static_checks(p, a) + sim.warnings + sorted({n for c in sim.cycles for n in c.notes})
            return {"alarms": [x["title"] + " | " + " | ".join(x["items"]) for x in al],
                    "warns": list(dict.fromkeys(warns)) + [f"alamo-cmd: {x}" for x in cw],
                    "notes": [f"alamo-cmd note: {x}" for x in cn], "error": None,
                    "deepest": round(max((e.depth for e in sim.events), default=0))}
        except Exception as e:  # a crash is a failure of the checker, not of the mission
            return {"alarms": [], "warns": [], "notes": [], "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(limit=3), "deepest": None}


def judge(res: dict, level: str, find: str) -> tuple[bool, str]:
    """(caught, the line that caught it)."""
    if res is None:
        return False, "not run"
    if res.get("error"):
        return False, "crashed: " + res["error"]
    pools = {"alarm": res["alarms"], "warn": res["warns"], "note": res["notes"] + res["warns"]}
    if level == "clean":
        return (not res["alarms"]), ("no alarm" if not res["alarms"] else "false alarm: " + res["alarms"][0])
    hit = next((x for x in pools[level] if find in x), None)
    if hit:
        return True, hit
    lower = next((x for x in res["warns"] + res["notes"] if find in x), None) if level == "alarm" else None
    return False, ("only a warning: " + lower) if lower else "missed"


def report(rows: list[dict], out: Path, page_done: bool):
    e = html.escape
    lv = {"alarm": "Alarm", "warn": "Warning", "note": "alamo-cmd note", "clean": "No alarm (control)"}
    groups = list(dict.fromkeys(r["group"] for r in rows))
    py_ok = sum(r["py_ok"] for r in rows)
    pg_ok = sum(bool(r.get("pg_ok")) for r in rows)
    fails = [r for r in rows if not r["py_ok"] or (page_done and not r.get("pg_ok"))]
    def cell(ok, why):
        if ok is None:
            return '<td class="na">not run</td>'
        return f'<td class="{"ok" if ok else "bad"}"><b>{"Caught" if ok else "MISSED"}</b><small>{e(why[:260])}</small></td>'
    body = []
    for g in groups:
        body.append(f'<tr class="g"><th colspan="6">{e(g)}</th></tr>')
        for r in (x for x in rows if x["group"] == g):
            edits = "<br>".join(e(x.lstrip("+~-").split("=>")[-1]) for x in r["edits"]) or "(none)"
            opt = ", ".join(f"{k} {v}" for k, v in r["opts"].items())
            body.append(f'<tr><td class="id">{r["id"]}</td><td><b>{e(r["what"])}</b><small>{e(r["risk"])}</small></td>'
                        f'<td><code>{edits}</code>{f"<small>setting: {e(opt)}</small>" if opt else ""}</td>'
                        f'<td class="lv {r["level"]}">{lv[r["level"]]}</td>'
                        + cell(r["py_ok"], r["py_why"]) + cell(r.get("pg_ok") if page_done else None, r.get("pg_why", "")) + "</tr>")
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    page_txt = f"{pg_ok} of {len(rows)}" if page_done else "not run"
    out.write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>ALTO mission simulator failure testing</title>
<style>
body{{font:14px/1.45 "Segoe UI",system-ui,sans-serif;margin:0;color:#1a2233;background:#f4f6fa}}
header{{background:#0b1f4b;color:#fff;padding:22px 32px}}header h1{{margin:0 0 4px;font-size:22px}}header p{{margin:0;opacity:.8}}
main{{max-width:1400px;margin:0 auto;padding:20px 32px 60px}}
.figs{{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 18px}}.fig{{background:#fff;border-radius:10px;padding:14px 18px;min-width:170px;box-shadow:0 1px 3px #0002}}
.fig b{{display:block;font-size:26px}}.fig span{{color:#5a6478}}
ul{{margin:6px 0 0;padding-left:20px}}li{{margin:3px 0}}
.card{{background:#fff;border-radius:10px;padding:16px 20px;margin:0 0 18px;box-shadow:0 1px 3px #0002}}
table{{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px #0002}}
th,td{{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid #e6e9f0}}
thead th{{background:#e9edf5;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#44506a}}
tr.g th{{background:#0b1f4b0d;color:#0b1f4b;font-size:15px}}
td small{{display:block;color:#5a6478;font-size:12px;margin-top:2px}}td.id{{font-weight:600;color:#5a6478;white-space:nowrap}}
code{{font:12px Consolas,monospace;color:#0b1f4b}}
td.ok b{{color:#11703a}}td.bad{{background:#fde8ec}}td.bad b{{color:#b3122e}}td.na{{color:#999}}
td.lv{{white-space:nowrap;font-weight:600}}.lv.alarm{{color:#b3122e}}.lv.warn{{color:#9a5b00}}.lv.note{{color:#5a6478}}.lv.clean{{color:#11703a}}
@page{{size:A4 landscape;margin:12mm}}@media print{{body{{background:#fff;font-size:11px;-webkit-print-color-adjust:exact;print-color-adjust:exact}}main{{max-width:none;padding:12px 0 0}}header{{padding:14px 18px}}.card,.fig,table{{box-shadow:none;border:1px solid #dde2ea}}tr{{break-inside:avoid}}thead{{display:table-header-group}}}}
</style></head><body><header><h1>ALTO mission simulator failure testing</h1>
<p>{len(rows)} risky ALTO missions, each the base mission file with a few lines changed · run {when}</p></header><main>
<div class="figs"><div class="fig"><b>{len(rows)}</b><span>missions tried</span></div>
<div class="fig"><b>{py_ok} of {len(rows)}</b><span>caught by alto_mission_sim.py</span></div>
<div class="fig"><b>{page_txt}</b><span>caught by alto_mission_sim.html</span></div>
<div class="fig"><b>{len(fails)}</b><span>missed or wrong</span></div></div>
<div class="card"><b>How to read this.</b> Each row is one mission. "Expected" is what the checker must raise: a red
<b>Alarm</b> for settings that lose or damage the float, a <b>Warning</b> for settings that are risky or that the manual
advises against, an <b>alamo-cmd note</b> for values outside what has been sent before. "Caught" means the expected
level was raised and its text quotes the problem (shown under it). An alarm that only came out as a warning counts
as missed. The two control rows must raise no alarm. Both checkers ran the same mission text: the Python tool on its
own, the page in a browser through its normal loader.</div>
<div class="card"><b>What the test found</b><ul>{"".join(f"<li><b>{e(a)}</b> {e(b)}</li>" for a, b in FINDINGS)}</ul></div>
<table><thead><tr><th>#</th><th>Mission tried</th><th>Lines changed</th><th>Expected</th><th>alto_mission_sim.py</th><th>alto_mission_sim.html</th></tr></thead>
<tbody>{"".join(body)}</tbody></table></main></body></html>""", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mission", type=Path, required=True,
                    help="base mission command file (an ALTO Argo mission; see the note at BASE)")
    ap.add_argument("--page", type=Path, help="page results JSON from the browser run")
    ap.add_argument("--out", type=Path, default=HERE / "failure_testing.html")
    a = ap.parse_args()
    global BASE
    BASE = a.mission
    base = BASE.read_text(encoding="utf-8", errors="replace")
    page = json.loads(a.page.read_text()) if a.page else {}
    rows, js = [], []
    for cid, group, what, risk, edits, opts, level, find in CASES:
        text = apply(base, edits)
        res = run_python(text, opts)
        ok, why = judge(res, level, find)
        row = {"id": cid, "group": group, "what": what, "risk": risk, "edits": edits, "opts": opts,
               "level": level, "find": find, "py_ok": ok, "py_why": why, "py": res}
        if cid in page:
            row["pg_ok"], row["pg_why"] = judge(page[cid], level, find)
            row["pg"] = page[cid]
        rows.append(row)
        js.append({"id": cid, "text": text, "opts": opts})
        mark = "ok  " if ok else "MISS"
        pmark = "" if cid not in page else ("  page ok" if row["pg_ok"] else "  PAGE MISS: " + row["pg_why"][:80])
        print(f"{mark} {cid:4} {what[:60]:60} {why[:70] if not ok else ''}{pmark}")
    (HERE / "alto_pressure_test_cases.json").write_text(json.dumps(js), encoding="utf-8")
    (HERE / "alto_pressure_test_results.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    report(rows, a.out, bool(page))
    print(f"python caught {sum(r['py_ok'] for r in rows)} of {len(rows)}"
          + (f"; page caught {sum(bool(r.get('pg_ok')) for r in rows)} of {len(rows)}" if page else ""))
    print("report:", a.out)


if __name__ == "__main__":
    main()
