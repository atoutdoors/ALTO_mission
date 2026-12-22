"""Random-value test of the ALTO mission simulator's error catcher.

Each case is the base mission (--mission) with 1 to 4 settings changed to random values: a mix of
values anywhere in alamo-cmd's range, values right at each alarm's threshold, and now and then an
unreadable value (2l00, nan, ...). For every case this script works out on its own, from the
alarm rules in ALTO_MISSION_SIM_README.md, which red alarms the mission must raise, and then checks:

  - alto_mission_sim.py raises every one of them (a missed alarm is a failure);
  - it doesn't crash or hang;
  - the simulated float never goes deeper than the 2100 dbar MDS limit without an alarm;
  - with --page: alto_mission_sim.html, with the same changes made through its edit handler, raises the
    same alarms, and the mission file it saves gives the same alarms again.

    python alto_random_test.py --mission base_mission.txt                # Python checks, writes the cases for the page
    python alto_random_test.py --mission base_mission.txt --page page.json  # also merge the page's results

The same --seed gives the same cases. Writes random_testing.html (print it to PDF) and
alto_random_test_cases.json (base mission text and edits, for the page test).
"""
from __future__ import annotations

import argparse, html, json, math, random, re, sys, time
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import alto_pressure_test as pt  # noqa: E402  (apply, run_python)

RATED, MAX_MDS = 2000, 2100  # ALTO limits (README: The float: ALTO)
PHASES = [0, 1, 2]
PHASED = {"DTD", "PFM", "PFD", "PTO", "DCT"}  # the phased settings this test changes

# setting: (low, high, thresholds the alarm rules use, decimals allowed)
SPEC = {
    "MDS": (0, 3200, [MAX_MDS], False), "DTD": (0, 3200, [RATED, 1000], False), "PFM": (0, 1, [], False),
    "PFD": (0, 3200, [RATED, 1000], False), "DDB": (0, 1, [], False), "DDP": (0, 3000, [RATED], False),
    "MTD": (0, 2600, [RATED], False), "ARR": (0, 30, [1], True), "APS": (0, 600, [10], False),
    "APM": (0, 4000, [0], False), "APN": (0, 120, [0], False), "SET": (0, 255, [0, 5], False),
    "ASD": (0, 2100, [1], True), "SST": (0, 7200, [2600], False), "SSP": (0, 600, [], False),
    "SAM": (0, 1, [], False), "SAO": (0, 2000, [], False), "SGT": (0, 50, [], False), "SPT": (0, 1800, [], False),
    "ICM": (0, 3, [], False), "ICT": (-500, 500, [0], False),
    # settings with no alarm of their own, changed to look for crashes, hangs and runaway dives
    "PTO": (0, 15552000, [], False), "DCT": (0, 360000, [], False), "PSI": (1, 36000000, [], False),
    "DSI": (1, 36000000, [], False), "ASI": (1, 36000000, [], False),
}
ALL_PHASED = {"MNS", "MNM", "DTD", "DCT", "DFT", "DSD", "DST", "PFM", "PFD", "PFT", "PFV", "PTH", "PTO"}  # manual: settings with a phase
JUNK = ["2l00", "nan", "1,5", "8O", "--5", "12..5", "abc", "0.5", "14.9"]  # alamo-cmd takes whole numbers for all of SPEC

# Alarm titles, as the simulator words them (enough of each to find it)
A = {1: "MDS is not deeper", 2: "Deeper than the ALTO", 3: "surface stay ends before Iridium",
     4: "ASD is too shallow", 5: "start trigger is not shallower", 6: "rise rate is too low",
     7: "Iridium is off", 8: "first ascent pump is too short", 9: "ASD is not shallower than the park",
     10: "ice threshold is above 0", 11: "Commands the float won't take", 12: "ascent pump can't bring"}
NAMES = {1: "MDS not deeper than park/profile", 2: "Deeper than rated", 3: "Surface stay ends before Iridium",
         4: "ASD too shallow", 5: "Start trigger not shallower than MDS", 6: "Rise rate too low",
         7: "Iridium off", 8: "First ascent pump too short", 9: "ASD not shallower than park",
         10: "Ice threshold above 0 °C", 11: "Unreadable command", 12: "Ascent pump can't bring it up"}


# ---------------------------------------------------------------- the cases
def read_values(text: str) -> dict:
    """Last value of each setting in a command file: {"MDS": 2100.0, "DTD2": 1000.0, ...}. Unreadable values are skipped."""
    out = {}
    for line in text.splitlines():
        tok = line.split(";", 1)[0].split()
        if not tok or not re.fullmatch(r"[A-Z]{3}", tok[0]):
            continue
        key, args = (tok[0] + tok[1], tok[2:]) if tok[0] in ALL_PHASED and len(tok) > 2 else (tok[0], tok[1:])
        if len(args) == 1:
            try:
                v = float(args[0])
            except ValueError:
                continue
            if math.isfinite(v):
                out[key] = v
    return out


def pick(rnd: random.Random, code: str, cur: dict) -> str:
    lo, hi, th, dec = SPEC[code]
    r = rnd.random()
    if r < 0.30 and th:  # right at a threshold
        v = rnd.choice(th) + rnd.choice([-1, 0, 1])
    elif r < 0.45 and code in ("MDS", "ASD", "MTD") :  # right at a park or profile depth
        depths = [cur[k] for k in cur if k[:3] in ("DTD", "PFD")]
        v = rnd.choice(depths) + rnd.choice([-1, 0, 1]) if depths else lo
    elif r < 0.55 and code == "APM":
        v = cur.get("APS", 10) + rnd.choice([-1, 0, 1])
    elif r < 0.62:
        v = rnd.choice([lo, hi, 0])
    else:
        v = rnd.randint(lo, hi)
    v = max(lo, min(hi, v)) if code not in ("MDS", "DTD", "PFD") else v
    return str(int(round(v)))


def make_cases(base_text: str, n: int, seed: int) -> list[dict]:
    rnd, base = random.Random(seed), read_values(base_text)
    cases = []
    for i in range(n):
        cur, edits = dict(base), {}
        for _ in range(rnd.randint(1, 4)):
            code = rnd.choice(list(SPEC))
            key = f"{code}{rnd.choice(PHASES)}" if code in PHASED else code
            val = pick(rnd, code, cur)
            edits[key] = val
            cur[key] = float(val)
            if code == "ICT" and rnd.random() < 0.5:  # the ice threshold only matters with ice mode on
                edits["ICM"] = str(rnd.randint(1, 3))
        if rnd.random() < 0.10:  # an unreadable value typed into a setting
            code = rnd.choice([c for c in SPEC if c not in ("PFM", "DDB", "SAM", "ICM")])
            key = f"{code}{rnd.choice(PHASES)}" if code in PHASED else code
            edits[key] = rnd.choice(JUNK)
        cases.append({"id": f"R{i + 1}", "edits": edits})
    return cases


def mission_text(base_text: str, edits: dict) -> str:
    lines = []
    for k, v in edits.items():
        code, ph = k[:3], k[3:]
        lines.append(f"{code} {ph} {v}" if ph else f"{code} {v}")
    return pt.apply(base_text, lines)


# ---------------------------------------------------------------- what must be raised (from the README's rules)
def expected(base_text: str, edits: dict) -> set[int]:
    """Alarm numbers the mission must raise, worked out from the rules alone, not from the simulator's code."""
    vals = read_values(mission_text(base_text, {k: v for k, v in edits.items() if v not in JUNK}))
    for k, v in edits.items():  # an unreadable value is ignored, so the float uses its default
        if v in JUNK:
            vals.pop(k, None)
    d = {"MDS": 2000, "DTD": 300, "PFM": 0, "PFD": 0, "DDB": 0, "DDP": 100, "MTD": 10, "ARR": 10, "APM": 2400,
         "APS": 10, "APN": 10, "SET": 15, "ASD": 2, "SST": 0, "SSP": 20, "SAM": 1, "SAO": 1080, "SGT": 15,
         "SPT": 600, "ICM": 0, "MPS": 0}  # manual defaults
    g = lambda k: vals.get(k, d.get(k[:3]))  # noqa: E731
    phases = sorted({int(k[3:]) for k in vals if k[:3] in ALL_PHASED and k[3:].isdigit()}) or [0]
    mds, out = g("MDS"), set()
    profile = lambda ph: [g(f"DTD{ph}")] + ([g(f"PFD{ph}")] if g(f"PFM{ph}") == 1 else [])  # noqa: E731
    if any(x >= mds for ph in phases for x in profile(ph)):
        out.add(1)
    if (mds > MAX_MDS or any(x > RATED for ph in phases for x in profile(ph))
            or (not g("DDB") and g("DDP") > RATED) or g("MTD") > RATED):
        out.add(2)
    if g("SST") > 0 and g("SST") < g("SSP") + (g("SAO") if g("SAM") else 0) + g("SGT") * 60 + g("SPT"):
        out.add(3)
    if g("ASD") < 1:
        out.add(4)
    if g("MTD") >= mds:
        out.add(5)
    if g("ARR") < 1:
        out.add(6)
    if g("SET") == 0:
        out.add(7)
    run, ph = [], int(g("MPS"))  # the phases the float goes through: MPS, then each phase's MNS
    while ph not in run and ph in phases:
        run.append(ph)
        ph = int(vals.get(f"MNS{ph}", ph))
    if g("APS") <= 10 and max(x for p in run for x in profile(p)) >= 1000:
        out.add(8)
    if g("ASD") >= min(g(f"DTD{ph}") for ph in phases):
        out.add(9)
    if g("ICM") and "ICT" in vals and vals["ICT"] > 0:
        out.add(10)
    if any(v in JUNK for v in edits.values()):
        out.add(11)
    if g("APM") <= 0 or g("APM") < g("APS") or g("APN") <= 0:
        out.add(12)
    return out


def raised(titles: list[str]) -> set[int]:
    return {n for n, t in A.items() if any(t in x for x in titles)}


# ---------------------------------------------------------------- running
def run_one(payload):
    base_text, case = payload
    t = time.time()
    r = pt.run_python(mission_text(base_text, case["edits"]), {})
    r["secs"] = round(time.time() - t, 2)
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mission", type=Path, required=True, help="base ALTO mission command file")
    ap.add_argument("--n", type=int, default=500, help="number of random missions (default 500)")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--page", type=Path, help="page results: {id: {alarms: [titles], saved: text}}")
    ap.add_argument("--out", type=Path, default=HERE / "random_testing.html")
    a = ap.parse_args()
    pt.BASE = a.mission
    base_text = a.mission.read_text(encoding="utf-8", errors="replace")
    cases = make_cases(base_text, a.n, a.seed)
    (HERE / "alto_random_test_cases.json").write_text(json.dumps({"base": base_text, "cases": cases}), encoding="utf-8")

    with ProcessPoolExecutor(6) as ex:
        futs = [ex.submit(run_one, (base_text, c)) for c in cases]
        for c, f in zip(cases, futs):
            try:
                c["py"] = f.result(timeout=120)
            except FutureTimeout:
                c["py"] = {"error": "hang: no result in 120 s", "alarms": [], "warns": []}
    page = json.loads(a.page.read_text(encoding="utf-8")) if a.page else {}
    for c in cases:
        c["want"] = sorted(expected(base_text, c["edits"]))
        py = c["py"]
        c["py_got"] = sorted(raised(py.get("alarms", [])))
        c["fail"] = []
        if py.get("error"):
            c["fail"].append("Python: " + py["error"])
        miss = set(c["want"]) - set(c["py_got"])
        if miss and not py.get("error"):
            c["fail"].append("Python missed: " + ", ".join(NAMES[n] for n in sorted(miss)))
        deep = py.get("deepest") or 0
        if deep > MAX_MDS and not py.get("alarms"):
            c["fail"].append(f"Python: float went to {deep} dbar with no alarm")
        if c["id"] in page:
            pg = page[c["id"]]
            c["pg_got"] = sorted(raised(pg.get("alarms", [])))
            if pg.get("error"):
                c["fail"].append("page: " + pg["error"])
            miss = set(c["want"]) - set(c["pg_got"])
            if miss:
                c["fail"].append("page missed: " + ", ".join(NAMES[n] for n in sorted(miss)))
            if set(c["pg_got"]) != set(c["py_got"]):
                c["fail"].append("page and Python differ")
            if pg.get("saved"):
                sv = pt.run_python(pg["saved"], {})
                c["saved_got"] = sorted(raised(sv["alarms"]))
                if sv.get("error") or set(c["saved_got"]) != set(c["pg_got"]):
                    c["fail"].append("saved file gives different alarms: " + (sv.get("error") or str(c["saved_got"])))
    report(cases, a, bool(page))
    bad = [c for c in cases if c["fail"]]
    print(f"{len(cases)} random missions, {sum(1 for c in cases if c['want'])} must raise an alarm, {len(bad)} failed")
    for c in bad[:20]:
        print(" ", c["id"], c["edits"], c["fail"])
    print("report:", a.out)


def report(cases: list[dict], a, page_done: bool):
    e = html.escape
    n = len(cases)
    danger = [c for c in cases if c["want"]]
    bad = [c for c in cases if c["fail"]]
    per = []
    for k in A:
        w = [c for c in cases if k in c["want"]]
        py = sum(1 for c in w if k in c["py_got"])
        pg = sum(1 for c in w if k in c.get("pg_got", [])) if page_done else None
        extra = sum(1 for c in cases if k in c["py_got"] and k not in c["want"])
        per.append((k, len(w), py, pg, extra))
    slow = max((c["py"].get("secs", 0) for c in cases), default=0)

    def chg(c):
        return "<br>".join(f"<code>{e(k)} {e(v)}</code>" for k, v in c["edits"].items())

    def al(s):
        return ", ".join(NAMES[x] for x in s) or "none"
    rows = "".join(
        f"<tr><td>{k}</td><td>{e(NAMES[k])}</td><td>{w}</td><td class='{'ok' if py == w else 'bad'}'>{py} of {w}</td>"
        + (f"<td class='{'ok' if pg == w else 'bad'}'>{pg} of {w}</td>" if page_done else "<td class='na'>not run</td>")
        + f"<td>{x}</td></tr>" for k, w, py, pg, x in per)
    sample = [c for c in cases if c["fail"]] + [c for c in cases if not c["fail"] and c["want"]][:40] + \
             [c for c in cases if not c["want"]][:10]
    srows = "".join(
        f"<tr><td class='id'>{c['id']}</td><td>{chg(c)}</td><td>{e(al(c['want']))}</td>"
        f"<td class='{'bad' if c['fail'] else 'ok'}'>{e(al(c['py_got']))}</td>"
        + (f"<td>{e(al(c.get('pg_got', [])))}</td>" if page_done else "")
        + f"<td>{'<b>' + e('; '.join(c['fail'])) + '</b>' if c['fail'] else 'OK'}</td></tr>" for c in sample)
    a.out.write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>ALTO mission simulator random-value testing</title>
<style>
body{{font:14px/1.45 "Segoe UI",system-ui,sans-serif;margin:0;color:#1a2233;background:#f4f6fa}}
header{{background:#0b1f4b;color:#fff;padding:22px 32px}}header h1{{margin:0 0 4px;font-size:22px}}header p{{margin:0;opacity:.8}}
main{{max-width:1400px;margin:0 auto;padding:20px 32px 60px}}h2{{font-size:17px;margin:22px 0 8px}}
.figs{{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 18px}}.fig{{background:#fff;border-radius:10px;padding:14px 18px;min-width:170px;box-shadow:0 1px 3px #0002}}
.fig b{{display:block;font-size:26px}}.fig span{{color:#5a6478}}
.card{{background:#fff;border-radius:10px;padding:16px 20px;margin:0 0 18px;box-shadow:0 1px 3px #0002}}ul{{margin:6px 0 0;padding-left:20px}}
table{{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px #0002;margin:0 0 18px}}
th,td{{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid #e6e9f0}}
thead th{{background:#e9edf5;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#44506a}}
td.id{{font-weight:600;color:#5a6478;white-space:nowrap}}code{{font:12px Consolas,monospace;color:#0b1f4b}}
td.ok{{color:#11703a}}td.bad{{background:#fde8ec;color:#b3122e}}td.na{{color:#999}}
@page{{size:A4 landscape;margin:12mm}}@media print{{body{{background:#fff;font-size:11px;-webkit-print-color-adjust:exact;print-color-adjust:exact}}main{{max-width:none;padding:12px 0 0}}header{{padding:14px 18px}}.card,.fig,table{{box-shadow:none;border:1px solid #dde2ea}}tr{{break-inside:avoid}}thead{{display:table-header-group}}}}
</style></head><body><header><h1>ALTO mission simulator random-value testing</h1>
<p>{n} missions with random settings · seed {a.seed} · base mission: an ALTO Argo mission command file</p></header><main>
<div class="figs">
<div class="fig"><b>{n}</b><span>random missions</span></div>
<div class="fig"><b>{len(danger)}</b><span>had to raise an alarm</span></div>
<div class="fig"><b>{sum(len(c['want']) for c in cases)}</b><span>alarms expected in all</span></div>
<div class="fig"><b>{len(bad)}</b><span>failed (missed, crashed or disagreed)</span></div>
<div class="fig"><b>{'yes' if page_done else 'not run'}</b><span>page checked too</span></div>
</div>
<div class="card"><b>How it works.</b> Each mission is the base mission with 1 to 4 settings changed to random values: anywhere in
alamo-cmd's range, right at an alarm's threshold (one under, on, one over), at a park or profile depth, or, in about 1 in 10
missions, an unreadable value such as <code>2l00</code>. The test works out on its own, from the alarm rules in
ALTO_MISSION_SIM_README.md, which red alarms each mission must raise, then checks that the simulator raises every one. A case
fails if an alarm is missed, the checker crashes or hangs, or the simulated float goes past 2100 dbar with no alarm.
{'On the page, each change went through the page's edit handler, the code its edit boxes call when you type a value; the page had to raise the same alarms, and the mission file it saved had to give the same alarms again.' if page_done else 'The page was not run for this report.'}
The longest single check took {slow:.1f} s.</div>
<h2>By alarm</h2>
<table><thead><tr><th>#</th><th>Alarm</th><th>Missions that needed it</th><th>alto_mission_sim.py</th><th>alto_mission_sim.html</th><th>Raised with no rule needing it</th></tr></thead><tbody>{rows}</tbody></table>
<p>"Raised with no rule needing it" counts alarms the simulator gave where this test's rules didn't ask for one: these are not
failures (the simulator's own rules can see more, for example which phases actually run), but are listed so they can be checked.</p>
<h2>Missions</h2>
<p>Every failure, then the first 40 missions that had to raise an alarm and the first 10 that didn't.</p>
<table><thead><tr><th>#</th><th>Settings changed</th><th>Must raise</th><th>Python raised</th>{'<th>Page raised</th>' if page_done else ''}<th>Result</th></tr></thead><tbody>{srows}</tbody></table>
</main></body></html>""", encoding="utf-8")


if __name__ == "__main__":
    main()
