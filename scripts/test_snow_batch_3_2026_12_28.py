#!/usr/bin/env python3
"""Focused offline checks for the product-tester-approved third batch."""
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

row = conditions["gala-yuzawa-snow-resort"]
check("gala depth", row.get("depth") == 45 and row.get("depth_kind") == "resort")
check("gala source", row.get("rep", {}).get("source") == "https://gala.co.jp/winter/" and row["rep"].get("as_of") == DATE)
check("gala operations note", "中央區 3 條雪道" in resorts["gala-yuzawa-snow-resort"].get("note", "") and "雪遊樂園區" in resorts["gala-yuzawa-snow-resort"].get("note", ""))

multi = {
    "myoko-suginohara-ski-resort": (55, 25, "https://www.princehotels.co.jp/ski/myoko/winter/"),
    "naeba-ski-resort": (40, 20, "https://www.princehotels.co.jp/ski/naeba/winter/"),
}
for rid, (summit, base, source) in multi.items():
    row = conditions[rid]
    rep = row.get("rep", {})
    check(f"{rid} multi values", rep.get("summit") == summit and rep.get("base") == base and rep.get("as_of") == DATE)
    check(f"{rid} source", rep.get("source") == source and resorts[rid].get("links", {}).get("status") == source)
    check(f"{rid} no whole-resort collapse", row.get("depth_kind") != "resort")
    check(f"{rid} context note", "不壓成全場單一深度" in resorts[rid].get("note", "") and "不壓成全場單一深度" in rep.get("note", ""))

check("version", manifest.get("version") == "1.8.7" and manifest["history"][0]["version"] == "1.8.7")
check("app stamp", 'const APP_VERSION = "1.8.7";' in app)
check("html stamps", "assets/app.js?v=1.8.7" in html and "assets/app.css?v=1.8.7" in html)
print(f"TOTAL: {len(failures)} FAIL")
raise SystemExit(1 if failures else 0)
