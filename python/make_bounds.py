#!/usr/bin/env python3
"""Copy alamo-cmd's command bounds into the mission simulator.

alamo-cmd (the WHOI tool that sends ALAMO/ALTO mission commands over Iridium) checks each command
against its command table, src/CmdTable.cpp: the documented range of each argument (a warning when
outside it), the values an enumeration takes, and the range sent in past uploads (a note when
outside it). This script reads that table and writes it into

  - mission_bounds.py (TABLE, used by alto_mission_sim.py and any other <float>_mission_sim.py), and
  - every <float>_mission_sim.html (alto_mission_sim.html, ...), between the "alamo-cmd bounds" markers (const CMDB),

so the simulator checks a mission with the same bounds. Run it after alamo-cmd's table changes:

  python make_bounds.py [path/to/alamo-cmd/src/CmdTable.cpp]
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SRC = HERE.parent.parent / "alamo-cmd" / "src" / "CmdTable.cpp"
CAT = {"PARAMETER": "P", "COMMAND": "C", "CONSOLE": "K"}
TYPE = {"INDEX": "I", "RANGE": "R", "ENUM": "E", "BITMASK": "B", "TEXT": "X", "REAL": "F"}
STR = r'"((?:[^"\\]|\\.)*)"'
BOUNDS = r"\{ (\w+), ([-\d.eE+]+), ([-\d.eE+]+), " + STR + r" \}"


def num(x: str):
    f = float(x)
    return int(f) if f == int(f) else f


def parse(src: str) -> dict:
    body = src[src.index("CMD_DESCS = {"):]
    out = {}
    for m in re.finditer(r"\{\s*\.id = " + STR + r",\s*\.name = " + STR + r",\s*\.desc = ((?:" + STR + r"\s*)+),\s*"
                         r"\.category = CmdCategory::(\w+),\s*\.section = " + STR + r",\s*\.check_args = (\w+),\s*"
                         r"\.args = \{(.*?)\n            \} \}", body, re.S):
        cid, name, _desc, _d1, cat, section, check, args = m.groups()
        alist = []
        for a in re.finditer(r"\.id = " + STR + r",\s*\.type = CmdArgType::(\w+),\s*\.units = " + STR + r",\s*"
                             r"\.valid_bounds = " + BOUNDS + r",\s*\.observed_bounds = " + BOUNDS + r",\s*"
                             r"\.valid_values = \{(.*?)\} \}", args, re.S):
            aid, typ, units, vk, vmin, vmax, vsrc, ok, omin, omax, osrc, vals = a.groups()
            alist.append([aid, TYPE[typ], units,
                          [num(vmin), num(vmax), vsrc] if vk == "true" else 0,
                          [num(omin), num(omax), osrc] if ok == "true" else 0,
                          [[int(v), n] for v, n in re.findall(r'\{ (-?\d+), "([^"]*)" \}', vals)]])
        out[cid] = [CAT[cat], 1 if check == "true" else 0, alist, name, section]
    ids = set(re.findall(r"\.id = \"([A-Z][A-Z0-9_]*)\",\s*\.name", body))
    if ids - set(out):
        raise SystemExit(f"could not read {sorted(ids - set(out))} from the table")
    return out


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    table = parse(src.read_text(encoding="utf-8"))
    stamp = f"from alamo-cmd {src.name}, {len(table)} commands"
    blob = json.dumps(table, separators=(",", ":"), ensure_ascii=False)

    py = HERE / "mission_bounds.py"
    py.write_text(f'"""alamo-cmd command bounds ({stamp}). Written by make_bounds.py: do not edit by hand.\n\n'
                  "TABLE[CODE] = [category, check_args, args, name, section]: category P = mission parameter,\n"
                  "C = other command, K = console command; each arg = [id, type, units, valid, observed, values],\n"
                  "type I = index, R = range, E = enumeration, B = bitmask, X = text, F = real;\n"
                  'valid/observed = [min, max, source] or 0 (unknown); values = [[value, name], ...]."""\n\n'
                  "import json\n\n"
                  f"TABLE = json.loads({blob!r})\n", encoding="utf-8")

    a, b = "/* alamo-cmd bounds { */", "/* } alamo-cmd bounds */"
    block = f"{a}\n// {stamp}: written by make_bounds.py, do not edit by hand\nconst CMDB={blob};\n{b}"
    pages = sorted(HERE.parent.glob("*_mission_sim.html"))  # one page per float type: alto_mission_sim.html, ...
    for page in pages:
        s = page.read_text(encoding="utf-8")
        if a in s:
            s = s[:s.index(a)] + block + s[s.index(b) + len(b):]
        else:
            anchor = "/* ---------------------------------------------------------------- formatting */"
            s = s.replace(anchor, block + "\n" + anchor, 1)
        page.write_text(s, encoding="utf-8")
    print(f"wrote {py.name} and {', '.join(p.name for p in pages)}: {stamp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
