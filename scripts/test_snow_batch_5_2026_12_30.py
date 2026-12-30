#!/usr/bin/env python3
"""2026-12-30 雪況重對 fifth batch：編碼、Accept、新增 parser 與排除項。

離線測試鎖定結構與值；live 測試只檢查官網仍有值且量級合理，不鎖當日數字。
"""
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_conditions as fc  # noqa: E402
import reported_snow as rs  # noqa: E402


SAHORO_FIXTURE = json.dumps(
    {
        "results": [
            {
                "name": "山麓",
                "snow_accumulation": 80,
                "updateDate": "2026-12-30T07:00:00+09:00",
            },
            {
                "name": "山頂",
                "snow_accumulation": 120,
                "updateDate": "2026-12-30T07:00:00+09:00",
            },
        ]
    },
    ensure_ascii=False,
)


class OfflineTests(unittest.TestCase):
    def test_decode_page_shift_jis_and_utf8(self):
        html = '<html><head><meta charset="shift_jis"></head><body>積雪 80 cm</body></html>'
        text = rs.decode_page(html.encode("shift_jis"))
        self.assertIn("積雪", text)
        self.assertEqual(rs._parse_snow_label(text), (80, None))
        utf8 = "<html><body>積雪 90 cm</body></html>".encode("utf-8")
        self.assertEqual(rs._parse_snow_label(rs.decode_page(utf8)), (90, None))

    def test_white_world_new_old_and_empty(self):
        new = "<p>積雪：上部 35 cm 積雪：中間 30 cm 積雪：ベース 25 cm</p>"
        self.assertEqual(rs._parse_white_world(new), (35, 25))
        self.assertEqual(rs._parse_white_world("<p>積雪：上部 40 cm</p>"), (40, None))
        self.assertIsNone(rs._parse_white_world("<p>積雪 40 cm</p>"))
        self.assertIsNone(rs._parse_white_world("<html></html>"))

    def test_otaru_prince_template(self):
        self.assertEqual(rs._parse_prince("<p>積雪量 山頂 80 cm 山麓 50 cm</p>"), (80, 50))
        self.assertEqual(
            rs._parse_prince("<span>山頂</span><span>80</span><span class='cm'>cm</span>"),
            (80, None),
        )
        self.assertIsNone(rs._parse_prince("<html></html>"))

    def test_sahoro_yukiyama_and_empty(self):
        self.assertEqual(rs._parse_yukiyama(SAHORO_FIXTURE), (120, 80))
        self.assertIsNone(rs._parse_yukiyama('{"results": []}'))

    def test_source_exclusions_and_links(self):
        for rid in ("rusutsu-resort-ski-area", "snow-park-oze-tokura"):
            self.assertNotIn(rid, rs.STATUS_PAGES)
            self.assertNotIn(rid, rs.PARSERS)
        self.assertNotIn("sahoro", rs.STATUS_PAGES)
        self.assertIn("sahoro", rs.API_PAGES)
        self.assertIs(rs.PARSERS["sahoro"], rs._parse_yukiyama)
        resorts = json.loads((fc.ROOT / "data/resorts.json").read_text(encoding="utf-8"))["resorts"]
        by_id = {row["id"]: row for row in resorts}
        for rid in ("furano-ski-resort", "white-world-oze-iwakura"):
            self.assertEqual(rs.STATUS_PAGES[rid], by_id[rid]["links"]["status"])
        self.assertIn("status", by_id["rusutsu-resort-ski-area"]["links"])

    def test_fetch_reported_uses_new_parsers(self):
        raw = {
            "otaru-tenguyama-ski-area": "<p>積雪量 山頂 80 cm 山麓 50 cm</p>",
            "white-world-oze-iwakura": "<p>積雪：上部 35 cm 積雪：中間 30 cm 積雪：ベース 25 cm</p>",
            "sahoro": SAHORO_FIXTURE,
        }
        reported = rs.fetch_reported(raw)
        self.assertEqual(reported["otaru-tenguyama-ski-area"], (80, 50))
        self.assertEqual(reported["white-world-oze-iwakura"], (35, 25))
        self.assertEqual(reported["sahoro"], (120, 80))

    def test_block_page_detection(self):
        self.assertTrue(fc._looks_like_block_page(b'<meta name="robots" content="NOINDEX, NOFOLLOW">'))
        self.assertTrue(fc._looks_like_block_page(b"<title>Just a moment...</title>"))
        self.assertFalse(fc._looks_like_block_page(b"<html><body>ok</body></html>"))

    def test_amedas_falls_back_to_hourly_snow_map(self):
        def fake_get(url, timeout=60):
            if url.endswith("latest_time.txt"):
                return b"2026-12-30T14:10:00+09:00"
            if "20261230141000" in url:
                return json.dumps({"1": {"temp": [-5, 0]}}).encode()
            if "20261230140000" in url:
                return json.dumps({"1": {"temp": [-5, 0], "snow": [80, 0]}}).encode()
            raise RuntimeError(url)

        with mock.patch.object(fc, "get_bytes", side_effect=fake_get):
            obs_time, payload = fc.load_amedas_map()
        self.assertEqual(obs_time, "2026-12-30T14:00:00+09:00")
        self.assertEqual(payload["1"]["snow"], [80, 0])


class LiveTests(unittest.TestCase):
    def assert_live(self, rid):
        url = rs.STATUS_PAGES.get(rid) or rs.API_PAGES[rid]
        raw = fc.get_bytes(url, timeout=60)
        text = rs.decode_page(raw)
        pair = rs._zero_none(rs.PARSERS[rid](text))
        self.assertIsNotNone(pair, f"{rid}: parser returned None")
        values = [value for value in pair if value is not None]
        self.assertTrue(values)
        self.assertTrue(all(0 < value <= 300 for value in values), f"{rid}: {pair}")
        self.assertEqual(rs.fetch_reported({rid: text})[rid], pair)
        return raw, pair

    def test_live_changed_sources(self):
        for rid in (
            "furano-ski-resort",
            "kagura-ski-resort",
            "naeba-ski-resort",
            "shizukuishi-ski-resort",
            "meiho-ski-resort",
            "the-cupid-of-romance",
            "otaru-tenguyama-ski-area",
            "white-world-oze-iwakura",
            "sahoro",
        ):
            with self.subTest(rid=rid):
                self.assert_live(rid)

    def test_the_cupid_returns_html_not_cms_json(self):
        raw, _ = self.assert_live("the-cupid-of-romance")
        self.assertIn(b"<html", raw[:2000].lower())
        self.assertNotIn(raw.lstrip()[:1], b"{")


if __name__ == "__main__":
    unittest.main(verbosity=2)
