#!/usr/bin/env python3
"""測試 reported_snow 解析器（改解析器必跑）。

場景涵蓋：模板實值（live 12 月初 + 2 月 Wayback 快照）、標籤遺失、
數字缺空（開季前空白區塊）、全 0（未開業）應回 None 走回退層。
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from reported_snow import (  # noqa: E402
    MULTI_PAGES,
    STATUS_PAGES,
    _parse_hakubavalley,
    _parse_ishiuchi,
    _parse_nozawa,
    _parse_prince,
    _parse_togakushi,
    _parse_tsugaike,
    _parse_zao,
    _zero_none,
    fetch_multi,
    fetch_reported,
    parse_shiga_multi,
)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def get(url: str, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")


def wayback(url: str, ts: str = "20260211") -> str | None:
    # 某些站該日無快照（availability 回空），退而試相鄰幾日
    tried = [ts, "20260212", "20260210", "20260213", "20260214"]
    for t in dict.fromkeys(tried):
        api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="") + f"&timestamp={t}"
        j = json.loads(get(api))
        snap = j.get("archived_snapshots", {}).get("closest")
        if snap and snap["timestamp"][:8] < "20260401":
            return snap["url"]
    return None


FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'PASS' if cond else 'FAIL'} {name} {detail}")
    if not cond:
        FAILS.append(name)


def get_retry(url: str, tries: int = 3) -> str:
    import time
    for i in range(tries):
        try:
            return get(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and i < tries - 1:
                time.sleep(5 * (i + 1))
                continue
            raise
    raise RuntimeError("unreachable")


def main() -> int:
    import urllib.parse  # noqa: F401

    # --- 1) live 模板實值（2026-12-03 早季，多數已有開季值）---
    live_expect = {
        "hakuba-happo-one": (_parse_hakubavalley, lambda v: v and 30 <= v[0] <= 300),
        "nozawa-onsen": (_parse_nozawa, lambda v: v and 40 <= v[0] <= 60),   # 12/2 官網 やまびこ 45cm
        "zao-onsen-ski-resort": (_parse_zao, lambda v: v and 25 <= v[0] <= 40),  # 12/1 官網 30cm
        "tsugaike-kogen": (_parse_tsugaike, lambda v: v and 90 <= v[0] <= 110),  # 12/3 山頂 96cm
        "togakushi-ski-area": (_parse_togakushi, lambda v: v and 40 <= v[0] <= 70),  # 12/3 50cm
    }
    for rid, (parser, ok) in live_expect.items():
        try:
            v = _zero_none(parser(get(STATUS_PAGES[rid])))
            check(f"live {rid}", bool(ok(v)), str(v))
        except Exception as exc:  # noqa: BLE001
            check(f"live {rid}", False, f"FETCH/PARSE FAIL {exc}")

    # hakubavalley 有值的場：live 就該抓到
    for rid in [
        "hakuba-goryu", "hakuba-47",
        "hakuba-norikura-onsen-ski-resort", "kashimayari-snow-resort",
    ]:
        try:
            v = _zero_none(_parse_hakubavalley(get(STATUS_PAGES[rid])))
            check(f"live {rid}", bool(v and v[0] > 0), str(v))
        except Exception as exc:  # noqa: BLE001
            check(f"live {rid}", False, f"FETCH/PARSE FAIL {exc}")

    # hakubavalley 12 月初還沒回數值的場：用 2 月快照验模板能抓到
    for rid in ["hakuba-iwatake", "hakuba-cortina", "hakuba-sanosaka-snow-resort", "jiigatake-snow-resort"]:
        wu = wayback(STATUS_PAGES[rid])
        if not wu:
            check(f"wb {rid}", False, "no snapshot")
            continue
        try:
            v = _zero_none(_parse_hakubavalley(get_retry(wu)))
            check(f"wb {rid}", bool(v and v[0] > 0), str(v))
        except Exception as exc:  # noqa: BLE001
            check(f"wb {rid}", False, f"FAIL {exc}")

    # --- 2) 2 月 Wayback 快照：季中值 ---
    wb_cases = [
        ("prince naeba", "https://www.princehotels.co.jp/ski/naeba/winter/",
         _parse_prince, lambda v: v and v[0] >= 200 and v[1] and v[1] >= 150),  # 山頂250 山麓210
        ("nozawa wb", "https://nozawaski.com/winter/course/",
         _parse_nozawa, lambda v: v and v[0] >= 200),  # 2/7 快照 270cm
        ("zao wb", "https://zaomountainresort.com/ski/",
         _parse_zao, lambda v: v and v[0] >= 150),  # 2/12 快照 175cm
        ("ishiuchi wb", "https://ishiuchi.or.jp/winter/ski/lift-course/",
         _parse_ishiuchi, lambda v: v and v[0] >= 200),  # 2 月快照 270cm
    ]
    for name, url, parser, ok in wb_cases:
        wu = wayback(url)
        if not wu:
            check(name, False, "no wayback snapshot")
            continue
        try:
            v = _zero_none(parser(get_retry(wu)))
            check(name, bool(ok(v)), f"{v} via {wu[:60]}")
        except Exception as exc:  # noqa: BLE001
            check(name, False, f"FAIL {exc}")

    # 志賀協會 2 月快照：18 場都要有值
    wu = wayback("https://www.shigakogen.gr.jp/lift_information/")
    if wu:
        parsed = fetch_multi({wu: get_retry(wu)})
        check(
            "shiga wb multi",
            len(parsed) == len(MULTI_PAGES["https://www.shigakogen.gr.jp/lift_information/"])
            and all(v[0] >= 100 for v in parsed.values()),
            f"{len(parsed)} resorts",
        )
    else:
        check("shiga wb multi", False, "no snapshot")

    # --- 3) 標籤遺失 → None ---
    junk = "<html><body><p>今日は良い天気です</p></body></html>"
    for rid in ("hakuba-happo-one", "nozawa-onsen", "zao-onsen-ski-resort", "togakushi-ski-area"):
        check(f"missing-label {rid}", PARSERS_GET(rid)(junk) is None)

    # --- 4) 開季前空白/全 0 → _zero_none 後 None（走回退層）---
    zeroish = {
        "nozawa-onsen": "<p>やまびこエリア 標高：1,407m 積雪量 0cm</p>",
        "zao-onsen-ski-resort": "<p>新雪：0cm 積雪：0cm</p>",
        "togakushi-ski-area": "<span>積&ensp;雪</span><span>0</span>cm",
    }
    for rid, frag in zeroish.items():
        v = _zero_none(PARSERS_GET(rid)(frag))
        check(f"zero→None {rid}", v is None, str(v))

    print("\nFAILS:", FAILS or "none")
    return 1 if FAILS else 0


def PARSERS_GET(rid):
    from reported_snow import PARSERS
    return PARSERS[rid]


if __name__ == "__main__":
    sys.exit(main())
