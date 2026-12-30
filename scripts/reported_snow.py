#!/usr/bin/env python3
"""Scrape resort-reported snow depth from official status pages.

Each parser takes the fetched HTML and returns (summit_cm, base_cm) or None.
Values are what the resort itself measured on the slope, so they beat
AMeDAS valley stations when present. Pages are only populated during the
season; before opening the blocks are empty or missing and we return None,
which keeps the existing AMeDAS/Open-Meteo fallback.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from datetime import datetime, timezone
from html import unescape

STATUS_PAGES = {
    "tomamu-ski-resort": "https://www.snowtomamu.jp/winter/ski/ski-slope/condition/",
    "furano-ski-resort": "https://www.princehotels.co.jp/ski/furano/winter/",
    "naeba-ski-resort": "https://www.princehotels.co.jp/ski/naeba/winter/",
    "kagura-ski-resort": "https://www.princehotels.co.jp/ski/kagura/winter/",
    "shizukuishi-ski-resort": "https://www.princehotels.co.jp/ski/shizukuishi/winter/",
    "kiroro-resort": "https://www.kiroro.co.jp/ja/dashboard/",
    "sapporo-teine": "https://sapporo-teine.com/snow/lang/en/trailstatus",
    # 2026-12-16 纜車運行數（fetch_lifts）新增兩場
    "snowcruse-onze": "https://onze.jp/",
    "otaru-tenguyama-ski-area": "https://tenguyama.ckk.chuo-bus.co.jp/",
    "sapporo-kokusai-skiing-resort": "https://sapporo-kokusai.jp/",
    "asahidake": "https://asahidake.hokkaido.jp/ja/",
    "kamui-ski-links": "https://www.kamui-skilinks.com/today/",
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
    # 2026-12-28 第一批官方雪深來源
    "adatara-kogen-ski-resort": "https://www.adatara-resort.com/ski/",
    "aizu-kogen-daikura-ski-resort": "https://daikura.net/",
    "appi-kogen-ski-resort": "https://www.appi.co.jp/",
    "asahi-prime-ski-area": "https://asahivalley.jp/winter/",
    "asahi-shizenkan-snow-park": "https://www.shizenkan.jp/",
    "budoh-snow-resort": "https://snow.budoh-resorts.jp/",
    "charmant-hiuchi-snow-resort": "https://charmant-hiuchi.jp/",
    "fu-s-snow-area": "https://www.fujino-yagai-sports.jp/winter",
    "sapporo-bankei-ski-area": "https://www.bankei.co.jp/",
    "snow-wave-park-shiratori-kogen": "https://siratori-k.jp/swp/",
    "yunomaru-ski-area": "https://yunomaru.co.jp/",
    # 2026-12-03 全站掃描第二批（官網有即時雪深欄位；內容停在舊季的站不加；
    # appi/marunuma/tangram 數值靠 JS 注入、靜態抓不稳，暫不加）
    "sapporo-kokusai-skiing-resort": "https://sapporo-kokusai.jp/",
    "blue-resort-norikura": "https://www.brnorikura.jp/",
    "grandeco-snow-resort": "https://grandecoresort.co.jp/snow/course/",
    "gransnow-okuibuki": "https://www.okuibuki.co.jp/",
    "hodaigi-ski-resort": "https://hodaigi.jp/gelande-guide/",
    "hoshino-resorts-nekoma-mountain": "https://www.nekoma.co.jp/",
    "iizuna-higashi-kogen-resort": "https://iizunaresort.com/",
    "kamui-misaka-ski": "http://misaka.kamuisp.com/",
    "meiho-ski-resort": "https://www.meihoski.co.jp/",
    "okutadami-maruyama-ski-resort": "http://okutadami.co.jp/ski/",
    "prince-hotels-and-resorts-karuizawa": "https://www.princehotels.co.jp/ski/karuizawa/winter/",
    "tambara-ski-park": "https://www.tambara.co.jp/winter/",
    "the-cupid-of-romance": "https://kijimadaira-ski.com/",
    "washigatake-ski-area": "https://ski.washigatake.jp/condition/",
    "white-world-oze-iwakura": "https://www.oze-iwakura.co.jp/ski/slopeguide/today/",
    "sky-valley-ski-area": "https://skyvalley.jp/",
    "winghills-shiratori-resort": "https://winghills.net/",
    "kusatsu-onsen-ski-resort": "https://www.932-onsen.com/winter/index",
    "hyper-bowl-tohachi": "https://tohachi.jp/",
    "aizu-kogen-takahata": "https://www.takahata-ski.net/",
    "fujiten-snow-resort": "https://www.fujiten.net/slopeguide/condition",
    "madarao-kogen-mountain-resort": "https://www.madarao.jp/ski/conditions",
    "shirakaba-resort-ikenotaira-snow-park": "https://www.shirakabaresort.jp/snowpark/",
    "kuju-forest-park": "https://www.kujyuski.co.jp/",
    "kisofukushima-ski-resort": "https://kisofukushima-ski.com/",
    "niseko-hirafu": "https://www.grand-hirafu.jp/snow/",
    "hakkoda-kokusai-ski-area": "https://www.hakkouda-p.com/cn21/pg110.html",
    # 2026-12-30 第六批官方雪深來源
    "mizuho-highland": "https://www.mizuhohighland.com/weather?id=1739",
    "takasu-snow-park": "https://www.takasu.gr.jp/condition/",
    "sun-meadows-kiyosato-ski-area": "https://www.sunmeadows.co.jp/winter/",
    "fujimi-panorama-resort": "https://www.fujimipanorama.com/snow/",
    "dynaland-ski-area": "https://www.dynaland.co.jp/condition/",
    "ryuoo-ski-park": "https://ryuoo.com/winter/gelande/",
    "biwako-valley": "https://www.biwako-valley.com/",
    "maiko-kogen-ski-resort": "https://www.maiko-resort.com/winter/gelande.html",
}

# JSON API 來源（niseko.ne.jp 二世谷聯合官網背後的 yukiyama web-api；
# EvanHome 連 api.yukiyama.biz 會 NXDOMAIN，但 web-api.yukiyama.biz 連得通）
API_PAGES = {
    "niseko-annupuri": "https://web-api.yukiyama.biz/web-api/latest-weather/backward?lang=ja&skiareaId=393",
    "niseko-village": "https://web-api.yukiyama.biz/web-api/latest-weather/backward?lang=ja&skiareaId=394",
    "niseko-hanazono": "https://web-api.yukiyama.biz/web-api/latest-weather/backward?lang=ja&skiareaId=379",
    # サホロ官方 course-info 的天気區由同一 yukiyama API 渲染（skiareaId=381）。
    "sahoro": "https://web-api.yukiyama.biz/web-api/latest-weather/backward?lang=ja&skiareaId=381",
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

SHIGA_PAGE_URL = "https://www.shigakogen.gr.jp/lift_information/"
MULTI_API_PAGES = {
    "https://system.shigakogen.gr.jp/api/lift": MULTI_PAGES[SHIGA_PAGE_URL],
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


_YUKIYAMA_MAX_AGE_DAYS = 75


def _parse_yukiyama(body: str):
    """二世谷聯合官網（niseko.ne.jp）背後的 yukiyama JSON API。

    entries 的 name 可能是 山頂/山麓、TOP/BASE 或 Peak/Base；updateDate 超過
    _YUKIYAMA_MAX_AGE_DAYS 天視為停在舊季，回 None（錯值比留空更可信）。
    """
    data = json.loads(body)
    rows = data.get("results") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return None
    summit = base = None
    newest = ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        upd = str(row.get("updateDate") or "")
        if upd > newest:
            newest = upd
        acc = row.get("snow_accumulation")
        if acc is None:
            continue
        try:
            value = int(acc)
        except (TypeError, ValueError):
            continue
        name = str(row.get("name", "")).lower()
        if summit is None and ("山頂" in name or "top" in name or "peak" in name):
            summit = value
        elif base is None and ("山麓" in name or "base" in name):
            base = value
    if newest[:4].isdigit():
        try:
            upd_dt = datetime.strptime(newest[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        if (datetime.now(timezone.utc) - upd_dt).days > _YUKIYAMA_MAX_AGE_DAYS:
            return None
    if summit is None and base is None:
        return None
    return (summit, base)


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
    # 2026-12-10 修正：官網版式會在「數字在前」（95cm Peak-depth / 50cm Base-depth）
    # 與「標籤在前」（Peak-depth 25cm）之間變換；舊寫法固定找標籤「後面」的數字，
    # 遇數字在前的版式會抓到隔壁 block 的數（把山麓 50 當山頂、漏掉真正山頂 95，
    # Evan 2026-12-10 反映）。改法：先數兩種版式各出現幾次、取多數決，再對應提取。
    # 教訓：版式會變，parser 不能綁死單方向，也要有回歸 fixture 鎖兩個方向。
    text = re.sub(r"<!--[\s\S]*?-->", " ", html)
    text = re.sub(r"<[^>]+>", " ", unescape(text))
    text = re.sub(r"\s+", " ", text)
    num = r"(\d{1,4})\s*cm"
    peak_lab = r"(?:Peak[-\s]?depth|山頂積雪)"
    base_lab = r"(?:Base[-\s]?depth|山麓積雪)"
    all_lab = peak_lab + "|" + base_lab
    # 版式A：數字在前（"95cm Peak-depth"）；版式B：標籤在前（"Peak-depth 25cm"）
    lay_a = re.findall(num + r"\s*" + all_lab, text)
    lay_b = re.findall(all_lab + r"\s*" + num, text)
    if lay_a and len(lay_a) >= len(lay_b):
        pa = re.findall(num + r"\s*" + peak_lab, text)
        ba = re.findall(num + r"\s*" + base_lab, text)
        peak = int(pa[0]) if pa else None
        base = int(ba[0]) if ba else None
    elif lay_b:
        pb = re.findall(peak_lab + r"[^0-9]{0,20}?" + num, text)
        bb = re.findall(base_lab + r"[^0-9]{0,20}?" + num, text)
        peak = int(pb[0]) if pb else None
        base = int(bb[0]) if bb else None
    else:
        return None
    if peak is None and base is None:
        return None
    return (peak, base)


def _parse_asahidake(html: str):
    m = re.search(r"積雪</th>\s*<td>\s*(\d{1,4})\s*cm", html)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_kamui(html: str):
    m = re.search(r"山頂[\s\-]*(\d{1,4})\s*cm[\s\S]{0,30}?山麓[\s\-]*(\d{1,4})\s*cm", html)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    # 新版只公布單一「積雪」值，舊版山頂／山麓欄位可能不存在。
    text = _text_layer(html)
    m = re.search(r"積雪\s*(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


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


def decode_page(body: bytes) -> str:
    """Decode Japanese HTML/JSON without silently mangling Shift_JIS pages.

    fetch_conditions.py 以前一律 utf-8/ignore，石打丸山、小樽天狗山、
    白馬等 Shift_JIS 官網會變成亂碼而 parser 回 None。先看 meta charset，
    再依 utf-8／shift_jis／cp932／euc-jp 嘗試。
    """
    head = body[:4096].decode("ascii", "ignore")
    meta = re.search(r"charset=[\"']?([\w-]+)", head, re.I)
    encodings = [meta.group(1)] if meta else []
    encodings += ["utf-8", "shift_jis", "cp932", "euc-jp"]
    for encoding in encodings:
        try:
            return body.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "ignore")


def _text_layer(html: str) -> str:
    text = re.sub(r"<!--[\s\S]*?-->", " ", html)
    text = unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    # NFKC：全形數字/單位（八甲田「積雪 ４1０ｃｍ」、坦格拉姆「５ ℃」）轉半形
    text = unicodedata.normalize("NFKC", text)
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


def _parse_white_world(html: str):
    # 四季の森ホワイトワールド尾瀬岩鞍「本日のゲレンデ情報」：
    # 上部／中間／ベース三個高度；schema 只能保留上部與ベース，中間值留在 note。
    text = _text_layer(html)
    upper = re.search(r"積雪[：:]\s*上部\s*(\d{1,4})\s*(?:cm|センチ)", text)
    base = re.search(r"積雪[：:]\s*ベース\s*(\d{1,4})\s*(?:cm|センチ)", text)
    if not upper and not base:
        return None
    return (
        int(upper.group(1)) if upper else None,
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


def _parse_tsugaike_details(html: str):
    """栂池官網：相容舊版與新增 Top/Base 英文字樣，並讀取山頂氣溫。"""
    text = _text_layer(html)
    summit = re.search(r"山頂駅(?:\s+Top)?\s*(\d{1,4})\s*cm", text)
    base = re.search(r"山麓駅(?:\s+Base)?\s*(\d{1,4})\s*cm", text)
    temp = re.search(r"山頂駅(?:\s+Top)?\s*(-?\d+(?:\.\d+)?)\s*(?:°C|℃)", text)
    if not summit and not base and not temp:
        return None
    return {
        "label": "積雪",
        "summit": int(summit.group(1)) if summit else None,
        "base": int(base.group(1)) if base else None,
        "temp": float(temp.group(1)) if temp else None,
    }


def _parse_tsugaike(html: str):
    details = _parse_tsugaike_details(html)
    if not details:
        return None
    return (details["summit"], details["base"])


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


def _parse_kokusai(html: str):
    # 札幌國際 2026-11 後新版：數字在標籤「前」——「85 cm SNOW ACCUMULATION 山頂積雪」。
    text = _text_layer(html)
    m = re.search(r"(\d{1,4})\s*cm\s+SNOW ACCUMULATION\s*(?:山頂積雪|積雪深)", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_snow_label(html: str):
    # 全站掃描第二批共用：文字層「積雪(量|:|：)? Ncm」第一個帶數字的欄位。
    # 多數場是 TODAY'S CONDITION 區塊；news 文（如 11/20 積雪20cm）在前時
    # 可能誤抓，上線時逐場人工對過輸出與頁面（2026-12-03）。
    text = _text_layer(html)
    m = re.search(r"積雪[^0-9<]{0,14}(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_charmant(html: str):
    # 夏爾曼火打的「積雪」與數值之間還有天氣、氣溫欄位。
    text = _text_layer(html)
    m = re.search(r"積雪(?:(?!積雪).){0,160}?(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_madarao_details(html: str):
    """斑尾詳細狀況頁：積雪、24H 新雪與氣溫都是官網公布值。"""
    text = _text_layer(html)
    depth = re.search(r"積雪\s+(\d{1,4})\s*cm", text)
    snow24 = re.search(r"降雪\(24H\)\s+(\d{1,4}(?:\.\d+)?)\s*cm", text)
    temp = re.search(r"気温\s+(-?\d+(?:\.\d+)?)\s*(?:°C|℃)", text)
    if not depth and not snow24 and not temp:
        return None
    return {
        "label": "積雪",
        "summit": int(depth.group(1)) if depth else None,
        "base": None,
        "d24": float(snow24.group(1)) if snow24 else None,
        "temp": float(temp.group(1)) if temp else None,
    }


def _parse_nekoma(html: str):
    # 星野貓魔新版：「積雪（山頂） 積雪（山麓） 58cm」數字在兩標籤之後。
    text = _text_layer(html)
    m = re.search(r"積雪\s*[（(]山麓[)）]\s*(\d{1,4})\s*cm", text)
    if not m:
        return None
    return (int(m.group(1)), None)


def _parse_hirafu(html: str):
    # グラン・ヒラフ官網 grand-hirafu.jp（grandhirfu.com 域名已死）：
    # 「積雪合計 山頂 105cm 山麓 20cm」。
    text = _text_layer(html)
    summit = re.search(r"山頂\s*(\d{1,4})\s*cm", text)
    base = re.search(r"山麓\s*(\d{1,4})\s*cm", text)
    if not summit and not base:
        return None
    return (
        int(summit.group(1)) if summit else None,
        int(base.group(1)) if base else None,
    )


def _parse_iizuna(html: str):
    # いいづな雪深值放在 JS 常數：snowDepth: "50cm"
    m = re.search(r'snowDepth:\s*"(\d{1,4})cm"', html)
    if not m:
        return None
    return (int(m.group(1)), None)


# ---- 纜車運行數（2026-12-16）：各回傳 (open, total)；解析官方運行狀態頁 ----
def _lifts_kiroro(html: str):
    m = re.search(r"<strong><span>(\d+)</span>/(\d+)</strong>\s*Lift\s+Open", html)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def _lifts_tomamu(html: str):
    states = re.findall(r'class="lift-name [^"]*\b(is-[a-z]+)', html)
    if not states:
        return None
    return (states.count("is-running"), len(states))


def _lifts_teine(html: str):
    # 只抓有 icon 的 LIFT STATUS 項目（list-label__title--has-icon）；雪道項目是
    # 無 icon 的 plain title、不會誤抓。再排除 Snow Escalater（電扶梯），與雪場
    # 公布「9 本纜車」口徑一致。改版若失去 icon class → 返回 None、前端退回靜態數。
    items = re.findall(
        r'<p class="list-label__title list-label__title--has-icon[^"]*"[^>]*>([^<]+)</p>[\s\S]{0,250}?<p class="list-label__status ([a-z]+)">',
        html,
    )
    items = [(n, s) for n, s in items if not re.search(r"escalat", n, re.I)]
    if not items:
        return None
    return (sum(1 for _, s in items if s == "open"), len(items))


def _lifts_onze(html: str):
    # 首頁「リフト運行状況」區塊：每條 <li><p>名稱</p><div>標記</div>；×＝未運行（開園前）。
    marks = re.findall(r"<li>\s*<p>[^<]*リフト[^<]*</p>\s*<div>([^<]*)</div>", html)
    if not marks:
        return None
    closed = sum(1 for m in marks if "×" in m or "✕" in m)
    return (len(marks) - closed, len(marks))


def _lifts_tenguyama(html: str):
    text = _text_layer(html)
    m = re.search(r"ロープウエ[イイ]\s*(運行中|運休|停止)", text)
    if not m:
        return None
    return (1 if m.group(1) == "運行中" else 0, 1)


LIFT_PARSERS = {
    "kiroro-resort": _lifts_kiroro,
    "tomamu-ski-resort": _lifts_tomamu,
    "sapporo-teine": _lifts_teine,
    "snowcruse-onze": _lifts_onze,
    "otaru-tenguyama-ski-area": _lifts_tenguyama,
}

# JSON 端點（2026-12-16 第二批）：ルスツ與二世谷聯合四場都有結構化 API，
# 比渲染頁穩——browser 只用來找端點，正式鏈路直接吃 JSON。
LIFT_SOURCES = {
    "rusutsu-resort-ski-area": "https://rusutsu.com/assets/partial/ajax/trail-and-lift/get-front.php",
    "niseko-annupuri": "https://web-api.yukiyama.biz/web-api/latest-facility/backward?lang=ja&facilityType=lift&skiareaId=393",
    "niseko-village": "https://web-api.yukiyama.biz/web-api/latest-facility/backward?lang=ja&facilityType=lift&skiareaId=394",
    "niseko-hanazono": "https://web-api.yukiyama.biz/web-api/latest-facility/backward?lang=ja&facilityType=lift&skiareaId=379",
    "niseko-hirafu": "https://web-api.yukiyama.biz/web-api/latest-facility/backward?lang=ja&facilityType=lift&skiareaId=390",
}

_RUSUTSU_OPEN = ("運転中", "減速運転")  # 減速運転＝仍運轉、計入運行數
_YUKIYAMA_OPEN = ("OPERATING", "SLOWED")  # STANDBY/SUSPENDED/CLS 不計


def _lifts_rusutsu_json(body: str):
    d = json.loads(body)
    lifts = d.get("lift") if isinstance(d, dict) else None
    if not isinstance(lifts, list) or not lifts:
        return None
    open_n = sum(
        1
        for l in lifts
        if isinstance(l, dict) and str(l.get("stat", "")) in _RUSUTSU_OPEN
    )
    return (open_n, len(lifts))


def _lifts_yukiyama_json(body: str):
    d = json.loads(body)
    rows = d.get("results") if isinstance(d, dict) else d
    if not isinstance(rows, list) or not rows:
        return None
    open_n = sum(
        1
        for r in rows
        if isinstance(r, dict) and str(r.get("status", "")) in _YUKIYAMA_OPEN
    )
    return (open_n, len(rows))


LIFT_JSON_PARSERS = {
    "rusutsu-resort-ski-area": _lifts_rusutsu_json,
    "niseko-annupuri": _lifts_yukiyama_json,
    "niseko-village": _lifts_yukiyama_json,
    "niseko-hanazono": _lifts_yukiyama_json,
    "niseko-hirafu": _lifts_yukiyama_json,
}


def fetch_lifts(html_by_id: dict, json_by_id: dict | None = None) -> dict:
    """{rid: {"open": n, "total": m}}；缺頁或解析失敗不回傳鍵（前端退回靜態纜車數）。

    html_by_id＝STATUS_PAGES 的靜態頁；json_by_id＝LIFT_SOURCES 的 JSON 端點。
    """
    out = {}
    for rid, html in html_by_id.items():
        parser = LIFT_PARSERS.get(rid)
        if not parser:
            continue
        try:
            pair = parser(html)
        except Exception:
            pair = None
        if pair and pair[1] > 0:
            out[rid] = {"open": pair[0], "total": pair[1]}
    for rid, body in (json_by_id or {}).items():
        parser = LIFT_JSON_PARSERS.get(rid)
        if not parser:
            continue
        try:
            pair = parser(body)
        except Exception:
            pair = None
        if pair and pair[1] > 0:
            out[rid] = {"open": pair[0], "total": pair[1]}
    return out


def _parse_mizuho(html: str):
    text = _text_layer(html)
    if "トップ" not in text or "ビーチコース" not in text:
        return None
    values = re.findall(r"積雪\s*(\d{1,4})\s*cm", text)
    if not values:
        return None
    return (int(values[0]), int(values[1]) if len(values) > 1 else None)


def _parse_dynaland(html: str):
    text = _text_layer(html)
    m = re.search(r"滑走可\s*(\d{1,4})\s*cm", text)
    return (int(m.group(1)), None) if m else None


def _parse_ryuoo(html: str):
    text = _text_layer(html)
    m = re.search(
        r"TODAY[’']S RYUOO[\s\S]{0,300}?雪\s*[-−]\s*\d+(?:\.\d+)?°C\s*(\d{1,4})\s*cm",
        text,
    )
    if not m:
        m = re.search(r"雪\s*[-−]\s*\d+(?:\.\d+)?°C\s*(\d{1,4})\s*cm", text)
    return (int(m.group(1)), None) if m else None


# ルスツ三山與尾瀬tokura的 AMeDAS 藤原值不進 top-level depth：
# 前者 schema 無法保留三區域，後者不是雪場實測；只保留 resorts.json 的 status/note。
PARSERS = {
    "tomamu-ski-resort": _parse_tomamu,
    "kiroro-resort": _parse_kiroro,
    "sapporo-teine": _parse_teine,
    "sapporo-kokusai-skiing-resort": _parse_kokusai,
    "asahidake": _parse_asahidake,
    "kamui-ski-links": _parse_kamui,
    "furano-ski-resort": _parse_prince,
    "naeba-ski-resort": _parse_prince,
    "kagura-ski-resort": _parse_prince,
    "shizukuishi-ski-resort": _parse_prince,
    # 小樽天狗山首頁同樣以「山頂／山麓」標籤列積雪。
    "otaru-tenguyama-ski-area": _parse_prince,
    "sahoro": _parse_yukiyama,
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
    "blue-resort-norikura": _parse_snow_label,
    "grandeco-snow-resort": _parse_snow_label,
    "gransnow-okuibuki": _parse_snow_label,
    "hodaigi-ski-resort": _parse_snow_label,
    "hoshino-resorts-nekoma-mountain": _parse_nekoma,
    "iizuna-higashi-kogen-resort": _parse_iizuna,
    "kamui-misaka-ski": _parse_snow_label,
    "meiho-ski-resort": _parse_snow_label,
    "okutadami-maruyama-ski-resort": _parse_snow_label,
    "prince-hotels-and-resorts-karuizawa": _parse_prince,
    "tambara-ski-park": _parse_snow_label,
    "the-cupid-of-romance": _parse_snow_label,
    "washigatake-ski-area": _parse_snow_label,
    "white-world-oze-iwakura": _parse_white_world,
    "sky-valley-ski-area": _parse_snow_label,
    "winghills-shiratori-resort": _parse_snow_label,
    "kusatsu-onsen-ski-resort": _parse_snow_label,
    "hyper-bowl-tohachi": _parse_snow_label,
    "aizu-kogen-takahata": _parse_snow_label,
    "fujiten-snow-resort": _parse_snow_label,
    "madarao-kogen-mountain-resort": _parse_snow_label,
    "shirakaba-resort-ikenotaira-snow-park": _parse_snow_label,
    "kuju-forest-park": _parse_snow_label,
    "kisofukushima-ski-resort": _parse_snow_label,
    "niseko-hirafu": _parse_hirafu,
    "hakkoda-kokusai-ski-area": _parse_ishiuchi,
    "niseko-annupuri": _parse_yukiyama,
    "niseko-village": _parse_yukiyama,
    "niseko-hanazono": _parse_yukiyama,
    "adatara-kogen-ski-resort": _parse_snow_label,
    "aizu-kogen-daikura-ski-resort": _parse_snow_label,
    "appi-kogen-ski-resort": _parse_snow_label,
    "asahi-prime-ski-area": _parse_snow_label,
    "asahi-shizenkan-snow-park": _parse_snow_label,
    "budoh-snow-resort": _parse_snow_label,
    "charmant-hiuchi-snow-resort": _parse_charmant,
    "fu-s-snow-area": _parse_snow_label,
    "sapporo-bankei-ski-area": _parse_snow_label,
    "snow-wave-park-shiratori-kogen": _parse_snow_label,
    "snowcruse-onze": _parse_snow_label,
    "yunomaru-ski-area": _parse_snow_label,
    # 2026-12-30 第六批
    "mizuho-highland": _parse_mizuho,
    "takasu-snow-park": _parse_snow_label,
    "sun-meadows-kiyosato-ski-area": _parse_snow_label,
    "fujimi-panorama-resort": _parse_snow_label,
    "dynaland-ski-area": _parse_dynaland,
    "ryuoo-ski-park": _parse_ryuoo,
    "biwako-valley": _parse_snow_label,
    "maiko-kogen-ski-resort": _parse_snow_label,
}


def parse_shiga_multi(html: str) -> dict[str, tuple]:
    """志賀高原協會頁：每個スキー場卡片「…気温 -8℃ 積雪 110cm」。"""
    out: dict[str, tuple] = {}
    area_map = MULTI_PAGES["https://www.shigakogen.gr.jp/lift_information/"]
    text = _text_layer(html)
    for area, rid in area_map.items():
        m = re.search(
            re.escape(area) + r"[^積]{0,120}?気温[^\u2103°]{0,12}[\u2103°]C?\s*積雪\s*(\d{1,4})\s*cm",
            text,
        )
        if m:
            out[rid] = (int(m.group(1)), None)
    return out


def parse_shiga_api(html: str) -> dict[str, dict]:
    """志賀高原官方 API：condition.snow 與 condition.temperature。"""
    data = json.loads(html)
    area_map = MULTI_PAGES[SHIGA_PAGE_URL]
    out: dict[str, dict] = {}
    for item in data:
        rid = area_map.get((item.get("name") or {}).get("ja"))
        if not rid:
            continue
        condition = item.get("condition") or {}
        snow = condition.get("snow")
        temp = condition.get("temperature")
        try:
            summit = int(snow) if snow not in (None, "") else None
        except (TypeError, ValueError):
            summit = None
        try:
            temperature = float(temp) if temp not in (None, "") else None
        except (TypeError, ValueError):
            temperature = None
        if summit is None and temperature is None:
            continue
        out[rid] = {
            "label": "積雪",
            "summit": summit,
            "base": None,
            "temp": temperature,
            "source": SHIGA_PAGE_URL,
        }
    return out


DETAIL_PARSERS = {
    "madarao-kogen-mountain-resort": _parse_madarao_details,
    "tsugaike-kogen": _parse_tsugaike_details,
}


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


def fetch_reported_details(html_by_id: dict[str, str]) -> dict[str, dict]:
    """取得官網詳細狀況頁的額外實測欄位；解析失敗不寫值。"""
    out = {}
    for rid, parser in DETAIL_PARSERS.items():
        html = html_by_id.get(rid)
        if not html:
            continue
        try:
            value = parser(html)
        except Exception:
            value = None
        if value:
            out[rid] = value
    return out


def fetch_multi(html_by_url: dict[str, str]) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for page_url, html in html_by_url.items():
        if page_url in MULTI_API_PAGES:
            try:
                details = parse_shiga_api(html)
            except Exception:
                details = {}
            for rid, detail in details.items():
                value = _zero_none((detail["summit"], detail["base"]))
                if value:
                    out[rid] = value
        elif "shigakogen.gr.jp" in page_url:
            try:
                parsed = parse_shiga_multi(html)
            except Exception:
                parsed = {}
            for rid, value in parsed.items():
                value = _zero_none(value)
                if value:
                    out[rid] = value
    return out


def fetch_multi_details(html_by_url: dict[str, str]) -> dict[str, dict]:
    """取得多雪場官方 API 的氣溫與來源，供詳細資料層套用。"""
    out: dict[str, dict] = {}
    for page_url, html in html_by_url.items():
        if page_url not in MULTI_API_PAGES:
            continue
        try:
            out.update(parse_shiga_api(html))
        except Exception:
            continue
    return out


if __name__ == "__main__":
    import sys
    import urllib.request

    ua = {"User-Agent": "Mozilla/5.0 japan-snow/1.0"}
    ids = sys.argv[1:] or (list(STATUS_PAGES) + list(API_PAGES))
    raw = {}
    for rid in ids:
        url = STATUS_PAGES.get(rid) or API_PAGES.get(rid)
        if not url:
            continue
        try:
            body = urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=60).read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            raw[rid] = decode_page(body)
        except Exception as exc:
            print(f"{rid}: FETCH FAIL {exc}")
    for rid, (summit, base) in sorted(fetch_reported(raw).items()):
        print(f"{rid}: summit={summit} base={base}")
