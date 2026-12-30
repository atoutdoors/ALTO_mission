#!/usr/bin/env python3
"""alto_mission_sim.py: fly an MRV ALTO mission on the desk, the way the float would.

    python alto_mission_sim.py mission.txt                                    # a mission command file
    python alto_mission_sim.py baseline.json                                 # a baseline JSON
    python alto_mission_sim.py baseline.json --days 60 --out build/alto_mission_sim
        (--out writes <mission name>.csv and .html; the name is the file's name unless --name gives one)
    python alto_mission_sim.py console.log                                   # a raw MIC 0 console log works too

ALTO only: the float's limits are in FLOAT below. A version for another float type is a copy of this
file (and of alto_mission_sim.html) with its own FLOAT block and file names.

Input is a mission command file, a baseline JSON (from baseline_json.py) or a console transcript containing `MIC 0`.
Output: the phase plan, a cycle-by-cycle timeline, totals, warnings about settings that look wrong, and
(with --out) a CSV trajectory plus an HTML depth/time plot. Standard library only.

It's a KINEMATIC model of the mission logic in the ALAMO/S2-H User's Manual v3.6, not the firmware:
the same model as alto_mission_sim.html. It follows the start trigger, diagnostic dive, the staged
descent (DSD/DST, DFT, DCT, DCA seeks with DSW), park (PTD > PTH > PTO, park seeks), the fall to PFD,
ascent and the surface sequence, with constant speeds and an ideal ocean. Where the firmware's meaning of a setting is an assumption, the
assumption is named in ASSUMPTIONS below and printed with --assumptions. Use it to see what a mission
will do and when (cycle length, when each phase ends, depths reached, profile size), not to predict
buoyancy, energy or exact pump behaviour.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the helper modules sit beside this file

from mission_params import DEFAULT_UNITS, FACTORY, SECTIONS, SIM_USES, base_code, describe, manual_range  # noqa: E402
from mission_sampling import SVG_CSS, ctd_zones, cycle_sampling, sampling_html, sampling_text  # noqa: E402

ASSUMPTIONS = """\
Follows the mission state chapter of the ALAMO/S2-H User's Manual v3.6 (same model as alto_mission_sim.html).
Start
  - 'depth' (default): deployed, the float sinks at the descent speed; the mission starts at the first
    depth check (every MTT ms) that finds it deeper than MTD. 'timeout': nobody deploys it, it starts by
    itself after MTS seconds. MTC 0 turns the depth check off.
  - Diagnostic dive (mission 0): sink to DDP (or until DDS), return pump DDF, wait DDC, rise at ARR,
    surface sequence. DDB 1 skips it (firmware 10.x; not in the manual).
Cycle (phases chain through MNM/MNS; a next phase with MNM 0 or no settings isn't loaded: the float
logs an error and keeps running the current phase)
  - Descend: start stage (valve open) until deeper than DSD or DST runs out; fall stage: pump DFT;
    calibration stage: wait DCT; then, with DCM 1, DCA seeks each followed by a full DSW wait. Deeper
    than MDS during the calibration stage: straight to ascent. The float sinks at --descent-cms (default
    10) throughout; DRA is only the valve rate the seek calculation uses, not a sink speed.
  - Park: ends at PTD (one-time date/time) if set, else the next UTC hour set in PTH, else after PTO.
    With PSM 1 a park seek runs every PST, and its PSW wait is never cut short by PTO/PTH.
    Samples every PSI ms; stored every PDT s.
  - PFM 1: fall to PFD at the descent speed, cut off at PFT (PFV > 0 noted: it overrides the fall time).
  - Ascend at ARR cm/s to ASD.
  - CTD profile (CPS 1): bin-average per the CPB/CPN/CPP table (CPN in dbar/10 for RBR, dbar for
    Sea-Bird); CST 2 raw every CSP ms; CST 3 adds raw samples; CRD/CRS raw samples from CRD up (extra).
    CTF is the top of the profile for Sea-Bird only (the manual); RBR profiles go to the surface.
  - Surface: SSP, air assist (SAM 1, --air-min capped at SAO), GPS (--gps-min capped at SGT), surface
    CTD SPT, Iridium (--tx-min capped at SET), second GPS fix; all capped by SST when set.
Not modelled: buoyancy, oil volume and pump energy, currents, ice avoidance (ICM), beacon mode (SBM),
failed GPS/Iridium.
"""

MAX_EVENTS = 200_000


# ---------------------------------------------------------------- loading


PHASED = {"MNS", "MNM", "DTD", "DCT", "DFT", "DSD", "DST", "PFM", "PFD", "PFT", "PFV", "PTH", "PTO"}
# ice commands that take the season first (0 summer, 1 winter): ILT 1 150 is stored as ILT1
SEASONAL = {"ICD", "ICR", "ICA", "ICB", "ISS", "ILT", "IMT", "IUE", "ICO", "ICG"}
INDEXED = PHASED | SEASONAL
CTD_TABLE = {"CPB": ("ctd_prof_per_bound", 1, " dbar"), "CPN": ("ctd_prof_per_binsz", 10, " dbar"),
             "CPP": ("ctd_prof_per_samp", 1, " ms")}


def parse_command_file(text: str, sensor: str = "rbr") -> dict:
    """A mission command file as loaded onto the float: `CODE [index] value ; comment` per line.

    `MIC 99` (reset to defaults) and other MIC/XFS actions are skipped; settings the file doesn't
    give fall back to the manual's defaults. CPN is in dBar/10 for RBR sensors, dBar for Sea-Bird."""
    doc = {"parameters": {}, "other": {}, "firmware": "mission file", "commands": []}
    for raw in text.splitlines():
        line, _, comment = raw.partition(";")
        line = line.strip()
        if line:
            doc["commands"].append(line.split())
        um = re.match(r"\s*\[([^\]]+)\]\s*(.*)", comment)
        unit, desc = (um.group(1).strip(), um.group(2).strip()) if um else ("", comment.strip())
        parts = line.split()
        if not parts or not parts[0].isalpha() or parts[0].upper() in ("MIC", "XFS"):
            continue
        code, args = parts[0].upper(), parts[1:]
        if code in ("PTD", "MAT") and len(args) == 2:
            args = [" ".join(args)]
        if (code in INDEXED or code in CTD_TABLE) and len(args) != 2:
            doc["other"][line] = ""  # e.g. DST 750 without its phase: not a valid command, so not simulated
            continue
        if code in CTD_TABLE and len(args) == 2:
            try:
                ok = math.isfinite(float(args[1])) and re.fullmatch(r"[-+]?[0-9]+", args[0])
            except ValueError:
                ok = False
            if not ok:  # e.g. CPB 2100 nan: the float rejects it
                doc["other"][line] = ""
                continue
            name, div, unit = CTD_TABLE[code]
            if code == "CPN" and sensor == "seabird":
                div = 1
            doc["other"][f"{name}({code}) ({args[0]})"] = f"{float(args[1]) / div:g}{CTD_TABLE[code][2]}"
            continue
        if code in INDEXED and len(args) == 2:
            code, args = f"{code}{args[0]}", args[1:]
        if len(args) != 1:
            doc["other"][line] = ""
            continue
        v = args[0]
        try:
            val = int(v, 0) if v.lower().startswith("0x") else (float(v) if "." in v else int(v))
            entry = {"name": desc or code, "value": val}
            from mission_bounds import TABLE
            t = TABLE.get(code[:-1] if code[-1:].isdigit() and code[:-1] in INDEXED else code)
            if t and t[1] and t[2] and t[2][-1][1] not in ("F", "X", "B") and not re.fullmatch(r"[-+]?[0-9]+", v):
                doc["other"][line] = ""  # e.g. APS 14.9: alamo-cmd and the float take whole numbers only, so it is rejected
                continue
        except ValueError:
            from mission_bounds import TABLE
            t = TABLE.get(code[:-1] if code[-1:].isdigit() and code[:-1] in INDEXED else code)
            if t and t[1] and t[2] and t[2][-1][1] != "X":
                doc["other"][line] = ""  # e.g. MDS 2l00: the float rejects it, so it is not simulated
                continue
            entry = {"name": desc or code, "text": v}
        if unit:
            entry["unit"] = unit
        doc["parameters"][code] = entry
    if m := re.search(r"Version\s+(\S+)", text):
        doc["firmware"] = f"mission file v{m.group(1)}"
    return doc


def load_mission(path: Path, sensor: str = "rbr") -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".json":
        doc = json.loads(text)
    elif "mrv> MIC 0" not in text and "(MNM" not in text:
        doc = parse_command_file(text, sensor)
    else:
        from baseline_json import parse  # same parser the readiness tool uses for MIC 0

        doc = parse(text)
    if not doc.get("parameters"):
        raise SystemExit(f"{path}: no mission parameters found (expected a baseline JSON or a MIC 0 log)")
    return doc


class Params:
    def __init__(self, doc: dict):
        self.raw = doc["parameters"]
        self.other = doc.get("other", {})
        self.commands = doc.get("commands") or []

    def get(self, code: str, phase: int | None = None, default=None):
        for key in ([f"{code}{phase}"] if phase is not None else []) + [code]:
            if key in self.raw:
                e = self.raw[key]
                if "value" in e:
                    return e["value"]
                t = e.get("text", "")
                if t.lower().startswith("0x"):
                    return int(t.split()[0], 16)
                if "(" in t:  # enums like "bin averaging (1)"
                    try:
                        return int(t.rsplit("(", 1)[1].rstrip(")"))
                    except ValueError:
                        pass
                return t
        return default

    def phases(self) -> list[int]:
        return sorted(int(k[3:]) for k in self.raw if k.startswith("MNM") and k[3:].isdigit() and int(k[3:]) <= 2)

    def all_phases(self) -> list[int]:
        """Every phase the file sets anything for, not only those with MNM: a remote update such as DTD 1 2500
        on its own still changes phase 1 on the float, so the alarms check it."""
        return sorted({int(k[3:]) for k in self.raw if k[:3] in PHASED and k[3:].isdigit() and int(k[3:]) <= 2})

    def seasons(self, code: str, default=None) -> list:
        """The value of a season-first ice command for each season (0 summer, 1 winter)."""
        return [self.get(code, s, default) for s in (0, 1)]

    def ctd_table(self) -> list[tuple[float, float, int]]:
        """[(bound dbar, bin size dbar, sample period ms)] deepest first, from 'other'."""
        rows = {}
        for k, v in self.other.items():
            for tag, col in (("CPB", 0), ("CPN", 1), ("CPP", 2)):
                if f"({tag})" in k:
                    idx = k.rsplit("(", 1)[1].rstrip(")").strip()
                    rows.setdefault(idx, [None, None, None])[col] = float(str(v).split()[0])
        out = [(r[0], r[1] or 0.0, int(r[2] or 1000)) for r in rows.values() if r[0] is not None]
        return sorted(out, reverse=True)


# ---------------------------------------------------------------- simulation


@dataclass
class Event:
    t: datetime
    depth: float
    kind: str
    note: str = ""


@dataclass
class Cycle:
    number: int  # overall profile number (1-based); 0 = diagnostic dive
    phase: int  # -1 = diagnostic dive
    phase_cycle: int  # MPC within the phase (1-based)
    start: datetime
    park_depth: float = 0.0
    profile_depth: float = 0.0
    park_s: float = 0.0
    park_samples: int = 0
    park_seeks: int = 0
    descend_s: float = 0.0
    ctd_records: int = 0
    zones: list = field(default_factory=list)
    surface_at: datetime | None = None
    end: datetime | None = None
    diag: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600


class Simulator:
    """Port of simulate() in alto_mission_sim.html: time is kept in seconds since the start; the float drifts
    toward `mov` (target depth, speed) while timed stages pass."""

    def __init__(self, p: Params, a: argparse.Namespace):
        self.p, self.a = p, a
        self.events: list[Event] = []
        self.cycles: list[Cycle] = []
        self.warnings: list[str] = []
        self.t0 = a.start_time
        self.s = 0.0  # seconds since start
        self.depth = 0.0
        self.mov = None  # (to, speed, kind, note)
        self.mds = float(p.get("MDS", default=2000.0))
        self.down = max(a.descent_cms, 0.01) / 100.0  # dbar/s (1 dbar ~ 1 m)
        self.up = max(float(p.get("ARR", default=10)), 0.01) / 100.0

    @property
    def t(self) -> datetime:
        return self.t0 + timedelta(seconds=self.s)

    # -- helpers
    def log(self, kind: str, note: str = "") -> None:
        self.events.append(Event(self.t, round(self.depth, 2), kind, note))
        if len(self.events) > MAX_EVENTS:
            raise SystemExit("too many events: shorten --days / --cycles")

    def go(self, to: float, speed: float, kind: str, note: str = "") -> None:
        self.mov = None if abs(to - self.depth) < 1e-9 else (to, speed, kind, note)

    def pass_(self, dt: float) -> None:
        """Let dt seconds pass while the float keeps moving toward mov (logs the moment it arrives)."""
        if dt <= 0:
            return
        if self.mov:
            to, v, kind, note = self.mov
            need = abs(to - self.depth) / v
            if need <= dt:
                self.s += need
                self.depth = to
                self.log(kind, note)
                dt -= need
                self.mov = None
            else:
                self.depth += (1 if to > self.depth else -1) * v * dt
                self.s += dt
                return
        self.s += dt

    def time_to(self, d: float) -> float:
        if self.depth >= d:
            return 0.0
        if not self.mov or self.mov[0] < d:
            return float("inf")
        return (d - self.depth) / self.mov[1]

    def stage(self, dt: float, kind: str, note: str = "") -> None:
        self.pass_(dt)
        self.log(kind, note)

    def surface(self, c: Cycle) -> None:
        p, a = self.p, self.a
        sst = float(p.get("SST", default=0) or 0) or float("inf")
        s0 = self.s
        steps = [("SSP", float(p.get("SSP", default=20)), "profiling and pumping at the surface (SSP)"),
                 ("air", min(a.air_min * 60, float(p.get("SAO", default=1080))) if p.get("SAM", default=1) else 0,
                  "air bladder assist"),
                 ("gps", min(a.gps_min, float(p.get("SGT", default=15))) * 60, "GPS fix"),
                 ("SPT", float(p.get("SPT", default=600)), "surface CTD samples (SPT)"),
                 ("tx", min(a.tx_min, float(p.get("SET", default=15))) * 60, "Iridium"),
                 ("gps2", min(a.gps_min, float(p.get("SGT", default=15))) * 60, "second GPS fix")]
        for k, dt, label in steps:
            left = sst - (self.s - s0)
            if left <= 0:
                c.notes.append(f"surface stay cut off by SST {p.get('SST')} s")
                break
            if dt > 0:
                self.stage(min(dt, left), "surf-" + k, label)

    # -- the mission
    def run(self) -> None:
        p, a = self.p, self.a
        phases = p.phases()
        if not phases:  # a partial file (a remote update): nothing to simulate, but the alarms still run
            self.warnings.append("the mission has no MNM settings, so there are no dive cycles")
            return
        self.log("power-up", "built-in test, then waiting for the start trigger")
        mts, mtd = float(p.get("MTS", default=86400)), float(p.get("MTD", default=10))
        mtt = max(float(p.get("MTT", default=30000)) / 1000, 1)
        if a.start == "timeout" or not p.get("MTC", default=1):
            self.stage(mts, "mission-start", f"MTS {mts:.0f} s ran out: diagnostic dive and mission start")
        else:
            self.pass_(a.deploy_delay * 60)
            self.go(mtd + 0.5, self.down, "at-trigger", f"deeper than MTD {mtd:g} dbar")
            self.pass_(self.time_to(mtd + 0.5))
            wait = math.ceil(self.s / mtt) * mtt - self.s
            self.mov = None
            self.stage(wait, "mission-start", f"depth check (every MTT {mtt:g} s) sees MTD {mtd:g} dbar: "
                                              "diagnostic dive and mission start")
        # diagnostic dive (mission 0)
        if p.get("DDB", default=0) != 1:
            c = Cycle(0, -1, 0, self.t, diag=True)
            ddp, dds = float(p.get("DDP", default=100)), float(p.get("DDS", default=3600))
            self.go(max(ddp, self.depth), self.down, "diag-ddp", f"reached DDP {ddp:g} dbar")
            reach = self.time_to(ddp)
            self.stage(min(reach, dds), "diag-pump-on",
                       f"DDP {ddp:g} dbar: return pump on" if reach <= dds else f"DDS {dds:g} s: return pump on")
            self.mov = None
            self.stage(float(p.get("DDF", default=300)), "diag-pump-off", "return pump (DDF) done")
            if p.get("DDC", default=0):
                self.stage(float(p.get("DDC")), "diag-wait", "DDC wait")
            c.park_depth = c.profile_depth = self.depth
            self.go(0, self.up, "surfaced", "diagnostic dive back at the surface")
            self.pass_(self.depth / self.up)
            self.depth = 0.0
            c.surface_at = self.t
            self.surface(c)
            c.end = self.t
            self.cycles.append(c)

        end_s = a.days * 86400
        phase = int(p.get("MPS", default=0))
        if phase not in phases:
            self.warnings.append(f"MPS {phase} has no phase settings: starting in phase {phases[0]}")
            phase = phases[0]
        mpc, n = 0, 0
        self.ptd_used = False
        while self.s < end_s and n < a.cycles:
            if mpc >= int(p.get("MNM", phase, 1)):
                nxt = int(p.get("MNS", phase, phase))
                if nxt not in phases or int(p.get("MNM", nxt, 0)) == 0:
                    w = (f"phase {nxt} can't be loaded ({'MNM is 0' if nxt in phases else 'no settings'}): "
                         f"the float logs an error and keeps running phase {phase}")
                    if w not in self.warnings:
                        self.warnings.append(w)
                else:
                    self.log("phase-change", f"phase {phase} done after {mpc} cycles, loading phase {nxt}")
                    phase = nxt
                mpc = 0
            n += 1
            mpc += 1
            c = self.one_cycle(n, phase, mpc)
            self.cycles.append(c)
            gap = c.hours / 24 if c.end else 0
            if gap > 30 and not any(x.startswith("no contact") for x in self.warnings):
                self.warnings.append(f"no contact for {gap:.0f} days: a phase {phase} cycle lasts that long, and the "
                                     "float only hears remote commands at the surface")
            if (c.end - c.start).total_seconds() < 1:
                self.warnings.append("a dive cycle takes no time: check the timeouts and speeds")
                break
        self.log("sim-end", f"stopped ({'--days' if self.s >= end_s else '--cycles'} limit)")

    def one_cycle(self, n: int, ph: int, mpc: int) -> Cycle:
        p = self.p
        c = Cycle(n, ph, mpc, self.t)
        s0 = self.s
        self.log("descend", f"dive {n}: phase {ph}, cycle {mpc}")
        # Descend: start stage, fall stage, calibration stage + seeks (MDS bailout)
        dtd, dsd, dst = float(p.get("DTD", ph, 300)), float(p.get("DSD", ph, 20)), float(p.get("DST", ph, 1200))
        self.go(dtd, self.down, "at-park", f"reached park pressure {dtd:g} dbar")
        reach = self.time_to(dsd)
        self.stage(min(reach, dst), "start-stage",
                   f"DSD {dsd:g} dbar passed: fall pump on" if reach <= dst else f"DST {dst:g} s ran out: fall pump on")
        dft = float(p.get("DFT", ph, 85))
        self.stage(dft, "fall-stage", f"fall pump (DFT {dft:g} s) done")
        calib = float(p.get("DCT", ph, 10800))
        seeks = int(p.get("DCA", default=3)) if p.get("DCM", default=1) else 0
        dsw = float(p.get("DSW", default=3600))
        bail = False
        if dtd > self.mds and self.time_to(self.mds) < calib + seeks * dsw:
            self.pass_(self.time_to(self.mds))
            self.log("bailout", f"deeper than MDS {self.mds:g} dbar: straight to ascent")
            self.mov, bail = None, True
            c.notes.append(f"DTD{ph} {dtd:g} is deeper than MDS {self.mds:g}: the float bails out to ascent at MDS")
        else:
            self.stage(calib, "calibration", f"calibration wait (DCT {calib:g} s) done")
            for k in range(1, seeks + 1):
                self.stage(dsw, "seek", f"descent seek {k} of {seeks} + DSW wait")
        c.descend_s = self.s - s0
        if self.mov and not bail:
            c.notes.append(f"still sinking at the end of the descent ({self.depth:.0f} of {dtd:g} dbar): "
                           "the descent speed is too slow for these timeouts")
        # Park
        c.park_depth = self.depth
        p0 = self.s
        if not bail:
            pto, mask = float(p.get("PTO", ph, 0)), int(p.get("PTH", ph, 0) or 0)
            ptd = parse_ptd(p.get("PTD", default=0))
            now = self.t0 + timedelta(seconds=self.s)
            if ptd and not self.ptd_used and ptd > now:
                end, why = (ptd - self.t0).total_seconds(), "PTD date/time"
                self.ptd_used = True
            elif mask:
                end, why = (next_masked_hour(now, mask) - self.t0).total_seconds(), f"PTH{ph} hour"
            else:
                end, why = self.s + pto, f"PTO{ph} {pto:g} s"
            if p.get("PSM", default=1) and float(p.get("PST", default=3600)) > 0:
                pst, psw = float(p.get("PST", default=3600)), float(p.get("PSW", default=1300))
                k = self.s + pst
                while k < end and c.park_seeks < 10000:
                    c.park_seeks += 1
                    if k + psw > end:
                        end, why = k + psw, why + ", then the last park seek's PSW wait"
                    k += pst
            self.stage(end - self.s, "park-end", f"left park ({why}); {c.park_seeks} park seeks")
        c.park_s = self.s - p0
        c.park_depth = min(c.park_depth, self.depth) or self.depth
        psi = float(p.get("PSI", default=600000)) / 1000
        c.park_samples = int(c.park_s // psi) if psi > 0 else 0
        # optional fall to profile pressure
        pfd = float(p.get("PFD", ph, 0))
        if not bail and int(p.get("PFM", ph, 0)) == 1 and pfd > self.depth:
            pft = float(p.get("PFT", ph, 3600))
            hit = pfd >= self.mds
            tgt = self.mds if hit else pfd
            self.go(tgt, self.down, "at-profile-depth", f"reached profile pressure {pfd:g} dbar")
            need = self.time_to(tgt)
            if hit and need <= pft:
                self.pass_(need)
                self.log("bailout", f"deeper than MDS {self.mds:g} dbar during the fall to PFD{ph}: straight to ascent")
                c.notes.append(f"PFD{ph} {pfd:g} is not shallower than MDS {self.mds:g}: the fall bails out at MDS")
            elif need > pft:
                self.pass_(pft)
                self.log("fall-timeout", f"PFT{ph} {pft:g} s ran out at {self.depth:.0f} dbar")
                c.notes.append(f"PFD{ph} {pfd:g} not reached within PFT{ph} {pft:g} s: profile from {self.depth:.0f} dbar")
            else:
                self.pass_(need)
        self.mov = None
        c.profile_depth = self.depth
        c.zones = ctd_zones(p, c.profile_depth, self.up, self.a.sensor)
        c.ctd_records = sum(z["records"] for z in c.zones if not z.get("extra"))
        # Ascend
        asd = float(p.get("ASD", default=2))
        top = min(asd, self.depth)
        self.go(top, self.up, "surfaced", "")
        self.pass_(abs(self.depth - top) / self.up + 1e-9)
        self.depth = 0.0
        if self.events[-1].kind != "surfaced":
            self.log("surfaced")
        e = self.events[-1]
        e.depth, e.note = 0.0, f"profile {c.profile_depth:.0f} dbar to the surface, about {c.ctd_records} CTD records"
        c.surface_at = self.t
        self.surface(c)
        c.end = self.t
        return c


def parse_ptd(v) -> datetime | None:
    m = re.match(r"^(\d{4})(\d{2})(\d{2})\s+(\d{2})(\d{2})(\d{2})$", str(v or "").strip())
    return datetime(*map(int, m.groups()), tzinfo=timezone.utc) if m else None


def next_masked_hour(t: datetime, mask: int) -> datetime:
    """First whole UTC hour strictly after t whose bit is set in the 24-bit mask."""
    cand = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for _ in range(48):
        if mask >> cand.hour & 1:
            return cand
        cand += timedelta(hours=1)
    return t


def schemes(sim: "Simulator") -> list[dict]:
    """One sampling scheme per phase the float ran, from that phase's last (steady-state) cycle."""
    last = {}
    for c in sim.cycles:
        if not c.diag:
            last[c.phase] = c
    return [cycle_sampling(sim.p, c, sim.up, sim.a.sensor) for c in last.values()]


# ---------------------------------------------------------------- checks and report


def param_rows(p: Params) -> list[dict]:
    """Every parameter in the mission, plus settings the simulator needs that the mission leaves out."""
    rows = []
    for code, e in p.raw.items():
        section, meaning = describe(code, e.get("name", ""))
        val = e.get("text", e.get("value"))
        unit = e.get("unit") or DEFAULT_UNITS.get(base_code(code)[0], "")
        rows.append({"section": section, "code": code, "value": f"{val}{' ' + unit if unit else ''}",
                     "meaning": meaning + (" [factory-set: do not use]" if base_code(code)[0] in FACTORY else ""),
                     "sim": "used" if base_code(code)[0] in SIM_USES else ""})
    for label, val in p.other.items():
        m = re.search(r"\((CP[BNP])\)\s*\((\d+)\)", label)
        if m:
            section, meaning = describe(m.group(1))
            rows.append({"section": section, "code": f"{m.group(1)} {m.group(2)}", "value": str(val),
                         "meaning": f"{meaning} (period {m.group(2)})", "sim": "used"})
        elif val != "" or label:
            code = (re.search(r"\(([A-Z]{3}[^)]*)\)", label) or [None, label])[1]
            rows.append({"section": describe(code.split()[0].split("-")[0])[0] if code else "Other",
                         "code": code, "value": str(val), "meaning": label.split("(")[0].replace("_", " ").strip(),
                         "sim": ""})
    have = {base_code(r["code"].split()[0])[0] for r in rows}
    for code, assumed in SIM_USES.items():
        if code not in have and assumed:
            section, meaning = describe(code)
            rows.append({"section": section, "code": code, "value": "(not set)", "meaning": meaning,
                         "sim": f"not in mission: sim assumes {assumed}"})
    order = {s: i for i, s in enumerate(SECTIONS)}
    natural = lambda c: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", c)]  # noqa: E731
    return sorted(rows, key=lambda r: (order.get(r["section"], 99), natural(r["code"])))


def param_text(rows: list[dict]) -> list[str]:
    L, section = ["Mission parameters  (* = used by the simulator)"], None
    for r in rows:
        if r["section"] != section:
            section = r["section"]
            L.append(f"  {section}")
        mark = "*" if r["sim"] else " "
        extra = f"  [{r['sim']}]" if r["sim"] not in ("", "used") else ""
        L.append(f"   {mark}{r['code']:<7} {r['value']:<22} {r['meaning']}{extra}")
    return L


# ---------------------------------------------------------------- the float: ALTO
# Everything specific to the float type is here (the page has the same block, const FLOAT).
FLOAT = {
    "type": "ALTO",
    "rated": 2000,        # dbar, rated depth (ALAMO/ALTO piloting guide)
    "max_mds": 2100,      # dbar, deepest MDS allowed: up to 2100 for an ALTO (WHOI float group)
    "apm_default": 2400,  # s, maximum ascent pump time (manual v3.6 S2-H default; what ALTO missions use)
    "aps_rec": 100,       # s, first ascent pump MRV recommends for an ALTO near 2000 m (piloting guide)
}


SEASON = ("summer", "winter")


def ilt_text(p: Params) -> str:
    """ILT for each season: '180' or '180 (summer) / 1000 (winter)'."""
    v = [float(x) for x in p.seasons("ILT", 180)]
    return f"{v[0]:g}" if v[0] == v[1] else f"{v[0]:g} (summer) / {v[1]:g} (winter)"


def alarms(p: Params, a, ran: set | None = None) -> list[dict]:
    """Settings that make the float fail (red alarms, same as the page): [{title, items, why}]."""
    out, phases = [], p.all_phases()
    mds, rated, fl = float(p.get("MDS", default=2000)), FLOAT["rated"], FLOAT["type"]
    note = (lambda ph: "" if ran is None or ph in ran else " (this phase doesn't run in this simulation, but would fail if it did)")
    bad = [(ph, "DTD", float(p.get("DTD", ph, 300))) for ph in phases if mds <= float(p.get("DTD", ph, 300))]
    bad += [(ph, "PFD", float(p.get("PFD", ph, 0))) for ph in phases
            if int(p.get("PFM", ph, 0)) == 1 and mds <= float(p.get("PFD", ph, 0))]
    if bad:
        out.append({"title": "MDS is not deeper than the park or profile depth: the float bails out every cycle",
                    "items": [f"Phase {ph}: {k}{ph} {v:g} dbar {'equals' if v == mds else 'is deeper than'} MDS {mds:g} dbar{note(ph)}"
                              for ph, k, v in bad],
                    "why": "During the descent the float checks MDS after the fall pump. As soon as it is deeper than MDS it "
                           "aborts straight to ascent, so it never finishes the descent, never parks, and every cycle of "
                           "these phases bails out. With PFD at or below MDS the fall to the profile depth hits MDS "
                           "and aborts the same way. The piloting guide: DTD should always be less than MDS. Set MDS deeper "
                           "than every DTD (and PFD), or make DTD shallower."})
    items = ([f"MDS {mds:g} dbar is deeper than the {FLOAT['max_mds']:g} dbar allowed for the {fl} (rated {rated:g} dbar)"]
             if mds > FLOAT["max_mds"] else [])
    for ph in phases:
        dtd, pfd = float(p.get("DTD", ph, 300)), float(p.get("PFD", ph, 0))
        if dtd > rated:
            items.append(f"DTD{ph} {dtd:g} dbar is deeper than the rated {rated:g} dbar{note(ph)}")
        if int(p.get("PFM", ph, 0)) == 1 and pfd > rated:
            items.append(f"PFD{ph} {pfd:g} dbar (PFM{ph} 1) is deeper than the rated {rated:g} dbar{note(ph)}")
    if not int(p.get("DDB", default=0) or 0) and float(p.get("DDP", default=100)) > rated:
        items.append(f"DDP {float(p.get('DDP')):g} dbar: the diagnostic dive goes deeper than the rated {rated:g} dbar")
    if float(p.get("MTD", default=10)) > rated:
        items.append(f"MTD {float(p.get('MTD')):g} dbar: the start trigger is deeper than the rated {rated:g} dbar")
    if items:
        out.append({"title": f"Deeper than the {fl} is rated for", "items": items,
                    "why": "MDS is the safety limit that keeps the float above its rated depth: 2000 dbar for an ALTO "
                           "(ALAMO/ALTO piloting guide: to avoid loss of float, it is important to be sure that MDS is set "
                           f"correctly). MDS may go to {FLOAT['max_mds']:g} dbar; park and profile depths must stay within "
                           f"the rated {rated:g} dbar."})
    sst = float(p.get("SST", default=0) or 0)
    if sst > 0:
        air = float(p.get("SAO", default=1080)) if p.get("SAM", default=1) else 0
        ssp, sgt, spt = float(p.get("SSP", default=20)), float(p.get("SGT", default=15)) * 60, float(p.get("SPT", default=600))
        before = ssp + air + sgt + spt
        if sst < before:
            out.append({"title": "The surface stay ends before Iridium starts: no data would be sent",
                        "items": [f"SST {sst:g} s is shorter than SSP {ssp:g} + air assist {air:g} + GPS timeout {sgt:g} "
                                  f"+ SPT {spt:g} = {before:g} s"],
                        "why": "The surface sequence is SSP, air assist, GPS, surface CTD samples (SPT), then Iridium. If "
                               "each step runs to its timeout, the surface stay (SST) is over before the float transmits. "
                               "Make SST longer or the earlier timeouts shorter."})
    if p.commands:
        check_commands(p.commands)
        if check_commands.arg_count:
            out.insert(0, {"title": "Commands the float won't take as meant: wrong number of arguments or unreadable values",
                           "items": check_commands.arg_count,
                           "why": "Each command needs exactly the arguments in the ALAMO/ALTO Deployment and Piloting Guide: "
                                  "a phase setting takes the phase first (DST 0 750, not DST 750), a mission-wide one takes "
                                  "the value alone (MDS 2100), and each value must be a number in the form alamo-cmd expects "
                                  "(MDS 2100, not MDS 2l00). Older firmware (User Manual v2.2) had no phase argument; v10.x "
                                  "missions do. alamo-cmd warns about these lines, and the simulation ignores them, so the "
                                  "float keeps whatever value it had before."})
    mtd = float(p.get("MTD", default=10))
    if mtd >= mds:
        out.append({"title": "The start trigger is not shallower than MDS",
                    "items": [f"MTD {mtd:g} dbar {'equals' if mtd == mds else 'is deeper than'} MDS {mds:g} dbar"],
                    "why": "After the self-test the float sinks and waits until it is deeper than MTD before it starts its "
                           "mission. With MTD at or below MDS it has to sink past its bailout depth first (or never "
                           "gets there and waits for MTS). The default MTD is 10 dbar."})
    arr = float(p.get("ARR", default=10))
    if arr < 1:
        out.append({"title": "The rise rate is too low: the float may not come back up",
                    "items": [f"ARR {arr:g} cm/s is below the manual's range of 1 to 20"],
                    "why": "During the ascent the float only runs its pump again when it rises slower than ARR. With ARR "
                           "near 0 it never tops up its buoyancy, so it can stall at depth and never surface."})
    apm, aps0, apn = (float(p.get("APM", default=FLOAT["apm_default"])), float(p.get("APS", default=10)),
                      float(p.get("APN", default=10)))
    pump = []
    if apm <= 0:
        pump.append(f"APM {apm:g} s: the ascent pump can't run at all")
    elif apm < aps0:
        pump.append(f"APM {apm:g} s is shorter than the first ascent pump APS {aps0:g} s: the pump stops before the float has pumped enough to rise")
    if apn <= 0:
        pump.append(f"APN {apn:g} s: no pump top-ups after the first one (APS), so the float can stall on the way up")
    if pump:
        out.append({"title": "The ascent pump can't bring the float up",
                    "items": pump,
                    "why": "During the ascent the float pumps for APS, then in APN-on / APF-off cycles whenever it rises "
                           "slower than ARR, until it reaches ASD or the pump has run for APM in total (manual, Determining "
                           f"Surface Conditions). The {fl} default APM is {FLOAT["apm_default"]} s; the manual says it "
                           "should not be modified in normal operation."})
    sset = p.get("SET", default=15)
    if sset is not None and float(sset) == 0:
        out.append({"title": "Iridium is off (SET 0): the float can't send data or take commands",
                    "items": ["SET 0 = no satellite (manual)"],
                    "why": "With SET 0 the float never calls Iridium, so no profile is ever sent and no remote command "
                           "can reach it, including one to fix this setting."})
    # every phase the float goes through (MPS, then each phase's MNS), not just those the simulation reached:
    # a long park can push a deep phase past the end of the simulation
    ph, chain = int(p.get("MPS", default=0)), []
    if ph not in phases and phases:
        ph = phases[0]
    while ph in phases and ph not in chain:
        chain.append(ph)
        ph = int(p.get("MNS", ph, ph))
    used = [ph for ph in phases if ran is None or ph in ran or ph in chain] or phases
    deepest = max([float(p.get("DTD", ph, 300)) for ph in used]
                  + [float(p.get("PFD", ph, 0)) for ph in used if int(p.get("PFM", ph, 0)) == 1] or [0])
    aps = float(p.get("APS", default=10))
    if deepest >= 1000 and aps <= 10:
        out.append({"title": "The first ascent pump is too short to bring the float up from depth",
                    "items": [f"APS {aps:g} s with profiles from {deepest:g} dbar"],
                    "why": "ALAMO/ALTO piloting guide: an APS of 10 s saves power at shallow depths but is insufficient "
                           "to bring the float back to the surface from 1000 m or more. MRV recommends APS "
                           f"{FLOAT['aps_rec']} for an {fl} near {rated:g} m."})
    shallow = min((float(p.get("DTD", ph, 300)), ph) for ph in phases) if phases else None
    asd = float(p.get("ASD", default=2))
    if shallow and asd >= shallow[0]:
        out.append({"title": "ASD is not shallower than the park depth: the float would 'surface' under water",
                    "items": [f"ASD {asd:g} dbar, DTD{shallow[1]} {shallow[0]:g} dbar{note(shallow[1])}"],
                    "why": "The float switches to the Surface state as soon as it is shallower than ASD. At or below park "
                           "depth that happens at once, so it tries GPS and Iridium under water: no fix, no data, no commands."})
    if p.get("ICM", default=0) and p.get("ICT") is not None and float(p.get("ICT")) > 0:
        out.append({"title": "The ice threshold is above 0 °C: the float would find ice in open water",
                    "items": [f"ICT {float(p.get('ICT')) / 100:g} °C (manual default -1.65 °C)"],
                    "why": "With the ice algorithm on, the float declares ice when the water near the surface is at or "
                           f"below ICT and stays under. Above 0 °C that is most of the ocean, so it may not surface "
                           f"until the urgency rule (ILT, {ilt_text(p)} days without sending) lets it."})
    if asd < 1:
        out.append({"title": "ASD is too shallow: the float may never decide it has surfaced",
                    "items": [f"ASD {asd:g} dbar is below 1 dbar (manual default 2)"],
                    "why": "The manual: the granularity of the depth threshold can cause conditions where the sensor "
                           "readings prevent the transition to the Surface state. The float would keep pumping until APM "
                           "runs out and may not get a GPS fix or send data."})
    out += more_alarms(p, a, phases, mds, rated, note)
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def more_alarms(p: Params, a, phases: list[int], mds: float, rated: float, note) -> list[dict]:
    """Alarms added after the check against the manual (v3.6): settings that halt, disable or strand the float."""
    out = []
    cmds = [[x.upper() for x in t] for t in p.commands if t]
    # MIC 99 resets every setting to its default and stores that: after other settings it wipes them
    first = next((i for i, t in enumerate(cmds) if t[0] not in ("MIC", "XFS")), None)
    late = [i for i, t in enumerate(cmds) if t[:2] == ["MIC", "99"] and first is not None and i > first]
    if late:
        out.append({"title": "MIC 99 comes after other settings: it resets them all to the defaults",
                    "items": [f"MIC 99 is command {i + 1} of {len(cmds)}, after "
                              f"{sum(1 for t in cmds[:i] if t[0] not in ('MIC', 'XFS'))} other settings" for i in late],
                    "why": "MIC 99 sets every parameter to its default and stores that in the float's memory (manual, MIC). "
                           "Every setting above it is lost, so the float runs a mission you didn't write, with the default "
                           "MDS, DTD and timeouts. Put MIC 99 first, before any setting."})
    # console commands that halt the mission, sleep the float, turn off its pump or wipe its memory
    stop = []
    for t in cmds:
        if t[0] == "MIS" and len(t) >= 2 and t[1] == "0":
            stop.append(f"{' '.join(t)}: halts the mission (manual: the float runs missions until halted by MIS 0 0)")
        elif t[0] == "PWR" and t[1:2] == ["2"]:
            stop.append("PWR 2: puts the float in a low power state it can only be woken from by a magnet swipe")
        elif t[0] == "PUD" and t[1:2] == ["1"]:
            stop.append("PUD 1: disables the oil pump, the only way the float can rise")
        elif t[0] == "EET":
            stop.append("EET: the EEPROM test corrupts the data stored in the EEPROM (manual)")
    if stop:
        out.append({"title": "Commands that stop or disable the float",
                    "items": list(dict.fromkeys(stop)),
                    "why": "These are bench commands. In a mission file loaded before deployment, or sent over Iridium, they "
                           "leave the float halted, asleep, without its oil pump or with its stored settings corrupted, "
                           "and a float at sea can't be reached by magnet or console to undo it. Take them out of the file."})
    if _num(p.get("MTC", default=1)) == 0:
        mts = float(p.get("MTS", default=86400))
        out.append({"title": "The start depth check is off (MTC 0): the float waits for MTS to start its mission",
                    "items": [f"MTC 0: the mission starts only when MTS {mts:.0f} s ({mts / 86400:.1f} days) runs out"],
                    "why": "With MTC 0 the float doesn't check for the start depth MTD (manual, Figure 2 and MTC). After it is "
                           "deployed it waits for the startup timeout MTS instead, and until the mission starts there is no "
                           "MDS bailout or depth control. Set MTC 1 (the default)."})
    # start stage: the valve is open until DSD or DST, and MDS is only checked after the fall stage
    v = (a.descent_cms if a is not None else 10.0) / 100
    deep = []
    for ph in phases:
        dsd, dst = float(p.get("DSD", ph, 20)), float(p.get("DST", ph, 1200))
        reach = min(dsd, v * dst)
        if reach >= mds or reach > rated:
            deep.append(f"Phase {ph}: DSD{ph} {dsd:g} dbar, DST{ph} {dst:g} s: at {v * 100:g} cm/s the float can sink to "
                        f"{reach:.0f} dbar before MDS is checked (MDS {mds:g}, rated {rated:g} dbar){note(ph)}")
    if deep:
        out.append({"title": "The start stage can take the float past MDS before MDS is checked",
                    "items": deep,
                    "why": "In the start stage of the descent the oil valve is open until the float is deeper than DSD or DST "
                           "runs out, and MDS is only checked after the fall stage (manual, Descend state and MDS). Too deep a "
                           "DSD with too long a DST lets the float sink past MDS, and past its rated depth, unchecked. Keep "
                           "DSD well above DTD (the base missions use 50 to 200 dbar)."})
    # PTH: a mask with none of the 24 hour bits set never matches an hour
    pth = [(ph, int(p.get("PTH", ph, 0) or 0)) for ph in phases]
    pth = [(ph, m) for ph, m in pth if m > 0 and m % 16777216 == 0]
    if pth:
        out.append({"title": "The park hour mask (PTH) matches no hour: the park may never end",
                    "items": [f"PTH{ph} {m}: no bit for hours 0 to 23 is set{note(ph)}" for ph, m in pth],
                    "why": "A PTH other than 0 replaces PTO, and the float leaves the park at the next UTC hour whose bit is "
                           "set (manual, PTH: 0 to 16777215). With only bits above 23 set no hour matches. Use 0 to park for "
                           "PTO, or set the hour bits you mean."})
    ptd = parse_ptd(p.get("PTD", default=0))
    t0 = a.start_time if a is not None else None
    if ptd and t0 and (ptd - t0).days > 365:
        out.append({"title": "PTD keeps the float parked for more than a year",
                    "items": [f"PTD {p.get('PTD')}: {(ptd - t0).days} days after the start"],
                    "why": "PTD overrides PTH and PTO: the float stays in the park state until that date and time (manual, "
                           "PTD), sending nothing. A date more than a year away is almost always a typing mistake."})
    ism = p.get("ISM", default=1)
    try:
        ism = int(ism, 0) if isinstance(ism, str) else int(ism)
    except (TypeError, ValueError):
        ism = 1
    ist = float(p.get("IST", default=20))
    if p.get("ICM", default=0) and ism & 2 and ist <= 0:
        out.append({"title": "The ice surface check can never pass: every surfacing looks like ice",
                    "items": [f"ICM on, ISM {p.get('ISM')} (salinity check), IST {ist:g} ({ist / 100:g} PSU)"],
                    "why": "With the salinity check in ISM, the float decides it is at the surface only if the salinity it "
                           "measures is below IST (manual, Determining Surface Conditions). No reading is below 0, so it "
                           "decides it has found ice every time and stays under. The default IST is 20 (0.2 PSU)."})
    return out


def alarm_text(al: list[dict]) -> list[str]:
    if not al:
        return []
    bar = "!" * 100
    L = [bar]
    for k, x in enumerate(al):
        if k:
            L.append("!!!")
        L += [f"!!!  DANGER: {x['title'].upper()}", "!!!"] + [f"!!!    {i}" for i in x["items"]] + ["!!!"]
        words, line = x["why"].split(), "!!!  "
        for wd in words:
            if len(line) + len(wd) > 100:
                L.append(line.rstrip())
                line = "!!!  "
            line += wd + " "
        L.append(line.rstrip())
    return L + [bar, ""]


def alarm_html(al: list[dict]) -> str:
    e = html.escape
    return "".join(f'<div class="alarm" role="alert"><h2>&#9888; {e(x["title"])}</h2><ul>'
                   + "".join(f"<li>{e(i)}</li>" for i in x["items"]) + f'</ul><p>{e(x["why"])}</p></div>' for x in al)


def static_checks(p: Params, a=None) -> list[str]:
    """Settings that look wrong, per the manual (same checks as the page)."""
    w = []
    mds = float(p.get("MDS", default=2000))
    mts = float(p.get("MTS", default=86400))
    phases = p.phases()
    if 0 < mts < 86400:
        w.append(f"MTS {mts:.0f} s: left powered on the bench, the float starts the diagnostic dive and mission "
                 f"by itself after {mts / 3600:.1f} h")
    for ph in phases:
        for code in ("DTD", "PFD"):
            v = p.get(code, ph)
            if v is not None and float(v) > mds:
                w.append(f"{code}{ph} {v} dbar is deeper than MDS {mds:g}")
        if int(p.get("PFM", ph, 0)) == 1 and float(p.get("PFD", ph, 0)) <= float(p.get("DTD", ph, 300)):
            w.append(f"phase {ph}: PFM 1, but PFD {p.get('PFD', ph)} is not deeper than park DTD {p.get('DTD', ph)}, so there is no fall")
        if float(p.get("DSD", ph, 20)) > float(p.get("DTD", ph, 300)):
            w.append(f"phase {ph}: DSD {p.get('DSD', ph)} is deeper than DTD {p.get('DTD', ph)}, so the start stage always waits the full DST")
        if int(p.get("PTH", ph, 0) or 0) and float(p.get("PTO", ph, 0)):
            w.append(f"phase {ph}: PTH is set, so PTO {p.get('PTO', ph)} is ignored (PTH overrides PTO)")
        if int(p.get("MNM", ph, 1)) == 0:
            w.append(f"phase {ph}: MNM 0, so this phase is never loaded")
    ph = int(p.get("MPS", default=0))
    if ph not in phases and phases:
        ph = phases[0]
    seen = []
    while ph in phases and ph not in seen:
        seen.append(ph)
        ph = int(p.get("MNS", ph, ph))
    for ph in phases:
        if ph not in seen:
            w.append(f"phase {ph} never runs: the phases go {' -> '.join(map(str, seen))} (check MNS)")
    # timeouts the manual says must be multiples of the state's sampling interval
    def mult(codes, iv, phased=False):
        step = float(p.get(iv, default=0) or 0) / 1000
        if step <= 0:
            return
        for k in codes:
            for key, x in ([(f"{k}{q}", p.get(k, q)) for q in phases] if phased else [(k, p.get(k))]):
                if x is not None and float(x) % step:
                    w.append(f"{key} {x} s is not a multiple of {iv} ({step:g} s), as the manual requires")
    mult(["DSW", "DDT"], "DSI"); mult(["APN", "APF", "ADT"], "ASI"); mult(["PDT"], "PSI")
    if p.get("DSI") is not None:
        mult(["DFT", "DST", "DCT"], "DSI", phased=True)
    for key, e in p.raw.items():
        rng, v = manual_range(key), e.get("value")
        from mission_bounds import TABLE  # alamo-cmd's bounds replace the manual's range where it has them

        if (key[:-1] if key[-1].isdigit() else key) in TABLE:
            continue
        if rng and isinstance(v, (int, float)) and not rng[0] <= v <= rng[1]:
            w.append(f"{key} {v} is outside the manual's range {rng[0]} to {rng[1]}")
    # ---- more rules from the manual and the ALAMO/ALTO piloting guides
    v = (a.descent_cms if a is not None else 10.0) / 100
    sensor = a.sensor if a is not None else "rbr"
    if float(p.get("DDP", default=100)) > mds:
        w.append(f"DDP {p.get('DDP')} dbar is deeper than MDS {mds:g}: the diagnostic dive would pass the bailout depth")
    if int(p.get("CRS", default=0) or 0) > 0 and p.get("CST", default=1) == 2:
        w.append(f"CRS {p.get('CRS')}: raw samples from CRD are only returned in bin-average mode, but CST is 2 (raw), so none are returned")
    if sensor != "seabird":
        for bound, _, per in p.ctd_table():
            if per < 1000 and per not in (500, 333, 250, 200, 167, 83):
                w.append(f"CTD period from {bound:g} dbar samples every {per} ms: for RBR sensors the manual allows only "
                         "500, 333, 250, 200, 167 or 83 ms for faster-than-1 Hz sampling")
    used = [q for q in phases if q in seen]
    psi = float(p.get("PSI", default=600000)) / 1000
    for q in used:
        pto = float(p.get("PTO", q, 0))
        if not int(p.get("PTH", q, 0) or 0) and pto > 0 and psi > pto:
            w.append(f"phase {q}: PSI {psi * 1000:.0f} ms ({fmt_dur(psi)}) is longer than PTO{q} {pto:g} s ({fmt_dur(pto)}): "
                     "the float takes no pressure samples while parked")
    if p.get("PSM", default=1):
        pst, psw = float(p.get("PST", default=3600)), float(p.get("PSW", default=1300))
        if pst > 0 and psw >= pst:
            w.append(f"PSW {psw:g} s is not shorter than PST {pst:g} s: park seeks run back to back, so the float never just drifts")
        for q in used:
            pto = float(p.get("PTO", q, 0))
            if int(p.get("PTH", q, 0) or 0) or pst <= 0 or pto <= 0:
                continue
            end, k = pto, pst
            while k < pto:
                end = max(end, k + psw)
                k += pst
            if end > pto:
                w.append(f"phase {q}: park lasts {fmt_dur(end)}, not PTO{q} {fmt_dur(pto)}: the last park seek's PSW wait isn't cut short by PTO")
    ptd = parse_ptd(p.get("PTD", default=0))
    if ptd:
        w.append(f"PTD {p.get('PTD')} is before the simulation start, so it is never used" if a is not None and ptd <= a.start_time
                 else f"PTD {p.get('PTD')} is set: it ends the next park only (then resets to 0), overriding PTH and PTO")
    off = [q for q in used if int(p.get("PFM", q, 0)) != 1 and float(p.get("PFD", q, 0)) > float(p.get("DTD", q, 300))]
    if off:
        w.append(f"PFM is 0 in phase {', '.join(map(str, off))}: PFD is ignored there, so the profile starts from park depth")
    for q in used:
        if (int(p.get("PFM", q, 0)) == 1 and float(p.get("PFV", q, 0)) > 0
                and float(p.get("PFD", q, 0)) > float(p.get("DTD", q, 300))):
            w.append(f"phase {q}: PFV{q} {p.get('PFV', q):g} s overrides the fall time calculated from PFD{q} "
                     f"{float(p.get('PFD', q, 0)):g}, so the profile may not start at PFD")
        dtd = float(p.get("DTD", q, 300))
        seeks = int(p.get("DCA", default=3)) if p.get("DCM", default=1) else 0
        t_desc = (min(float(p.get("DSD", q, 20)) / v, float(p.get("DST", q, 1200))) + float(p.get("DFT", q, 85))
                  + float(p.get("DCT", q, 10800)) + seeks * float(p.get("DSW", default=3600)))
        if dtd / v > t_desc:
            w.append(f"phase {q}: at {v * 100:g} cm/s the float needs {fmt_dur(dtd / v)} to sink to DTD{q} {dtd:g} dbar, "
                     f"but the descent state lasts {fmt_dur(t_desc)}: it reaches park only during the park state")
    if p.get("ICM", default=0):
        icx = p.get("ICX")
        for sn, (icd, icr) in enumerate(zip(p.seasons("ICD", 50), p.seasons("ICR", 120))):
            icd, icr, tag = float(icd), float(icr), f" ({SEASON[sn]})"
            if icx is not None and icd <= float(icx):
                w.append(f"ICD {icd:g} dbar{tag} must be deeper than ICX {icx} dbar (manual)")
            if icd / v > icr * 60:
                w.append(f"ICR {icr:g} min{tag} may be too short to sink to the ICD {icd:g} dbar hold depth ({fmt_dur(icd / v)} at the descent speed)")
    mat = str(p.get("MAT", default="") or "").split()
    if len(mat) == 2 and all(x.isdigit() for x in mat) and int(mat[0]) * int(mat[1]) > 300:
        w.append(f"MAT {' '.join(mat)} asks for {fmt_dur(int(mat[0]) * int(mat[1]))} of motion data, but the float "
                 "stores only about 5 minutes; the rest is dropped")
    if p.get("ICM", default=0):
        w.append("ICM is on: ice avoidance is active but not simulated. The ALAMO/ALTO guide warns it has many "
                 f"cross-parameter interactions and should not be used without first consulting MRV; with ice found "
                 f"the float can stay under for up to ILT {ilt_text(p)} days")
    mtd = float(p.get("MTD", default=10))
    if 100 < mtd < mds:
        w.append(f"MTD {mtd:g} dbar: the float sinks this deep on its own before the mission starts (default 10 dbar)")
    asd = float(p.get("ASD", default=2))
    if asd > 10:
        w.append(f"ASD {asd:g} dbar: the Surface state starts {asd:g} dbar down; the profile above it is not "
                 "recorded the usual way and the float relies on SSP and air assist to reach the surface (default 2)")
    deep = max([float(p.get("DTD", q, 300)) for q in phases]
               + [float(p.get("PFD", q, 0)) for q in phases if int(p.get("PFM", q, 0)) == 1] or [0])
    aps = float(p.get("APS", default=10))
    rec = FLOAT["aps_rec"]
    if 10 < aps < rec and deep >= 0.8 * FLOAT["rated"]:
        w.append(f"APS {aps:g} s: MRV recommends APS {rec} for profiles near {deep:g} dbar (ALAMO/ALTO guide)")
    for q in phases:
        dtd = float(p.get("DTD", q, 300))
        if dtd < mds and mds - dtd < 100:
            w.append(f"phase {q}: DTD{q} {dtd:g} is only {mds - dtd:g} dbar above MDS {mds:g}: an overshoot during "
                     f"the {fmt_dur(float(p.get('DCT', q, 10800)))} calibration wait (DCT{q}) can hit MDS and abort the "
                     "dive (guide: DCT may be too long when DTD is close to MDS)")
    fl = FLOAT["type"]
    apm, dflt = p.get("APM"), FLOAT["apm_default"]
    if apm is not None and float(apm) > 0 and float(apm) != dflt:
        apm = float(apm)
        w.append(f"APM {apm:g} s is {'above' if apm > dflt else 'below'} the {fl} default {dflt} s: "
                 + ("the manual says altering it could run the oil pump dry" if apm > dflt
                    else "the float may run out of pump time before it reaches the surface (manual: should not be modified)"))
    sset = p.get("SET")
    if sset is not None and 0 < float(sset) < 5:
        w.append(f"SET {float(sset):g} min: shorter than any Iridium window sent to a float before (5 to 120 min), "
                 "likely too short to send a profile")
    sgt = p.get("SGT", default=15)
    if sgt is not None and float(sgt) == 0:
        w.append("SGT 0: no GPS time at the surface, so no positions")
    wd = float(getattr(a, "water_depth", 0) or 0) if a is not None else 0
    if wd > 0:
        hits = [f"{k}{q} {float(p.get(k, q, 0)):g}" for q in phases for k in ("DTD", "PFD")
                if float(p.get(k, q, 0)) >= wd and (k == "DTD" or int(p.get("PFM", q, 0)) == 1)]
        if not int(p.get("DDB", default=0) or 0) and float(p.get("DDP", default=100)) >= wd:
            hits.append(f"DDP {float(p.get('DDP')):g}")
        if float(p.get("MTD", default=10)) >= wd:
            hits.append(f"MTD {float(p.get('MTD')):g}")
        if hits:
            w.append(f"Water depth {wd:g} dbar: {', '.join(hits)} dbar would put the float on the seabed, where it "
                     "can stick in mud or snag; seeks won't adjust DFT on the bottom (manual)")
    if p.get("SBM", default=0) == 1:
        w.append("SBM 1: per the manual, beacon mode keeps the float at the surface sending GPS until a remote "
                 "command ends it. Not simulated: check how your firmware uses it")
    w += novice_checks(p)
    return sorted(set(w), key=w.index)


def novice_checks(p: Params) -> list[str]:
    """Mistakes a new pilot is likely to make: wrong units, an hour typed as a bit mask, a setting given twice."""
    w = []
    for ph in p.phases():
        pto, pth = p.get("PTO", ph), p.get("PTH", ph, 0) or 0
        if not pth and pto is not None and 0 < float(pto) <= 3600:
            w.append(f"phase {ph}: PTO {float(pto):g} s parks the float for only {float(pto):g} seconds before each profile. "
                     "PTO is in seconds: 10 days is 864000")
        if isinstance(pth, int) and 0 < pth < 24:
            hrs = ", ".join(f"{h:02d}:00" for h in range(24) if pth >> h & 1)
            w.append(f"phase {ph}: PTH {pth} is a bit mask of UTC hours, not an hour: it starts the profile at {hrs} UTC. "
                     f"For {pth:02d}:00 UTC alone, use {1 << pth}")
    psi = p.get("PSI")
    if psi is not None and 0 < float(psi) < 60000:
        w.append(f"PSI {float(psi):g} ms: the float takes a park sample every {float(psi):g} ms, less than a minute. "
                 "PSI is in milliseconds: 2 hours is 7200000")
    ict = p.get("ICT")
    if p.get("ICM", default=0) and ict is not None and 0 < abs(float(ict)) < 10:
        w.append(f"ICT {float(ict):g} is {float(ict) / 100:g} °C: ICT is in 0.01 °C, so {float(ict):g} °C would be {float(ict) * 100:g}")
    if p.get("CPS") is not None and float(p.get("CPS")) == 0:
        w.append("CPS 0: the CTD profile on the ascent is off, so the float sends no profile data")
    cmds = [t for t in p.commands if t]
    if cmds:
        if not any(t[0].upper() == "MIC" and t[1:2] == ["99"] for t in cmds):
            w.append("No MIC 99 (reset every setting to its default) in this file: if it is a full mission, any setting it "
                     "leaves out keeps the value the float already had, not the default this simulator assumes")
        seen: dict[str, list[str]] = {}
        for t in cmds:
            code = t[0].upper()
            if code in ("MIC", "XFS"):
                continue
            two = code in INDEXED or code in CTD_TABLE
            if len(t) == (3 if two else 2):
                seen.setdefault(code + (t[1] if two else ""), []).append(t[-1])
        for k, vs in seen.items():
            if len(vs) > 1:
                w.append(f"{k} is set {len(vs)} times ({', '.join(vs)}): the float uses the last one, {vs[-1]}")
    return w


# ---------------------------------------------------------------- alamo-cmd bounds

_INT, _HEX = re.compile(r"[-+]?[0-9]+"), re.compile(r"[0-9A-Fa-f]+")
_REAL = re.compile(r"[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?")


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) and abs(x) < 1e15 else f"{x:g}"


def check_commands(commands: list[list[str]]) -> tuple[list[str], list[str]]:
    """alamo-cmd's check of each command (CheckCommand() in its src/CmdDefs.cpp), with its bounds
    (mission_bounds.TABLE, from make_bounds.py): (warnings, notes)."""
    from mission_bounds import TABLE

    w, n, console = [], [], []
    bad = []
    for tok in commands:
        cid, ps = tok[0].upper(), tok[1:]
        d = TABLE.get(cid)
        if cid == "XFS":  # the float's file-system command, used in bench mission files; not in alamo-cmd's table
            console += [cid] if cid not in console else []
            continue
        if not d:
            ms = re.fullmatch(r"([A-Za-z]{3})([0-9]+)", tok[0])
            if ms and ms.group(1).upper() in TABLE:  # DTD2 1500 for DTD 2 1500: the float rejects it, so the change is lost
                bad.append(f'"{" ".join(tok)}": {cid} is not a command: missing space? ({ms.group(1).upper()} {ms.group(2)} {" ".join(ps)})')
            else:
                w.append(f'"{tok[0]}" is not a known command')
            continue
        if d[0] == "K" and cid not in console:
            console.append(cid)  # alamo-cmd warns: it sends over Iridium; a mission file is loaded on the console
        if not d[1]:
            continue
        args = d[2]
        if len(ps) != len(args):
            ids = ", ".join(a[0] for a in args)
            bad.append(f'"{" ".join(tok)}": {cid} takes {len(args)} argument(s){f" ({ids})" if ids else ""}, not {len(ps)}')
            continue
        idx = ""
        for (aid, ty, un, vb, ob, vals), s in zip(args, ps):
            label = cid + ("" if ty == "I" else idx) + " " + aid + (f" ({un})" if un else "")
            if ty == "X":
                continue
            v = None
            if ty == "B":
                v = float(s) if _INT.fullmatch(s) else (float(int(s, 16)) if _HEX.fullmatch(s) else None)
            elif ty == "F":
                v = float(s) if _REAL.fullmatch(s) and math.isfinite(float(s)) else None
            elif _INT.fullmatch(s):
                v = float(s)
            if v is None:  # the float can't read it: an alarm, like a wrong argument count
                bad.append(f'"{" ".join(tok)}": {label} "{s}" is not a valid {"number" if ty == "F" else "integer"}')
                continue
            if ty == "I":
                idx = s
            if ty == "E" and vals:
                if not any(x[0] == v for x in vals):
                    w.append(f"{label} {s} is not one of " + ", ".join(f"{x[0]} ({x[1]})" for x in vals))
            elif vb and not vb[0] <= v <= vb[1]:
                w.append(f"{label} {s} is outside the valid range {_fmt(vb[0])} to {_fmt(vb[1])} ({vb[2]})")
                continue
            if ob and not ob[0] <= v <= ob[1]:
                n.append(f"{label} {s} is outside the range used before, {_fmt(ob[0])} to {_fmt(ob[1])} ({ob[2]})")
    if console:
        n.insert(0, f"console commands, which alamo-cmd won't send over Iridium (fine on the bench): {', '.join(console)}")
    check_commands.arg_count = list(dict.fromkeys(bad))  # the alarm reads these
    return list(dict.fromkeys(w)), list(dict.fromkeys(n))


def mission_commands(doc: dict) -> list[list[str]]:
    """The mission's commands as alamo-cmd would read them: the lines of a mission command file. A
    baseline JSON or MIC 0 log gives values in display units (ICT -1.65 rather than -165), so it
    gives none."""
    return doc.get("commands") or []


def fmt_dur(s: float) -> str:
    s = int(round(s))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return (f"{d}d " if d else "") + f"{h:02d}h{m:02d}"


def plan_table(p: Params) -> list[str]:
    L = [f"{'phase':>5} {'cycles':>6} {'next':>4} {'park dbar':>9} {'DSD/DST':>12} {'DFT':>5} {'DCT':>7} "
         f"{'park':>8} {'PTH':>10} {'fall':>4} {'PFD':>6} {'PFT':>7}"]
    for ph in p.phases():
        pth = int(p.get("PTH", ph, 0) or 0)
        L.append(f"{ph:>5} {p.get('MNM', ph):>6} {p.get('MNS', ph):>4} {p.get('DTD', ph, 300):>9g} "
                 f"{str(p.get('DSD', ph, 20)) + '/' + fmt_dur(float(p.get('DST', ph, 1200))):>12} "
                 f"{p.get('DFT', ph, 85):>5g} {fmt_dur(float(p.get('DCT', ph, 10800))):>7} "
                 f"{fmt_dur(float(p.get('PTO', ph, 0))):>8} {(f'{pth:#x}' if pth else '-'):>10} "
                 f"{('yes' if int(p.get('PFM', ph, 0)) else 'no'):>4} {p.get('PFD', ph, 0):>6g} "
                 f"{fmt_dur(float(p.get('PFT', ph, 3600))):>7}")
    seeks = int(p.get("DCA", default=3)) if p.get("DCM", default=1) else 0
    L.append(f"descent seeks: {seeks} x DSW {fmt_dur(float(p.get('DSW', default=3600)))}; park seeks every "
             f"PST {fmt_dur(float(p.get('PST', default=3600)))} + PSW {fmt_dur(float(p.get('PSW', default=1300)))}"
             + ("" if p.get("PSM", default=1) else " (PSM off)"))
    return L


def report(doc: dict, sim: Simulator, a) -> str:
    p = sim.p
    L = alarm_text(alarms(p, a, {c.phase for c in sim.cycles if not c.diag}))
    L += [f"Mission: {a.name}" + (f"  (float {doc['serial']})" if doc.get("serial") else "") + f"  [{doc.get('firmware', 'firmware ?')}]",
         f"source: {a.mission}  read_at {doc.get('read_at', '?')}",
         f"start {a.start_time:%Y-%m-%d %H:%M} UTC, start mode '{a.start}', "
         f"descent {sim.down * 100:g} cm/s, ascent {sim.up * 100:g} cm/s, MDS {sim.mds:g} dbar, {a.sensor.upper()} CTD, "
         f"{FLOAT['type']} rated {FLOAT['rated']:g} dbar (MDS up to {FLOAT['max_mds']:g})", "",
         "Phase plan (from the mission)", *("  " + r for r in plan_table(p)), ""]

    L.append("Cycles")
    L.append(f"  {'#':>4} {'ph':>2} {'mpc':>3} {'descend start':>17} {'park':>6} {'park h':>6} "
             f"{'descent':>8} {'seeks':>5} {'profile':>7} {'surfaced':>17} {'cycle':>9} {'CTD':>5}")
    shown = sim.cycles if a.verbose or len(sim.cycles) <= 30 else sim.cycles[:12] + [None] + sim.cycles[-8:]
    for c in shown:
        if c is None:
            L.append(f"  {'...':>4}  ({len(sim.cycles) - 20} more; --verbose shows all)")
            continue
        L.append(f"  {('diag' if c.diag else c.number):>4} {('-' if c.diag else c.phase):>2} "
                 f"{('-' if c.diag else c.phase_cycle):>3} {c.start:%Y-%m-%d %H:%M} "
                 f"{c.park_depth:>6.0f} {c.park_s / 3600:>6.1f} {('-' if c.diag else fmt_dur(c.descend_s)):>8} "
                 f"{('-' if c.diag else c.park_seeks):>5} {c.profile_depth:>7.0f} "
                 f"{c.surface_at:%Y-%m-%d %H:%M} {fmt_dur(c.hours * 3600):>9} {c.ctd_records:>5}")
        for note in c.notes:
            L.append(f"         ! {note}")
    L.append("")

    L.append("Totals")
    profiles = [c for c in sim.cycles if not c.diag]
    L.append(f"  profiles: {len(profiles)} in {fmt_dur((sim.t - a.start_time).total_seconds())}"
             + (" (after the diagnostic dive)" if len(profiles) < len(sim.cycles) else ""))
    for ph in p.phases():
        cs = [c for c in profiles if c.phase == ph]
        if not cs:
            L.append(f"  phase {ph}: not reached")
            continue
        avg = sum(c.hours for c in cs) / len(cs)
        L.append(f"  phase {ph}: {len(cs)} cycles, {fmt_dur(avg * 3600)} each, "
                 f"first descent {cs[0].start:%Y-%m-%d %H:%M}, last surfacing {cs[-1].surface_at:%Y-%m-%d %H:%M}")
    for e in sim.events:
        if e.kind == "phase-change":
            L.append(f"  {e.t:%Y-%m-%d %H:%M}  {e.note}")
    L.append("")

    L += sampling_text(schemes(sim)) + [""]

    cmds = mission_commands(doc)
    cw, cn = check_commands(cmds)
    warns = static_checks(p, a) + sim.warnings + [f"alamo-cmd: {x}" for x in cw]
    cyc_notes = sorted({n for c in sim.cycles for n in c.notes})
    L.append("Warnings" if warns or cyc_notes else "Warnings: none")
    L += [f"  - {w}" for w in warns] + [f"  - (in flight) {n}" for n in cyc_notes]
    if cn:
        L += ["", "Notes (alamo-cmd)"] + [f"  - {x}" for x in cn]
    if not cmds:
        L += ["", "alamo-cmd bounds: not checked (they need a mission command file, CODE [phase] value per line)"]
    L += ["", "Kinematic model of the mission logic in the ALAMO/S2-H User's Manual v3.6, not the firmware: "
              "--assumptions lists what it assumes."]
    if a.params:
        L += [""] + param_text(param_rows(p))
    return "\n".join(L)


# ---------------------------------------------------------------- files


def write_csv(path: Path, events: list[Event]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["utc", "hours", "depth_dbar", "event", "note"])
        t0 = events[0].t
        for e in events:
            w.writerow([e.t.strftime("%Y-%m-%dT%H:%M:%SZ"), f"{(e.t - t0).total_seconds() / 3600:.3f}",
                        e.depth, e.kind, e.note])


def write_html(path: Path, title: str, events: list[Event], text: str, rows: list[dict], schem: str = "",
               alarm: str = "") -> None:
    W, H, ml, mr, mt, mb = 1100, 480, 60, 20, 20, 40
    t0 = events[0].t
    xs = [(e.t - t0).total_seconds() / 86400 for e in events]
    xmax = max(xs[-1], 1e-6)
    ymax = max(max(e.depth for e in events), 1.0) * 1.05
    X = lambda x: ml + (W - ml - mr) * x / xmax  # noqa: E731
    Y = lambda y: mt + (H - mt - mb) * y / ymax  # noqa: E731
    pts = " ".join(f"{X(x):.1f},{Y(e.depth):.1f}" for x, e in zip(xs, events))
    grid = []
    for i in range(6):
        d = ymax * i / 5
        grid.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(d):.1f}" y2="{Y(d):.1f}" class="g"/>'
                    f'<text x="{ml - 6}" y="{Y(d) + 4:.1f}" text-anchor="end">{d:.0f}</text>')
    for i in range(7):
        x = xmax * i / 6
        grid.append(f'<text x="{X(x):.1f}" y="{H - mb + 16}" text-anchor="middle">{x:.1f}</text>')
    marks = "".join(f'<circle cx="{X(x):.1f}" cy="{Y(e.depth):.1f}" r="3" class="pc"><title>{html.escape(e.note)}</title></circle>'
                    for x, e in zip(xs, events) if e.kind == "phase-change")
    body, section = [], None
    for r in rows:
        if r["section"] != section:
            section = r["section"]
            body.append(f'<tr class="sec"><th colspan="4">{html.escape(section)}</th></tr>')
        cls = ' class="unset"' if r["value"] == "(not set)" else ""
        sim = "" if not r["sim"] else ("yes" if r["sim"] == "used" else r["sim"])
        body.append(f'<tr{cls}><td class="c">{html.escape(r["code"])}</td><td>{html.escape(r["value"])}</td>'
                    f'<td>{html.escape(r["meaning"])}</td><td class="s">{html.escape(sim)}</td></tr>')
    table = ('<h2>Mission parameters</h2><p>Every setting in the mission, grouped by float state. '
             'Codes ending in a digit are per mission phase. "Used" = the simulator reads it.</p>'
             '<table><thead><tr><th>Code</th><th>Value</th><th>Meaning</th><th>Used</th></tr></thead>'
             f'<tbody>{"".join(body)}</tbody></table>')
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font:14px system-ui,sans-serif;margin:24px;color:#1d2433;background:#fff}}
h1{{font-size:18px;margin:0 0 12px}} svg text{{font-size:11px;fill:#5b6475}}
.g{{stroke:#e3e6ec}} .tr{{fill:none;stroke:#2563eb;stroke-width:1.2}} .pc{{fill:#d97706}}
pre{{background:#f6f7f9;padding:12px;overflow:auto;font-size:12px;line-height:1.35}}
h2{{font-size:16px;margin:28px 0 6px}} table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{text-align:left;padding:4px 10px;border-bottom:1px solid #e3e6ec;vertical-align:top}}
thead th{{position:sticky;top:0;background:#fff}} tr.sec th{{background:#eef1f6;font-weight:600;padding-top:8px}}
td.c{{font-family:ui-monospace,Consolas,monospace;white-space:nowrap}} td.s{{color:#5b6475;font-size:12px}}
tr.unset td{{color:#b45309}}
{SVG_CSS}
@media (prefers-color-scheme:dark){{body{{background:#14171c;color:#e6e8ec}} .g{{stroke:#2a2f38}}
 pre{{background:#1c2027}} .tr{{stroke:#60a5fa}} td,th{{border-color:#2a2f38}}
 thead th{{background:#14171c}} tr.sec th{{background:#1f242c}} tr.unset td{{color:#f59e0b}}}}
.alarm{{background:#b71c1c;color:#fff;padding:16px 20px;margin:0 0 16px;border:4px solid #7f0000;border-radius:6px}}
.alarm h2{{font-size:26px;margin:0 0 8px;color:#fff}} .alarm+.alarm{{margin-top:-8px}} .alarm ul{{font-size:18px;font-weight:700;margin:6px 0}}
</style></head><body>{alarm}<h1>{html.escape(title)}</h1>
<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Depth against time">
{''.join(grid)}<polyline class="tr" points="{pts}"/>{marks}
<text x="{(W + ml) / 2}" y="{H - 4}" text-anchor="middle">days since start</text>
<text x="14" y="{H / 2}" transform="rotate(-90 14 {H / 2})" text-anchor="middle">pressure (dbar)</text>
</svg><p>Orange dots: phase changes (hover for detail).</p>{schem}<h2>Simulation report</h2><pre>{html.escape(text)}</pre>{table}</body></html>"""
    path.write_text(doc, encoding="utf-8")


# ---------------------------------------------------------------- CLI


def parse_time(s: str) -> datetime:
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mission", nargs="?", help="mission command file, baseline JSON or a MIC 0 console log")
    ap.add_argument("--days", type=float, default=30.0, help="simulate this many days (default 30)")
    ap.add_argument("--cycles", type=int, default=10**9, help="stop after this many profiles")
    ap.add_argument("--start", choices=["depth", "timeout"], default="depth",
                    help="depth: deployed, starts at MTD (default); timeout: starts by itself after MTS")
    ap.add_argument("--start-time", type=parse_time, default=None, help="UTC, e.g. 2026-12-20T14:00Z (default now)")
    ap.add_argument("--deploy-delay", type=float, default=0.0, help="minutes at the surface before sinking")
    ap.add_argument("--descent-cms", type=float, default=10.0,
                    help="sink speed in cm/s (default 10; DRA is the seek valve rate, not a sink speed)")
    ap.add_argument("--air-min", type=float, default=5.0, help="minutes of air bladder assist (default 5, capped at SAO)")
    ap.add_argument("--water-depth", type=float, default=0.0,
                    help="water depth at the site in dbar, to flag settings that reach the seabed (default 0 = unknown)")
    ap.add_argument("--sensor", choices=["rbr", "seabird"], default="rbr",
                    help="CTD type: rbr (default; CPN in dbar/10, no CTF) or seabird")
    ap.add_argument("--gps-min", type=float, default=2.0, help="minutes to a GPS fix (default 2)")
    ap.add_argument("--tx-min", type=float, default=8.0, help="minutes of Iridium per surfacing (default 8)")
    ap.add_argument("--out", type=Path, help="write <mission name>.csv and .html here")
    ap.add_argument("--name", help="mission name for the report, plot and files (default: the mission file's name)")
    ap.add_argument("--no-params", dest="params", action="store_false",
                    help="leave the parameter table out of the printed report (the HTML page always has it)")
    ap.add_argument("--verbose", action="store_true", help="list every cycle")
    ap.add_argument("--assumptions", action="store_true", help="print the model's assumptions and exit")
    a = ap.parse_args(argv)
    if a.assumptions:
        print(ASSUMPTIONS)
        return 0
    if not a.mission:
        ap.error("give a mission file, e.g. mission.txt")
    a.mission = Path(a.mission)
    a.name = a.name or a.mission.stem
    a.start_time = a.start_time or datetime.now(timezone.utc).replace(second=0, microsecond=0)

    doc = load_mission(a.mission, a.sensor)
    sim = Simulator(Params(doc), a)
    sim.run()
    text = report(doc, sim, a)
    print(text)
    show_params, a.params = a.params, False
    page_text = report(doc, sim, a)  # the page shows the parameters as a table instead
    a.params = show_params
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        stem = a.name
        write_csv(a.out / f"{stem}.csv", sim.events)
        write_html(a.out / f"{stem}.html", a.name, sim.events, page_text, param_rows(sim.p), sampling_html(schemes(sim)),
                   alarm_html(alarms(sim.p, a, {c.phase for c in sim.cycles if not c.diag})))
        print(f"\nwrote {a.out / (stem + '.csv')} and {a.out / (stem + '.html')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
