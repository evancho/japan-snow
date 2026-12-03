#!/usr/bin/env python3
"""測試 reported_snow 解析器（改解析器必跑）。

場景涵蓋：模板實值（live 12 月初 + 2 月 Wayback 快照）、標籤遺失、
數字缺空（開季前空白區塊）、全 0（未開業）應回 None 走回退層。
"""
import gzip
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from reported_snow import (  # noqa: E402
    API_PAGES,
    MULTI_PAGES,
    STATUS_PAGES,
    _parse_hakubavalley,
    _parse_hirafu,
    _parse_iizuna,
    _parse_ishiuchi,
    _parse_kokusai,
    _parse_nekoma,
    _parse_nozawa,
    _parse_prince,
    _parse_snow_label,
    _parse_togakushi,
    _parse_tsugaike,
    _parse_yukiyama,
    _parse_zao,
    _zero_none,
    fetch_multi,
    fetch_reported,
    parse_shiga_multi,
)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def get(url: str, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers=UA)
    body = urllib.request.urlopen(req, timeout=timeout).read()
    if body[:2] == b"\x1f\x8b":  # yukiyama API 直接回 gzip
        body = gzip.decompress(body)
    return body.decode("utf-8", "ignore")


def wayback(url: str, ts: str = "20260211") -> str | None:
    # 某些站該日無快照（availability 回空），退而試相鄰幾日
    tried = [ts, "20260212", "20260210", "20260213", "20260214"]
    for t in dict.fromkeys(tried):
        api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="") + f"&timestamp={t}"
        try:
            j = json.loads(get_retry(api))
        except Exception:
            j = {}
        snap = j.get("archived_snapshots", {}).get("closest")
        if snap and snap["timestamp"][:8] < "20260401":
            return snap["url"]
        time.sleep(4)  # availability 被打爆時會回空，拉開間隔再問
    # availability 一直被限流時改查 CDX（skill 記錄的備援）
    cdx = (
        "http://web.archive.org/cdx/search/cdx?url="
        + urllib.parse.quote(url, safe="")
        + f"&from={ts}&to=20260310&limit=5&output=json&filter=statuscode:200"
    )
    try:
        rows = json.loads(get_retry(cdx))
        for row in rows[1:]:
            if row[1][:8] < "20260401":
                return f"http://web.archive.org/web/{row[1]}/{row[2]}"
    except Exception:
        pass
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
        "zao-onsen-ski-resort": (_parse_zao, lambda v: v and 5 <= v[0] <= 60),  # 12/1 30cm→12/3 官網更新為 10cm
        "tsugaike-kogen": (_parse_tsugaike, lambda v: v and 90 <= v[0] <= 110),  # 12/3 山頂 96cm
        "togakushi-ski-area": (_parse_togakushi, lambda v: v and 40 <= v[0] <= 70),  # 12/3 50cm
        "sapporo-kokusai-skiing-resort": (_parse_kokusai, lambda v: v and 60 <= v[0] <= 120),  # 12/3 官網 85cm
        "niseko-hirafu": (_parse_hirafu, lambda v: v and v[0] >= 80 and v[1] and v[1] >= 10),  # 12/2 105/20
        "hoshino-resorts-nekoma-mountain": (_parse_nekoma, lambda v: v and 30 <= v[0] <= 120),  # 12/2 58cm
        "washigatake-ski-area": (_parse_snow_label, lambda v: v and 30 <= v[0] <= 150),  # 12/2 70cm
        "grandeco-snow-resort": (_parse_snow_label, lambda v: v and 40 <= v[0] <= 150),  # 12/2 65cm
        "the-cupid-of-romance": (_parse_snow_label, lambda v: v and 20 <= v[0] <= 100),  # 12/3 35cm
        "iizuna-higashi-kogen-resort": (_parse_iizuna, lambda v: v and 30 <= v[0] <= 100),  # 12/3 50cm
        "niseko-annupuri": (_parse_yukiyama, lambda v: v and 20 <= v[0] <= 150),  # 12/3 API 山頂30/山麓20
        "niseko-hanazono": (_parse_yukiyama, lambda v: v and 30 <= v[0] <= 200),  # 12/3 API Peak42/Base20
        "niseko-village": (_parse_yukiyama, lambda v: v and v[1] and 10 <= v[1] <= 150),  # 12/3 山麓20（山頂 0→None）
    }
    for rid, (parser, ok) in live_expect.items():
        try:
            url = STATUS_PAGES.get(rid) or API_PAGES[rid]
            v = _zero_none(parser(get(url)))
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
        ("hakkoda wb", "https://www.hakkouda-p.com/cn21/pg110.html",
         _parse_ishiuchi, lambda v: v and v[0] >= 200),  # 2/19 快照 410cm（全形數字）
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

    # 志賀協會 2 月快照：18 場都要有值（closest 可能漂到開季前快照，逐日試到有值）
    parsed = {}
    snap_used = None
    for t in ["20260211", "20260212", "20260213", "20260214", "20260215"]:
        wu = wayback("https://www.shigakogen.gr.jp/lift_information/", t)
        if not wu:
            continue
        try:
            parsed = fetch_multi({wu: get_retry(wu)})
        except Exception:
            continue
        if parsed:
            snap_used = wu
            break
    check(
        "shiga wb multi",
        len(parsed) == len(MULTI_PAGES["https://www.shigakogen.gr.jp/lift_information/"])
        and all(v[0] >= 100 for v in parsed.values()),
        f"{len(parsed)} resorts via {snap_used}",
    )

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

    # --- 5) yukiyama JSON API 結構四情境（fixtures 離線）---
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT12:00:00.000000Z")
    yuk_new = json.dumps({"results": [
        {"name": "山頂", "snow_accumulation": 90, "updateDate": today},
        {"name": "山麓", "snow_accumulation": 30, "updateDate": today},
    ]}, ensure_ascii=False)
    yuk_old = json.dumps({"results": [
        {"name": "TOP", "snow_accumulation": 110, "updateDate": today},
        {"name": "BASE", "snow_accumulation": 40, "updateDate": today},
    ]})
    yuk_empty = json.dumps({"results": []})
    yuk_stale = json.dumps({"results": [
        {"name": "山頂", "snow_accumulation": 250,
         "updateDate": (datetime.now(timezone.utc) - timedelta(days=100)).strftime("%Y-%m-%dT03:00:00.000000Z")},
    ]})
    check("yukiyama live-format", _zero_none(_parse_yukiyama(yuk_new)) == (90, 30))
    check("yukiyama en-labels", _zero_none(_parse_yukiyama(yuk_old)) == (110, 40))
    check("yukiyama empty→None", _zero_none(_parse_yukiyama(yuk_empty)) is None)
    check("yukiyama stale→None", _parse_yukiyama(yuk_stale) is None)

    print("\nFAILS:", FAILS or "none")
    return 1 if FAILS else 0


def PARSERS_GET(rid):
    from reported_snow import PARSERS
    return PARSERS[rid]


if __name__ == "__main__":
    sys.exit(main())
