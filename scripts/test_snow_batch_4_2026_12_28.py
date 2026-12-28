#!/usr/bin/env python3
"""Focused offline checks for the fourth official-snow batch."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATE = "2026-12-28"
failures = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok:
        failures.append(name)


conditions = json.loads((ROOT / "data/conditions.json").read_text(encoding="utf-8"))["resorts"]
resorts = {row["id"]: row for row in json.loads((ROOT / "data/resorts.json").read_text(encoding="utf-8"))["resorts"]}
manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
app = (ROOT / "assets/app.js").read_text(encoding="utf-8")
html = (ROOT / "index.html").read_text(encoding="utf-8")

single = {
    "appi-kogen-ski-resort": (80, "https://www.appi.co.jp/snow-mountain-resort/info/"),
    "kamui-ski-links": (134, "https://www.kamui-skilinks.com/today/"),
    "shizukuishi-ski-resort": (40, "https://www.princehotels.co.jp/ski/shizukuishi/winter/"),
}
for rid, (depth, source) in single.items():
    row = conditions[rid]
    rep = row.get("rep", {})
    check(f"{rid} depth", row.get("depth") == depth and row.get("depth_kind") == "resort")
    expected_as_of = "2026-12-29" if rid == "appi-kogen-ski-resort" else DATE
    check(f"{rid} source", rep.get("summit") == depth and rep.get("source") == source and rep.get("as_of") == expected_as_of)
    check(f"{rid} status link", resorts[rid].get("links", {}).get("status") == source)

multi = {
    "kagura-ski-resort": (80, 40, "https://www.princehotels.co.jp/ski/kagura/winter/"),
    "furano-ski-resort": (110, 70, "https://www.princehotels.co.jp/ski/furano/winter/"),
    "mizuho-highland": (70, 50, "https://www.mizuhohighland.com/weather?id=1739"),
}
for rid, (summit, base, source) in multi.items():
    row = conditions[rid]
    rep = row.get("rep", {})
    check(f"{rid} multi values", rep.get("summit") == summit and rep.get("base") == base and rep.get("as_of") == DATE)
    check(f"{rid} source", rep.get("source") == source and resorts[rid].get("links", {}).get("status") == source)
    check(f"{rid} no whole-resort collapse", row.get("depth_kind") != "resort")
    check(f"{rid} context note", "不壓成全場單一深度" in resorts[rid].get("note", "") and "不壓成全場單一深度" in rep.get("note", ""))

rusutsu = conditions["rusutsu-resort-ski-area"]
rusutsu_rep = rusutsu.get("rep", {})
check("rusutsu representative", rusutsu.get("depth") == 40 and rusutsu.get("depth_kind") == "resort" and rusutsu_rep.get("summit") == 40)
check("rusutsu source", rusutsu_rep.get("source") == "https://rusutsu.com/snow-and-weather-report/" and rusutsu_rep.get("as_of") == DATE)
check("rusutsu all areas", all(value in resorts["rusutsu-resort-ski-area"].get("note", "") for value in ["7:41", "40cm", "45cm", "50cm", "不壓成全場單一深度"]))
check("appi timestamp note", "2026.12.29 00:00" in resorts["appi-kogen-ski-resort"].get("note", ""))
check("mizuho new snow note", "新雪10cm" in resorts["mizuho-highland"].get("note", ""))

check("version", manifest.get("version") == "1.8.8" and manifest["history"][0]["version"] == "1.8.8")
check("app stamp", 'const APP_VERSION = "1.8.8";' in app)
check("html stamps", "assets/app.js?v=1.8.8" in html and "assets/app.css?v=1.8.8" in html)
print(f"TOTAL: {len(failures)} FAIL")
raise SystemExit(1 if failures else 0)
