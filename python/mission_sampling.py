"""Sampling scheme of an MRV ALTO/ALAMO mission: where and how often the float samples in one dive cycle.

Used by alto_mission_sim.py for the "Sampling scheme" text section and the schematic on the HTML page.
`p` is alto_mission_sim.Params. Counts are estimates from the settings (constant speeds, ideal ocean), the
same model as the simulator.

    Descent   time series stored every DDD dbar or DDT seconds, whichever comes first (DSI = wake-up)
    Park      one sample every PSI, stored every PDT; park seeks every PST
    Ascent    the CTD profile, binned by the CPB/CPN/CPP table from the profile start up to CTF;
              raw samples above CRD when CRD/CRS are set or CST is raw; plus a pressure time series
              every ADD dbar or ADT seconds
    Surface   surface CTD for SPT seconds at SSI
"""

from __future__ import annotations

import html


def ctd_zones(p, bottom: float, up_dbar_s: float, sensor: str = "rbr") -> list[dict]:
    """CTD profile zones from `bottom` up: [{deep, shallow, bin, period_s, records, label, extra}].

    The manual: CTF is used only by Sea-Bird sensors, so an RBR profile runs to the surface. CST 2 = raw,
    3 = bins plus raw (firmware 10.x). CRD/CRS raw samples from CRD up are listed as extra zones."""
    if not p.get("CPS", default=1):
        return []
    top = float(p.get("CTF", default=2.0)) if sensor == "seabird" else 0.0
    if bottom <= top:
        return []
    table = p.ctd_table()
    cst = p.get("CST", default=1)
    csp = float(p.get("CSP", default=1000)) / 1000.0

    def raw(label="raw every {:g} s", extra=False):
        return {"deep": bottom, "shallow": top, "bin": 0.0, "period_s": csp, "extra": extra,
                "records": int((bottom - top) / up_dbar_s / csp), "label": label.format(csp)}
    if cst == 2 or not table:
        return [raw()]
    zones = []
    for i, (bound, binsz, per) in enumerate(table):
        lo = table[i + 1][0] if i + 1 < len(table) else top
        deep, shallow = min(bottom, bound), max(lo, top)
        if deep <= shallow:
            continue
        span = deep - shallow
        if binsz > 0:
            n, label = int(span / binsz), f"{binsz:g} dbar bins"
        else:
            n, label = int(span / up_dbar_s / (per / 1000.0)), f"unbinned, every {per / 1000:g} s"
        zones.append({"deep": deep, "shallow": shallow, "bin": binsz, "period_s": per / 1000.0,
                      "records": n, "label": label, "extra": False})
    if cst == 3:
        zones.append(raw("plus raw samples every {:g} s", extra=True))
    crd, crs = float(p.get("CRD", default=50)), int(p.get("CRS", default=0) or 0)
    if crs > 0 and crd > top:
        deep = min(crd, bottom)
        zones.append({"deep": deep, "shallow": top, "bin": 0.0, "period_s": csp, "extra": True,
                      "records": min(crs, int((deep - top) / up_dbar_s / csp)),
                      "label": f"raw from CRD {crd:g} (up to CRS {crs})"})
    return zones


def cycle_sampling(p, c, up: float, sensor: str = "rbr") -> dict:
    """Everything the float samples in cycle `c` (an alto_mission_sim.Cycle)."""
    def every(dbar_code, s_code, depth_span, secs):
        dd, dt = float(p.get(dbar_code, default=0) or 0), float(p.get(s_code, default=0) or 0)
        n = (depth_span / dd if dd else 0) + (secs / dt if dt else 0)
        return {"dbar": dd, "s": dt, "secs": secs, "n": int(n)}

    psi = float(p.get("PSI", default=600000) or 0) / 1000.0
    pdt = float(p.get("PDT", default=0) or 0)
    spt, ssi = float(p.get("SPT", default=600) or 0), float(p.get("SSI", default=5000) or 0) / 1000.0
    return {
        "phase": c.phase, "park": c.park_depth, "profile": c.profile_depth,
        "descent": every("DDD", "DDT", c.park_depth, c.descend_s) | {"wake_s": float(p.get("DSI", default=5000) or 0) / 1000},
        "park_samples": {"every_s": psi, "n": c.park_samples, "hours": c.park_s / 3600, "seeks": c.park_seeks,
                         "pdt": pdt, "stored": int(c.park_s // pdt) if pdt > 0 else 0},
        "fall": c.profile_depth > c.park_depth + 0.5,
        "zones": c.zones,
        "ascent_ts": every("ADD", "ADT", c.profile_depth, c.profile_depth / up) | {"every_s": float(p.get("ASI", default=1000) or 0) / 1000},
        "surface": {"spt": spt, "ssi": ssi, "n": int(spt / ssi) if ssi > 0 else 0},
        "ctf": float(p.get("CTF", default=2.0)) if sensor == "seabird" else 0.0,
        "mds": float(p.get("MDS", default=2000)),
    }


def _dur(s: float) -> str:
    if s >= 3600:
        return f"{s / 3600:.3g} h"
    if s >= 60:
        return f"{s / 60:.3g} min"
    return f"{s:g} s"


def sampling_text(schemes: list[dict]) -> list[str]:
    L = ["Sampling scheme (one cycle of each phase the float runs)"]
    for s in schemes:
        d, pk, a, sf = s["descent"], s["park_samples"], s["ascent_ts"], s["surface"]
        L.append(f"  Phase {s['phase']}: park {s['park']:g} dbar, profile from {s['profile']:g} dbar")
        L.append(f"    descent   ~{d['n']} stored samples (every {d['dbar']:g} dbar or {_dur(d['s'])}) over the "
                 f"{_dur(d['secs'])} descent state, wakes every {_dur(d['wake_s'])}")
        L.append(f"    park      {pk['n']} samples, every {_dur(pk['every_s'])} for {pk['hours']:.3g} h"
                 + (f", {pk['stored']} stored (PDT {_dur(pk['pdt'])})" if pk["pdt"] else "")
                 + (f", {pk['seeks']} park seeks" if pk["seeks"] else "") if pk["every_s"]
                 else "    park      no park samples (PSI 0)")
        if s["fall"]:
            L.append(f"    fall      {s['park']:g} -> {s['profile']:g} dbar before the profile")
        total = sum(z["records"] for z in s["zones"] if not z["extra"])
        L.append(f"    profile   {total} CTD records, {s['profile']:g} -> {s['ctf']:g} dbar:")
        for z in s["zones"]:
            L.append(f"              {'+ ' if z['extra'] else '  '}{z['deep']:>6g} -> {z['shallow']:<6g} dbar  {z['label']:<30} {z['records']:>5}")
        L.append(f"    ascent    ~{a['n']} pressure time-series points (every {a['dbar']:g} dbar or {_dur(a['s'])})")
        L.append(f"    surface   {sf['n']} surface CTD samples ({_dur(sf['spt'])} at {_dur(sf['ssi'])})" if sf["n"]
                 else "    surface   no surface CTD samples")
    return L


ZONE_COLORS = ["#2563eb", "#0891b2", "#7c3aed", "#db2777", "#ea580c"]


def sampling_svg(s: dict) -> str:
    """One schematic: depth down the page, columns for descent, park, ascent profile, surface."""
    W, H, top, bot, left = 640, 400, 46, 30, 64
    ymax = max(s["profile"], s["park"], 10.0) * 1.12
    Y = lambda d: top + (H - top - bot) * d / ymax  # noqa: E731
    cols = {"descent": 150, "park": 280, "profile": 430, "surface": 535}
    e = html.escape
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Sampling scheme, phase {s["phase"]}">']
    # sea surface and depth axis
    out.append(f'<rect x="{left}" y="{Y(0)}" width="{W - left - 10}" height="{Y(ymax) - Y(0)}" class="sea"/>')
    out.append(f'<line x1="{left}" x2="{W - 10}" y1="{Y(0)}" y2="{Y(0)}" class="surf"/>')
    for i in range(6):
        d = ymax * i / 5
        out.append(f'<text x="{left - 6}" y="{Y(d) + 4:.1f}" text-anchor="end">{d:.0f}</text>')
    out.append(f'<text x="14" y="{(H + top) / 2}" transform="rotate(-90 14 {(H + top) / 2})" text-anchor="middle">pressure (dbar)</text>')
    for name, x in cols.items():
        out.append(f'<text x="{x}" y="18" text-anchor="middle" class="h">{name.capitalize()}</text>')
    # reference lines
    for depth, label in ((s["park"], f"park {s['park']:g}"), (s["ctf"], f"CTF {s['ctf']:g}")):
        out.append(f'<line x1="{left}" x2="{W - 10}" y1="{Y(depth):.1f}" y2="{Y(depth):.1f}" class="ref"/>'
                   f'<text x="{W - 12}" y="{Y(depth) - 3:.1f}" text-anchor="end" class="small">{e(label)} dbar</text>')
    if s["mds"] <= ymax:
        out.append(f'<line x1="{left}" x2="{W - 10}" y1="{Y(s["mds"]):.1f}" y2="{Y(s["mds"]):.1f}" class="mds"/>'
                   f'<text x="{W - 12}" y="{Y(s["mds"]) - 3:.1f}" text-anchor="end" class="small">MDS bailout {s["mds"]:g}</text>')
    # descent: arrow with tick per stored-sample spacing
    x, d = cols["descent"], s["descent"]
    out.append(f'<line x1="{x}" x2="{x}" y1="{Y(0)}" y2="{Y(s["park"]) - 6:.1f}" class="path" marker-end="url(#arr)"/>')
    if d["dbar"]:
        step = d["dbar"] * max(1, int(s["park"] / d["dbar"] / 25))
        k = step
        while k < s["park"]:
            out.append(f'<line x1="{x - 5}" x2="{x + 5}" y1="{Y(k):.1f}" y2="{Y(k):.1f}" class="tick"/>')
            k += step
    out.append(f'<text x="{x + 10}" y="{Y(s["park"] / 2):.1f}" class="small">~{d["n"]} samples</text>'
               f'<text x="{x + 10}" y="{Y(s["park"] / 2) + 13:.1f}" class="small">every {d["dbar"]:g} dbar / {_dur(d["s"])}</text>'
               f'<text x="{x + 10}" y="{Y(s["park"] / 2) + 26:.1f}" class="small">descent state {_dur(d["secs"])}</text>')
    # park: band with dots
    x, pk = cols["park"], s["park_samples"]
    out.append(f'<line x1="{x - 55}" x2="{x + 55}" y1="{Y(s["park"]):.1f}" y2="{Y(s["park"]):.1f}" class="parkline"/>')
    n = min(pk["n"], 20)
    for i in range(n):
        out.append(f'<circle cx="{x - 50 + 100 * (i + 0.5) / n:.1f}" cy="{Y(s["park"]):.1f}" r="3" class="dot"/>')
    label = f"{pk['n']} samples, every {_dur(pk['every_s'])}" if pk["every_s"] else "no park samples"
    seeks_txt = f", {pk['seeks']} seeks" if pk["seeks"] else ""
    out.append(f'<text x="{x}" y="{Y(s["park"]) + 18:.1f}" text-anchor="middle" class="small">{e(label)}</text>'
               f'<text x="{x}" y="{Y(s["park"]) + 31:.1f}" text-anchor="middle" class="small">for {pk["hours"]:.3g} h'
               f'{seeks_txt}</text>'
               + (f'<text x="{x}" y="{Y(s["park"]) + 44:.1f}" text-anchor="middle" class="small">{pk["stored"]} stored (PDT {_dur(pk["pdt"])})</text>' if pk["pdt"] else ""))
    if s["fall"]:
        out.append(f'<line x1="{x + 60}" x2="{cols["profile"] - 30}" y1="{Y(s["park"]):.1f}" y2="{Y(s["profile"]):.1f}" class="path" marker-end="url(#arr)"/>'
                   f'<text x="{(x + cols["profile"]) / 2}" y="{Y((s["park"] + s["profile"]) / 2) - 6:.1f}" text-anchor="middle" class="small">fall to {s["profile"]:g}</text>')
    # profile: coloured zones
    x = cols["profile"]
    for i, z in enumerate(z for z in s["zones"] if z["extra"]):
        out.append(f'<rect x="{x - 62 - 12 * i}" y="{Y(z["shallow"]):.1f}" width="8" height="{max(Y(z["deep"]) - Y(z["shallow"]), 1.5):.1f}" '
                   f'fill="none" stroke="#ea580c" stroke-dasharray="3 2"><title>{z["deep"]:g} to {z["shallow"]:g} dbar: '
                   f'{e(z["label"])}, {z["records"]} records</title></rect>')
    for i, z in enumerate(z for z in s["zones"] if not z["extra"]):
        c = ZONE_COLORS[i % len(ZONE_COLORS)]
        y0, y1 = Y(z["shallow"]), Y(z["deep"])
        out.append(f'<rect x="{x - 14}" y="{y0:.1f}" width="28" height="{max(y1 - y0, 1.5):.1f}" fill="{c}" opacity="0.85">'
                   f'<title>{z["deep"]:g} to {z["shallow"]:g} dbar: {e(z["label"])}, {z["records"]} records</title></rect>')
        ty = max((y0 + y1) / 2, y0 + 10)
        out.append(f'<text x="{x + 22}" y="{ty:.1f}" class="small" fill="{c}">{e(z["label"])}</text>'
                   f'<text x="{x + 22}" y="{ty + 12:.1f}" class="small">{z["records"]} records</text>')
    out.append(f'<line x1="{x - 24}" x2="{x - 24}" y1="{Y(s["profile"]):.1f}" y2="{Y(0) + 6:.1f}" class="path" marker-end="url(#arr)"/>')
    total = sum(z["records"] for z in s["zones"] if not z["extra"])
    for i, z in enumerate(z for z in s["zones"] if z["extra"]):
        out.append(f'<text x="{x}" y="{H - 24 - 13 * i}" text-anchor="middle" class="small" fill="#ea580c">'
                   f'+ {z["records"]} {e(z["label"])} (dashed)</text>')
    out.append(f'<text x="{x}" y="{H - 10}" text-anchor="middle" class="small">{total} CTD records; '
               f'time series ~{s["ascent_ts"]["n"]} pts</text>')
    # surface
    x, sf = cols["surface"], s["surface"]
    out.append(f'<circle cx="{x}" cy="{Y(0)}" r="6" class="dot"/>'
               f'<text x="{x}" y="{Y(0) + 20}" text-anchor="middle" class="small">{sf["n"]} CTD samples</text>'
               f'<text x="{x}" y="{Y(0) + 33}" text-anchor="middle" class="small">{_dur(sf["spt"])} at {_dur(sf["ssi"])}</text>'
               f'<text x="{x}" y="{Y(0) + 46}" text-anchor="middle" class="small">then GPS + Iridium</text>')
    out.append('<defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" '
               'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="arrow"/></marker></defs></svg>')
    return "".join(out)


SVG_CSS = """
.sea{fill:#eff6ff} .surf{stroke:#0ea5e9;stroke-width:2} .ref{stroke:#94a3b8;stroke-dasharray:4 3}
.mds{stroke:#dc2626;stroke-dasharray:6 3} .path{stroke:#475569;stroke-width:1.5;fill:none} .tick{stroke:#475569}
.parkline{stroke:#16a34a;stroke-width:3} .dot{fill:#16a34a} .arrow{fill:#475569}
svg text.h{font-size:13px;font-weight:600;fill:#1d2433} svg text.small{font-size:11px}
.schem{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:16px}
.schem h3{font-size:14px;margin:8px 0 2px}
@media (prefers-color-scheme:dark){.sea{fill:#0f1d2e} svg text.h{fill:#e6e8ec} .path,.tick{stroke:#94a3b8} .arrow{fill:#94a3b8}}
"""


def sampling_html(schemes: list[dict]) -> str:
    parts = ['<h2>Sampling scheme</h2><p>Where the float samples in one cycle of each phase it runs. '
             'Depth is down the page. Counts are estimates from the mission settings; hover a profile zone for detail.</p>',
             '<div class="schem">']
    for s in schemes:
        parts.append(f'<div><h3>Phase {s["phase"]}: park {s["park"]:g} dbar, profile from {s["profile"]:g} dbar</h3>'
                     f'{sampling_svg(s)}</div>')
    parts.append("</div>")
    return "".join(parts)
