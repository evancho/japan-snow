#!/usr/bin/env python3
"""本批 14 個官方雪源的離線與 live 測試。"""
import ssl
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from reported_snow import PARSERS, STATUS_PAGES, _zero_none  # noqa: E402

# rid: (offline fixture, expected pair)
CASES = {
    "adatara-kogen-ski-resort": ("<div>積雪量 30 cm</div>", (30, None)),
    "aizu-kogen-daikura-ski-resort": ("<div>積雪 10 cm</div>", (10, None)),
    "appi-kogen-ski-resort": ("<div>積雪 80 cm 新雪 5 cm</div>", (80, None)),
    "asahi-prime-ski-area": ("<div>積雪 30 cm 新雪 3 cm</div>", (30, None)),
    "asahi-shizenkan-snow-park": ("<div>積雪 30 cm リフト運行</div>", (30, None)),
    "budoh-snow-resort": ("<div>積雪量 15 cm 気温 4 °C</div>", (15, None)),
    "charmant-hiuchi-snow-resort": ("<div>積雪 雪質 パウダー 晴れ -4.0°C 70cm 乾雪 0cm</div>", (70, None)),
    "fu-s-snow-area": ("<div>山頂積雪 48 cm 降雪 0 cm</div>", (48, None)),
    "kamui-ski-links": ("<div>本日のゲレンデ 積雪 134 cm</div>", (134, None)),
    "meiho-ski-resort": ("<div>積雪 80cm</div>", (80, None)),
    "sapporo-bankei-ski-area": ("<div>積雪 120cm</div>", (120, None)),
    "snow-wave-park-shiratori-kogen": ("<div>積雪 / 天然雪 積雪100cm</div>", (100, None)),
    "snowcruse-onze": ("<div>積雪 55cm 12月28日のリフト運行状況</div>", (55, None)),
    "yunomaru-ski-area": ("<div>積雪情報 積雪 55 cm 新雪 0 cm</div>", (55, None)),
}

failures = []

def check(name, condition, detail=""):
    print(f"{'PASS' if condition else 'FAIL'} {name} {detail}")
    if not condition:
        failures.append(name)

# Current structure, old structure, missing label, and zero/blank fallback.
for rid, (fixture, expected) in CASES.items():
    actual = PARSERS[rid](fixture)
    check(f"offline {rid}", actual == expected, str(actual))
    check(f"missing-label {rid}", PARSERS[rid]("<p>no snow data</p>") is None)
    check(f"zero {rid}", _zero_none(PARSERS[rid]("<p>積雪 0 cm</p>")) is None)

old_kamui = "<div>山頂 100cm 山麓 40cm</div>"
check("kamui old summit/base", PARSERS["kamui-ski-links"](old_kamui) == (100, 40))

if "--live" in sys.argv:
    context = ssl.create_default_context()
    for rid in CASES:
        try:
            request = Request(STATUS_PAGES[rid], headers={"User-Agent": "japan-snow-batch-test"})
            with urlopen(request, timeout=30, context=context) as response:
                body = response.read().decode("utf-8", "ignore")
            value = _zero_none(PARSERS[rid](body))
            check(f"live {rid}", bool(value and value[0] > 0), str(value))
        except Exception as exc:
            check(f"live {rid}", False, f"{type(exc).__name__}: {exc}")

print(f"TOTAL: {len(failures)} FAIL")
sys.exit(1 if failures else 0)
