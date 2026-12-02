#!/usr/bin/env python3
"""Scrape resort-reported snow depth from official status pages.

Each parser takes the fetched HTML and returns (summit_cm, base_cm) or None.
Values are what the resort itself measured on the slope, so they beat
AMeDAS valley stations when present. Pages are only populated during the
season; before opening the blocks are empty or missing and we return None,
which keeps the existing AMeDAS/Open-Meteo fallback.
"""

from __future__ import annotations

import re
from html import unescape

STATUS_PAGES = {
    "tomamu-ski-resort": "https://www.snowtomamu.jp/winter/ski/ski-slope/condition/",
    "furano-ski-resort": "https://www.princehotels.co.jp/ski/furano/informations/?tab=operation",
    "naeba-ski-resort": "https://www.princehotels.co.jp/ski/naeba/winter/",
    "kagura-ski-resort": "https://www.princehotels.co.jp/ski/kagura/winter/",
    "shizukuishi-ski-resort": "https://www.princehotels.co.jp/ski/shizukuishi/winter/",
    "kiroro-resort": "https://www.kiroro.co.jp/ja/dashboard/",
    "sapporo-teine": "https://sapporo-teine.com/snow/lang/en/trailstatus",
    "rusutsu-resort-ski-area": "https://rusutsu.com/lift-and-trail-status/",
    "asahidake": "https://asahidake.hokkaido.jp/ja/",
    "kamui-ski-links": "https://www.kamui-skilinks.com/today/",
    "sahoro": "https://sahoro-resort.com/winter/ski/course-info",
    # 2026-12：各場官網實況頁（Evan：官網優先，AMeDAS 谷站太遠太低會失真）
    "hakuba-happo-one": "https://www.hakubavalley.com/weather/detail_happo/",
    "hakuba-goryu": "https://www.hakubavalley.com/weather/detail_goryu/",
    "hakuba-47": "https://www.hakubavalley.com/weather/detail_hakuba47/",
    "hakuba-iwatake": "https://www.hakubavalley.com/weather/detail_iwatake/",
    "hakuba-cortina": "https://www.hakubavalley.com/weather/detail_cortina/",
    "hakuba-norikura-onsen-ski-resort": "https://www.hakubavalley.com/weather/detail_norikura/",
    "hakuba-sanosaka-snow-resort": "https://www.hakubavalley.com/weather/detail_sanosaka/",
    "kashimayari-snow-resort": "https://www.hakubavalley.com/weather/detail_kashimayari/",
    "jiigatake-snow-resort": "https://www.hakubavalley.com/weather/detail_jiigatake/",
    "tsugaike-kogen": "https://www.tsugaike.gr.jp/snow/",
    "nozawa-onsen": "https://nozawaski.com/winter/course/",
    "zao-onsen-ski-resort": "https://zaomountainresort.com/ski/",
    "togakushi-ski-area": "https://www.togakusi.com/",
    "kandatsu-kogen-ski-resort": "https://www.kandatsu.com/",
    "mt-t": "https://tanigawadake-joch.com/mt-t/conditions/",
    "ishiuchi-maruyama-ski-resort": "https://ishiuchi.or.jp/winter/ski/lift-course/",
}

# 一張官網頁涵蓋多個雪場（志賀高原協會：18 個スキー場同頁）
MULTI_PAGES = {
    "https://www.shigakogen.gr.jp/lift_information/": {
        "サンバレースキー場": "shiga-kogen-sun-valley-ski-area",
        "丸池スキー場": "shiga-kogen-maruike-ski-area",
        "蓮池スキー場": "shiga-kogen-hasuike-ski-area",
        "ジャイアントスキー場": "shiga-kogen-giant-ski-area",
        "発哺ブナ平スキー場": "shiga-kogen-hoppo-bunadaira-ski-area",
        "西館山スキー場": "shiga-kogen-nishidateyama-ski-area",
        "東館山スキー場": "shiga-kogen-higashidateyama-ski-area",
        "寺小屋スキー場": "shiga-kogen-terakoya-ski-area",
        "高天ヶ原マンモススキー場": "shiga-kogen-takamagahara-mammoth-ski-area",
        "タンネの森オコジョスキー場": "shiga-kogen-tannenomori-okojo-ski-area",
        "一の瀬ファミリースキー場": "shiga-kogen-ichinose-family-ski-area",
        "一の瀬ダイヤモンドスキー場": "shiga-kogen-ichinose-diamond-ski-area",
        "一の瀬山の神スキー場": "shiga-kogen-ichinose-yamanokami-ski-area",
        "焼額山スキー場": "shiga-kogen-yakebitaiyama-ski-area",
        "奥志賀高原スキー場": "shiga-kogen-okushiga-kogen-ski-area",
        "熊の湯スキー場": "shiga-kogen-kumanoyu-ski-area",
        "横手山スキー場": "shiga-kogen-yokoteyama-ski-area",
        "渋峠スキー場": "shiga-kogen-shibutoge-ski-area",
    },
}


def _nums(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"(\d{1,4})[\s\S]{0,90}?(?:cm|センチ)", text)]


def _zero_none(pair):
    if pair is None:
        return None
    s, b = pair
    s = None if s in (0, None) else s
    b = None if b in (0, None) else b
    return (s, b) if (s is not None or b is not None) else None


def _parse_tomamu(html: str):
    m = re.search(r"condition-snowfall[\s\S]{0,600}", html)
    if not m:
        return None
    n = _nums(re.sub(r"<[^>]+>", " ", m.group(0)))
    if len(n) >= 2:
        return (n[0], n[1])
    if len(n) == 1:
        return (None, n[0])
    return None


def _parse_kiroro(html: str):
    m = re.search(r"積雪情報</th>\s*<td>\s*(\d{1,4})\s*cm\s*</td>\s*<td>\s*(\d{1,4})\s*cm", html)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))  # 山頂, 山麓


def _parse_teine(html: str):
    # 2026-11 官網改版：積雪區塊變成「標籤在前、數字在後」
    # （山頂積雪 Peak-depth 25cm / 山麓積雪 Base-depth 0cm），
    # 舊寫法抓標籤「前面」的數字，會撈到 24h 降雪當山頂。改在文字層抓標籤後的數字。
    text = re.sub(r"<!--[\s\S]*?-->", " ", html)
    text = re.sub(r"<[^>]+>", " ", unescape(text))
    text = re.sub(r"\s+", " ", text)
    peak = re.search(r"(?:Peak-depth|山頂積雪)[^0-9]{0,40}?(\d{1,4})\s*cm", text)
    base = re.search(r"(?:Base-depth|山麓積雪)[^0-9]{0,40}?(\d{1,4})\s*cm", text)
    if not peak and not base:
        return None
    return (
        int(peak.group(1)) if peak else None,
        int(base.group(1)) if base else None,
    )


def _parse_rusutsu(html: str):
    m = re.search(r"積雪量</dt><dd>\+?(\d{1,4})\s*cm", html)
    if not m:
        return None
    return (None, int(m.group(1)))  # single reported number (mountain)


def _parse_asahidake(html: str):
    m = re.search(r"積雪</th>\s*<td>\s*(\d{1,4})\s*cm", html)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_kamui(html: str):
    m = re.search(r"山頂[\s\-]*(\d{1,4})\s*cm[\s\S]{0,30}?山麓[\s\-]*(\d{1,4})\s*cm", html)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def _parse_generic_snowfall(html: str):
    """Label 積雪（山頂／山麓）or 積雪 followed by up to two cm numbers."""
    text = unescape(html)
    for m in re.finditer(r"積雪(?:（山頂／山麓）|（山麓／山頂）)?[^0-9<]{0,80}?(\d{1,4})\s*(?:cm|センチ)", text):
        start = m.start()
        window = text[m.end():m.end() + 200]
        second = re.search(r"(\d{1,4})\s*(?:cm|センチ)", window)
        order = re.search(r"（山麓／山頂）", text[start:m.end()])
        a, b = int(m.group(1)), int(second.group(1)) if second else None
        if b is not None and order:
            a, b = b, a
        return (a, b)
    return None


def _text_layer(html: str) -> str:
    text = re.sub(r"<!--[\s\S]*?-->", " ", html)
    text = unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def _parse_prince(html: str):
    # 西武プリンス模板：標籤和數字之間有 <span>，_parse_generic_snowfall 的
    # [^0-9<] 会被標籤截斷回 None（2026-12 用苗場 2 月快照實測）。在文字層抓。
    text = _text_layer(html)
    summit = re.search(r"山頂\s*(\d{1,4})\s*(?:cm|センチ)", text)
    base = re.search(r"山麓\s*(\d{1,4})\s*(?:cm|センチ)", text)
    if not summit and not base:
        return None
    return (
        int(summit.group(1)) if summit else None,
        int(base.group(1)) if base else None,
    )


def _parse_hakubavalley(html: str):
    # hakubavalley.com 各場 detail 頁同一模板：
    # <th class="table_th2">黒菱</th><td>晴れ</td><td>3</td><td>70</td>...
    vals = [
        int(m.group(1))
        for m in re.finditer(
            r"<th class=\"table_th2\">[^<]*</th>\s*<td>[^<]*</td>\s*<td>[^<]*</td>\s*<td>\s*(\d{1,4})\s*</td>",
            html,
        )
    ]
    if not vals:
        return None
    return (max(vals), None)


def _parse_tsugaike(html: str):
    text = _text_layer(html)
    summit = re.search(r"山頂駅\s*(\d{1,4})\s*cm", text)
    base = re.search(r"山麓駅\s*(\d{1,4})\s*cm", text)
    if not summit and not base:
        return None
    return (
        int(summit.group(1)) if summit else None,
        int(base.group(1)) if base else None,
    )


def _parse_nozawa(html: str):
    # 野澤各エリア都有「積雪量 Xcm」，取最高（長柄沢山頂側）；
    # 同頁另有「昨日からの積雪量」等 0/小值，max 可避開。
    text = _text_layer(html)
    vals = [int(m.group(1)) for m in re.finditer(r"積雪量\s*(\d{1,4})\s*cm", text)]
    if not vals:
        return None
    return (max(vals), None)


def _parse_zao(html: str):
    # 藏王官網頂部「積雪：175cm」為全場發布值。
    text = _text_layer(html)
    m = re.search(r"積雪\s*[:：]\s*(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_togakushi(html: str):
    # 戶隱標籤是「積&ensp;雪」（中間有 &ensp;），数字在 <span class="num">。
    text = _text_layer(html)
    m = re.search(r"積\s*雪\s*(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_ishiuchi(html: str):
    text = _text_layer(html)
    m = re.search(r"積雪\s*(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


PARSERS = {
    "tomamu-ski-resort": _parse_tomamu,
    "kiroro-resort": _parse_kiroro,
    "sapporo-teine": _parse_teine,
    "rusutsu-resort-ski-area": _parse_rusutsu,
    "asahidake": _parse_asahidake,
    "kamui-ski-links": _parse_kamui,
    "furano-ski-resort": _parse_prince,
    "naeba-ski-resort": _parse_prince,
    "kagura-ski-resort": _parse_prince,
    "shizukuishi-ski-resort": _parse_prince,
    "sahoro": _parse_generic_snowfall,
    "hakuba-happo-one": _parse_hakubavalley,
    "hakuba-goryu": _parse_hakubavalley,
    "hakuba-47": _parse_hakubavalley,
    "hakuba-iwatake": _parse_hakubavalley,
    "hakuba-cortina": _parse_hakubavalley,
    "hakuba-norikura-onsen-ski-resort": _parse_hakubavalley,
    "hakuba-sanosaka-snow-resort": _parse_hakubavalley,
    "kashimayari-snow-resort": _parse_hakubavalley,
    "jiigatake-snow-resort": _parse_hakubavalley,
    "tsugaike-kogen": _parse_tsugaike,
    "nozawa-onsen": _parse_nozawa,
    "zao-onsen-ski-resort": _parse_zao,
    "togakushi-ski-area": _parse_togakushi,
    "kandatsu-kogen-ski-resort": _parse_ishiuchi,
    "mt-t": _parse_ishiuchi,
    "ishiuchi-maruyama-ski-resort": _parse_ishiuchi,
}


def parse_shiga_multi(html: str) -> dict[str, tuple]:
    """志賀高原協會頁：每個スキー場卡片「…気温 -8℃ 積雪 110cm」。"""
    out: dict[str, tuple] = {}
    area_map = MULTI_PAGES["https://www.shigakogen.gr.jp/lift_information/"]
    text = _text_layer(html)
    for area, rid in area_map.items():
        m = re.search(
            re.escape(area) + r"[^積]{0,120}?気温[^℃]{0,12}℃\s*積雪\s*(\d{1,4})\s*cm",
            text,
        )
        if m:
            out[rid] = (int(m.group(1)), None)
    return out


def fetch_reported(html_by_id: dict[str, str]) -> dict[str, tuple]:
    out = {}
    for rid, html in html_by_id.items():
        parser = PARSERS.get(rid, _parse_generic_snowfall)
        try:
            value = _zero_none(parser(html))
        except Exception:
            value = None
        if value:
            out[rid] = value
    return out


def fetch_multi(html_by_url: dict[str, str]) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for page_url, html in html_by_url.items():
        if "shigakogen.gr.jp" in page_url:
            try:
                parsed = parse_shiga_multi(html)
            except Exception:
                parsed = {}
            for rid, value in parsed.items():
                value = _zero_none(value)
                if value:
                    out[rid] = value
    return out


if __name__ == "__main__":
    import sys
    import urllib.request

    ua = {"User-Agent": "Mozilla/5.0 japan-snow/1.0"}
    ids = sys.argv[1:] or list(STATUS_PAGES)
    raw = {}
    for rid in ids:
        url = STATUS_PAGES.get(rid)
        if not url:
            continue
        try:
            raw[rid] = urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=60).read().decode("utf-8", "ignore")
        except Exception as exc:
            print(f"{rid}: FETCH FAIL {exc}")
    for rid, (summit, base) in sorted(fetch_reported(raw).items()):
        print(f"{rid}: summit={summit} base={base}")
