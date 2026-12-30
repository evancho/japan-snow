#!/usr/bin/env python3
"""Write data/conditions.json from Open-Meteo and JMA AMeDAS.

Snow depth and 24h snowfall are observed when a nearby AMeDAS snow station
is reporting a normal value. Otherwise they are Open-Meteo model estimates.
48h snowfall and the daily forecast are model estimates. Temperature on the
card is the model value at the resort grid elevation, because valley stations
are often much warmer than the slope.
"""

from __future__ import annotations

import gzip
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESORTS = ROOT / "data" / "resorts.json"
OUT = ROOT / "data" / "conditions.json"
JST = timezone(timedelta(hours=9))
UA = "japan-snow/1.0 (+https://github.com/evancho/japan-snow)"
BATCH = 25
METEO = "https://api.open-meteo.com/v1/forecast"


def _looks_like_block_page(body: bytes) -> bool:
    # 部分官網對自動化 UA 會回約 900 位元組的 NOINDEX/NOFOLLOW 空殼；
    # HTTP 200 仍要視為擷取失敗，讓 get_bytes 進入重試，不能當成「官網無值」。
    head = body[:4096].decode("ascii", "ignore").lower()
    if "just a moment" in head:
        return True
    return len(body) < 4096 and ("noindex, nofollow" in head or "noindex,nofollow" in head)


def get_bytes(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                body = res.read()
                if body[:2] == b"\x1f\x8b":  # 某些日本站不分 Accept-Encoding 直接 gzip
                    body = gzip.decompress(body)
                if _looks_like_block_page(body):
                    raise RuntimeError(f"block page {url[:80]}")
                return body
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed {url[:80]}: {last}")


def valid_pair(pair) -> float | None:
    if not isinstance(pair, list) or len(pair) < 2:
        return None
    value, quality = pair[0], pair[1]
    if quality in (0, 1) and isinstance(value, (int, float)):
        return float(value)
    return None


def round1(value) -> float | None:
    if value is None:
        return None
    number = round(float(value), 1)
    if number == 0:
        return 0
    return number


def round0(value) -> int | None:
    if value is None:
        return None
    return int(round(float(value)))


def parse_local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=JST)


def _has_snow_report(payload: dict) -> bool:
    return isinstance(payload, dict) and any(
        valid_pair(row.get("snow")) is not None
        for row in payload.values()
        if isinstance(row, dict)
    )


def load_amedas_map() -> tuple[str, dict]:
    latest = get_bytes("https://www.jma.go.jp/bosai/amedas/data/latest_time.txt", timeout=30).decode().strip()
    base = datetime.fromisoformat(latest)
    latest_payload = None
    # JMA 只在整點發布 snow 深度；:10／:50 等最新 map 可能只有氣溫。
    # 向前找最近一小時內有 snow 的 map，避免整批雪深直接降級模型。
    for minutes in range(0, 61, 10):
        candidate = base - timedelta(minutes=minutes)
        stamp = candidate.strftime("%Y%m%d%H%M%S")
        url = f"https://www.jma.go.jp/bosai/amedas/data/map/{stamp}.json"
        try:
            payload = json.loads(get_bytes(url, timeout=60))
        except Exception:
            continue
        if minutes == 0:
            latest_payload = payload
        if _has_snow_report(payload):
            return candidate.isoformat(), payload
    if latest_payload is not None:
        return latest, latest_payload
    raise RuntimeError("no usable AMeDAS map")


def fetch_batch(rows: list[dict]) -> list[dict]:
    params = {
        "latitude": ",".join(f"{r['lat']:.5f}" for r in rows),
        "longitude": ",".join(f"{r['lon']:.5f}" for r in rows),
        "current": "temperature_2m,snowfall,snow_depth,weather_code",
        "hourly": "temperature_2m,snowfall,snow_depth",
        "daily": "snowfall_sum,temperature_2m_max,temperature_2m_min,weather_code",
        "timezone": "Asia/Tokyo",
        "past_days": "2",
        "forecast_days": "5",
        "wind_speed_unit": "ms",
    }
    url = METEO + "?" + urllib.parse.urlencode(params)
    data = json.loads(get_bytes(url, timeout=120))
    if isinstance(data, dict):
        data = [data]
    if len(data) != len(rows):
        raise RuntimeError(f"Open-Meteo returned {len(data)} rows for {len(rows)}")
    return data


def summarize(row: dict, block: dict, obs_time: str, obs_row: dict | None) -> dict | None:
    current = block.get("current") or {}
    hourly = block.get("hourly") or {}
    daily = block.get("daily") or {}
    if not current and not daily:
        return None
    try:
        now = parse_local(current.get("time") or hourly.get("time", [None])[-1])
    except Exception:
        now = datetime.now(JST)

    times = hourly.get("time") or []
    snows = hourly.get("snowfall") or []
    d24 = 0.0
    d48 = 0.0
    seen = 0
    for stamp, amount in zip(times, snows):
        if amount is None:
            continue
        seen += 1
        ts = parse_local(stamp)
        if now - timedelta(hours=48) < ts <= now:
            d48 += float(amount)
        if now - timedelta(hours=24) < ts <= now:
            d24 += float(amount)
    if seen == 0:
        d24 = d48 = None

    depth_m = current.get("snow_depth")
    model_depth = None if depth_m is None else round0(float(depth_m) * 100)
    model_temp = round1(current.get("temperature_2m"))
    model_ele = block.get("elevation")
    model_ele = None if model_ele is None else int(round(float(model_ele)))

    dates = daily.get("time") or []
    snow_sum = daily.get("snowfall_sum") or []
    tmax = daily.get("temperature_2m_max") or []
    tmin = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []
    today = now.date().isoformat()
    forecast = []
    for i, day in enumerate(dates):
        if day < today:
            continue
        forecast.append(
            [
                day,
                round1(snow_sum[i] if i < len(snow_sum) else None),
                round1(tmax[i] if i < len(tmax) else None),
                round1(tmin[i] if i < len(tmin) else None),
                None if i >= len(codes) or codes[i] is None else int(codes[i]),
            ]
        )
        if len(forecast) == 5:
            break
    fc3_vals = [item[1] for item in forecast[:3] if item[1] is not None]
    fc3 = round1(sum(fc3_vals)) if fc3_vals else None

    obs = None
    obs_depth = None
    obs_d24 = None
    obs_temp = None
    station = row.get("amedas")
    if station and obs_row:
        obs_depth = valid_pair(obs_row.get("snow"))
        obs_d24 = valid_pair(obs_row.get("snow24h"))
        obs_temp = valid_pair(obs_row.get("temp"))
        # Some hours only publish snow1h / snow6h / snow12h.
        if obs_d24 is None:
            for key, hours in (("snow12h", 12), ("snow6h", 6), ("snow1h", 1)):
                piece = valid_pair(obs_row.get(key))
                if piece is not None and hours >= 12:
                    obs_d24 = piece
                    break
        ele_diff = None
        if station.get("ele") is not None and model_ele is not None:
            ele_diff = abs(float(station["ele"]) - model_ele)
        obs = {
            "id": station["id"],
            "zh": station.get("zh") or station.get("ja"),
            "ja": station.get("ja"),
            "dist": station.get("dist"),
            "ele": station.get("ele"),
            "time": obs_time,
        }
        if obs_temp is not None:
            obs["temp"] = round1(obs_temp)
        if obs_depth is not None:
            obs["depth"] = round0(obs_depth)
        if obs_d24 is not None:
            obs["d24"] = round1(obs_d24)
        if ele_diff is not None:
            obs["ele_diff"] = int(round(ele_diff))
        close = (station.get("dist") or 99) <= 12 and (ele_diff is None or ele_diff <= 500)
    else:
        close = False

    if obs and obs.get("depth") is not None and close:
        depth, depth_kind = obs["depth"], "obs"
    else:
        depth, depth_kind = model_depth, "est"
    if obs and obs.get("d24") is not None and close:
        snow24, snow24_kind = obs["d24"], "obs"
    else:
        snow24, snow24_kind = (None if d24 is None else round1(d24)), "est"

    item = {
        "temp": model_temp,
        "temp_kind": "est",
        "depth": depth,
        "depth_kind": depth_kind,
        "d24": snow24,
        "d24_kind": snow24_kind,
        "d48": None if d48 is None else round1(d48),
        "d48_kind": "est",
        "wx": None if current.get("weather_code") is None else int(current["weather_code"]),
        "ele": model_ele,
        "fc": forecast,
        "fc3": fc3,
        "model_depth": model_depth,
    }
    if obs:
        item["obs"] = obs
    if depth is None and model_temp is None and not forecast:
        return None
    return item


def carry_over_reported(
    by_id: dict,
    prev_by_id: dict,
    prev_updated: str | None,
    failed_ids: set,
) -> int:
    """官網擷取失敗時維持上一次官網值，不降級成模型／觀測站推估。

    Evan 規則（2026-12-11）：雪場在開放期間（上一次 depth_kind=resort，
    代表官網當時有在報數據），這次官網擷取失敗（多為瞬時逾時）時，
    維持上一次的 depth／rep，不切回 Open-Meteo 推估；上一次若已是
    推估或沒有數據則不沿用，照原本推估路徑走。rep_carried 記錄上次的
    更新時間戳，方便判斷數據維持了多久。
    """
    carried = 0
    for rid in sorted(failed_ids):
        item = by_id.get(rid)
        prev = prev_by_id.get(rid)
        if not item or not prev:
            continue
        if prev.get("depth_kind") != "resort":
            continue
        rep = prev.get("rep")
        if not rep:
            continue
        depth = prev.get("depth")
        if depth is None:
            depth = max(rep.get("summit") or 0, rep.get("base") or 0) or None
        if depth is None:
            continue
        item["rep"] = rep
        item["depth"] = depth
        item["depth_kind"] = "resort"
        item["rep_carried"] = prev_updated or True
        carried += 1
    return carried


def main() -> None:
    resorts = json.loads(RESORTS.read_text(encoding="utf-8"))["resorts"]
    print(f"resorts {len(resorts)}", flush=True)
    obs_time, obs_map = load_amedas_map()
    snow_reports = 0
    for row in obs_map.values():
        if valid_pair(row.get("snow")) is not None:
            snow_reports += 1
    print(f"AMeDAS {obs_time} snow values {snow_reports}", flush=True)

    by_id = {}
    failures = []
    for start in range(0, len(resorts), BATCH):
        chunk = resorts[start : start + BATCH]
        try:
            blocks = fetch_batch(chunk)
        except Exception as exc:  # noqa: BLE001
            print(f"batch {start} failed: {exc}", flush=True)
            # Split once so one bad coordinate doesn't drop the whole batch.
            blocks = []
            for row in chunk:
                try:
                    blocks.append(fetch_batch([row])[0])
                    time.sleep(0.4)
                except Exception as inner:  # noqa: BLE001
                    blocks.append(None)
                    failures.append(row["id"] + ": " + str(inner))
        for row, block in zip(chunk, blocks):
            if not block:
                failures.append(row["id"])
                continue
            got_lat = block.get("latitude")
            if got_lat is not None and abs(float(got_lat) - row["lat"]) > 0.2:
                failures.append(row["id"] + ": lat mismatch")
                continue
            obs_row = None
            station = row.get("amedas")
            if station:
                obs_row = obs_map.get(station["id"])
            item = summarize(row, block, obs_time, obs_row)
            if item:
                by_id[row["id"]] = item
            else:
                failures.append(row["id"] + ": empty")
        print(f"  {min(start + BATCH, len(resorts))}/{len(resorts)}", flush=True)
        time.sleep(0.8)

    coverage = len(by_id) / max(len(resorts), 1)
    print(f"coverage {len(by_id)}/{len(resorts)} ({coverage:.1%}) failures {len(failures)}", flush=True)
    if failures[:8]:
        print("failures:", "; ".join(failures[:8]), flush=True)
    if coverage < 0.9:
        raise SystemExit("not enough resorts updated; leaving the previous file in place")

    # Resort-reported snow depth from official status pages. When a resort
    # publishes its own slope measurement it beats valley AMeDAS/model values.
    reported_ok = 0
    try:
        from reported_snow import API_PAGES, LIFT_SOURCES, MULTI_API_PAGES, STATUS_PAGES, decode_page, fetch_lifts, fetch_multi, fetch_multi_details, fetch_reported, fetch_reported_details
        prev_by_id: dict = {}
        prev_updated = None
        try:
            prev_doc = json.loads(OUT.read_text(encoding="utf-8"))
            prev_by_id = prev_doc.get("resorts") or {}
            prev_updated = prev_doc.get("updated")
        except Exception:  # noqa: BLE001
            pass

        raw_pages = {}
        for rid, page_url in list(STATUS_PAGES.items()) + list(API_PAGES.items()):
            try:
                raw_pages[rid] = decode_page(get_bytes(page_url, timeout=60))
            except Exception as exc:  # noqa: BLE001
                print(f"reported fetch failed {rid}: {exc}", flush=True)
        raw_multi = {}
        for page_url in MULTI_API_PAGES:
            try:
                raw_multi[page_url] = decode_page(get_bytes(page_url, timeout=60))
            except Exception as exc:  # noqa: BLE001
                print(f"reported multi fetch failed {page_url}: {exc}", flush=True)
        lift_pages = {}
        for rid, page_url in LIFT_SOURCES.items():
            try:
                lift_pages[rid] = decode_page(get_bytes(page_url, timeout=60))
            except Exception as exc:  # noqa: BLE001
                print(f"lift fetch failed {rid}: {exc}", flush=True)
        merged = dict(fetch_reported(raw_pages))
        for rid, value in fetch_multi(raw_multi).items():
            merged.setdefault(rid, value)  # 滑雪場自身頁優先於協會總頁
        for rid, (summit, base) in merged.items():
            item = by_id.get(rid)
            if not item:
                continue
            item["rep"] = {"summit": summit, "base": base}
            best = max(summit or 0, base or 0)
            if best > 0:
                item["depth"] = best
                item["depth_kind"] = "resort"
                reported_ok += 1
        details = fetch_reported_details(raw_pages)
        details.update(fetch_multi_details(raw_multi))
        for rid, detail in details.items():
            item = by_id.get(rid)
            if not item:
                continue
            rep = item.setdefault("rep", {})
            rep["source"] = detail.get("source") or STATUS_PAGES.get(rid) or API_PAGES.get(rid)
            if detail.get("label"):
                rep["label"] = detail["label"]
            best = max(detail.get("summit") or 0, detail.get("base") or 0)
            if best > 0:
                item["depth"] = best
                item["depth_kind"] = "resort"
                rep["summit"] = detail.get("summit")
                rep["base"] = detail.get("base")
                if detail.get("d24") is not None:
                    item["d24"] = detail["d24"]
                    item["d24_kind"] = "resort"
                if detail.get("temp") is not None:
                    item["temp"] = detail["temp"]
                    item["temp_kind"] = "resort"
        # Evan 規則（2026-12-11）：官網擷取失敗時維持上次官網值，不降級成推估
        failed_ids = (set(STATUS_PAGES) | set(API_PAGES)) - set(raw_pages)
        for page_url, area in MULTI_API_PAGES.items():
            if page_url not in raw_multi:
                failed_ids.update(area.values())
        carried = carry_over_reported(by_id, prev_by_id, prev_updated, failed_ids)
        if carried:
            print(
                f"carried over last resort depth for {carried} resorts (official fetch failed)",
                flush=True,
            )
        lifts = fetch_lifts(raw_pages, lift_pages)
        for rid, lv in lifts.items():
            item = by_id.get(rid)
            if item:
                item["lifts"] = lv
        if lifts:
            print(f"lift status applied to {len(lifts)} resorts", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"reported snow step skipped: {exc}", flush=True)
    print(f"resort-reported depth applied to {reported_ok} resorts", flush=True)

    payload = {
        "updated": datetime.now(JST).isoformat(timespec="seconds"),
        "timezone": "Asia/Tokyo",
        "obs_time": obs_time,
        "sources": {
            "model": "Open-Meteo",
            "obs": "JMA AMeDAS",
            "resort": "ski resort official status pages",
        },
        "resorts": by_id,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    depths = [v["depth"] for v in by_id.values() if isinstance(v.get("depth"), (int, float))]
    positive = sum(1 for n in depths if n > 0)
    print(f"wrote {OUT} positive snow {positive} max {max(depths) if depths else 0}", flush=True)


if __name__ == "__main__":
    main()
