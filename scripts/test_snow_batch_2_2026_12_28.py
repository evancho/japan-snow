#!/usr/bin/env python3
"""Focused checks for the second official-snow batch (2026-12-28)."""
from __future__ import annotations

import html
import json
import re
import ssl
import sys
import unicodedata
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATE = "2026-12-28"
SINGLE = {
    "minenohara-kogen": (40, "https://minenoharakogen.com/", "積雪"),
    "sun-meadows-kiyosato-ski-area": (40, "https://www.sunmeadows.co.jp/winter/", "積雪"),
    "fujimi-panorama-resort": (20, "https://www.fujimipanorama.com/snow/", "山頂積雪"),
    "wakasa-hyonosen-ski-resort": (40, "https://www.hyounosen.co.jp/info/weather.html", "積雪"),
}
URL_ONLY = {
    "nagasaka-ski-area": "https://www.city.yurihonjo.lg.jp/shisetsu/1002011/1002033/1006379.html",
    "listel-ski-fantasia": "https://www.listel-inawashiro.jp/snow_season/",
}
failures: list[str] = []

def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok:
        failures.append(name)

def text_layer(body: str) -> str:
    text = re.sub(r"<!--[\s\S]*?-->", " ", body)
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text)

def fetch(url: str) -> tuple[int, str, str]:
    request = Request(url, headers={"User-Agent": "japan-snow-batch2-test"})
    with urlopen(request, timeout=35, context=ssl.create_default_context()) as response:
        body = response.read().decode("utf-8", "ignore")
        return response.status, response.geturl(), text_layer(body)

conditions = json.loads((ROOT / "data/conditions.json").read_text(encoding="utf-8"))["resorts"]
resorts = {row["id"]: row for row in json.loads((ROOT / "data/resorts.json").read_text(encoding="utf-8"))["resorts"]}
for rid, (depth, source, label) in SINGLE.items():
    row = conditions[rid]
    check(f"offline depth {rid}", row.get("depth") == depth and row.get("depth_kind") == "resort")
    rep = row.get("rep", {})
    check(f"offline source {rid}", rep.get("source") == source and rep.get("as_of") == DATE and rep.get("label") == label)
    check(f"offline status {rid}", resorts[rid].get("links", {}).get("status") == source)
for rid, url in URL_ONLY.items():
    check(f"url-only status {rid}", resorts[rid].get("links", {}).get("status") == url)
    check(f"url-only web {rid}", resorts[rid].get("web") == url)
    check(f"url-only does not mark whole resort depth {rid}", conditions[rid].get("depth_kind") != "resort")
check("nagasaka closure note", "今季營業結束" in resorts["nagasaka-ski-area"].get("note", ""))
check("listel area note", "僅限雪上活動區" in resorts["listel-ski-fantasia"].get("note", ""))

if "--live" in sys.argv:
    for rid, (depth, source, _) in SINGLE.items():
        try:
            status, final, text = fetch(source)
            check(f"live {rid}", status == 200 and re.search(rf"(?<!\d){depth}\s*(?:cm|センチ)", text), f"HTTP {status} {final}")
            if rid == "fujimi-panorama-resort":
                check("live fujimi identity", "長野県富士見町" in text)
            if rid == "wakasa-hyonosen-ski-resort":
                _, _, home = fetch("https://www.hyounosen.co.jp/")
                check("live wakasa identity", "わかさ氷ノ山" in home)
        except Exception as exc:
            check(f"live {rid}", False, f"{type(exc).__name__}: {exc}")
    try:
        status, _, text = fetch(URL_ONLY["nagasaka-ski-area"])
        check("live nagasaka closure", status == 200 and "今シーズンの営業は終了しました" in text and "機器の故障" in text)
    except Exception as exc:
        check("live nagasaka closure", False, f"{type(exc).__name__}: {exc}")
    try:
        status, _, text = fetch(URL_ONLY["listel-ski-fantasia"])
        check("live listel area value", status == 200 and re.search(r"(?<!\d)15\s*(?:cm|センチ)", text) and "人工降雪" in text)
        status, final, text = fetch("https://www.listel-inawashiro.jp/ski/top/")
        check("live listel old URL self-404", final.endswith("/misc/404.html") and "Error 404" in text, f"final={final}")
    except Exception as exc:
        check("live listel", False, f"{type(exc).__name__}: {exc}")

print(f"TOTAL: {len(failures)} FAIL")
sys.exit(1 if failures else 0)
