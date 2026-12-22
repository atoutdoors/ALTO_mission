#!/usr/bin/env python3
"""Turn a float_console_query.py transcript (VER, SSN, SAI, RTC, MIC 0) into a
baseline JSON: <serial>-<YYYYMMDD>.json.

    baseline_json.py console.log --read-at 2026-10-03T18:33:15Z \\
        --rtc-note "..." > <serial>-20261003.json
    baseline_json.py A.json B.json --diff        # what differs between two baselines

MIC 0 lines are `name(CODE) = value [unit]`. A plain code (letters, optional
digits) goes under "parameters" as {name, value, unit} or {name, text} when the
value isn't a number (enums like `curv (2)`, masks like 0x7). Anything else
(`SGS 0`, `ISS-S`, `CPB (1)`, `sw version`) is kept verbatim under "other".
Same shape as the hand-built 11773/11775 baselines of 2026-10-01.
"""

import argparse
import json
import re
import sys

LINE = re.compile(r"^(?P<label>[^=]+?)\s*=\s*(?P<val>.*?)\s*$")
CODED = re.compile(r"^(?P<name>[a-z0-9_ ]+?)\((?P<code>[A-Z]+[0-9]*)\)$", re.I)
NUM = re.compile(r"^(?P<num>-?\d+(?:\.\d+)?)(?:\s+(?P<unit>\S.*))?$")


def _number(s: str):
    return float(s) if "." in s else int(s)


def parse(text: str) -> dict:
    text = text.replace("\r", "")
    out = {"parameters": {}, "other": {}}
    if m := re.search(r"Software Version (\S+ \([^)]*\))", text):
        out["firmware"] = m.group(1)
    if m := re.search(r"System Serial Number: (\d+)", text):
        out["serial"] = m.group(1)
    if m := re.search(r"IMEI number: (\d{15})", text):
        out["imei"] = m.group(1)
    if m := re.search(r"id model = (\S+), version = ([\d.]+), serial = (\d+)", text):
        out["ctd"] = {"model": m.group(1), "firmware": m.group(2), "serial": m.group(3)}
    if m := re.search(r"Coordinated Universal Time is (.+)", text):
        out["rtc_utc"] = m.group(1).strip()
    mic = text.split("mrv> MIC 0", 1)[-1]
    for raw in mic.splitlines():
        if raw.startswith("=") or "=" not in raw or raw.startswith("mrv>"):
            continue
        m = LINE.match(raw.strip())
        if not m:
            continue
        label, val = m.group("label").strip(), m.group("val").strip()
        c = CODED.match(label)
        if not c:
            out["other"][label] = val
            continue
        entry = {"name": c.group("name").strip()}
        n = NUM.match(val)
        if n and not val.lower().startswith("0x"):
            entry["value"] = _number(n.group("num"))
            if n.group("unit"):
                entry["unit"] = n.group("unit")
        else:
            entry["text"] = val
        out["parameters"][c.group("code")] = entry
    return out


def flat(b: dict) -> dict:
    f = {}
    for k, v in b.get("parameters", {}).items():
        f[k] = v.get("text") if "text" in v else f"{v['value']}{' ' + v['unit'] if v.get('unit') else ''}"
    f.update({f"[{k}]": v for k, v in b.get("other", {}).items()})
    return f


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("--read-at", default="")
    ap.add_argument("--rtc-note", default="")
    ap.add_argument("--comment", default="")
    a = ap.parse_args()

    if a.diff:
        base, *others = [json.load(open(p)) for p in a.inputs]
        fb = flat(base)
        cols = [flat(o) for o in others]
        names = [b.get("serial", p) for b, p in zip([base, *others], a.inputs)]
        print(f"{'param':<34}" + "".join(f"{n:>22}" for n in names))
        for k in sorted(set(fb).union(*cols)):
            vals = [fb.get(k, "-")] + [c.get(k, "-") for c in cols]
            if len(set(map(str, vals))) > 1:
                print(f"{k:<34}" + "".join(f"{str(v):>22}" for v in vals))
        return 0

    p = parse(open(a.inputs[0], encoding="utf-8", errors="replace").read())
    doc = {"_comment": a.comment or (
               f"Baseline of float {p.get('serial')} read over its serial console "
               f"(tools/float_console_query.py: VER, SSN, SAI, RTC, MIC 0, read-only). parameters = MIC 0, "
               f"i.e. the mission stored in EEPROM at that time. Diff later reads against this."),
           "read_at": a.read_at, "serial": p.get("serial"), "imei": p.get("imei"),
           "firmware": p.get("firmware"), "ctd": p.get("ctd"),
           "rtc_utc_at_read": f"{p.get('rtc_utc')}{' (' + a.rtc_note + ')' if a.rtc_note else ''}",
           "parameters": p["parameters"], "other": p["other"]}
    json.dump(doc, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
