#!/usr/bin/env python3
"""2026-12-30 第六批官方雪深：離線 fixtures 與 live來源檢查。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_conditions as fc  # noqa: E402
import reported_snow as rs  # noqa: E402


MIZUHO_FIXTURE = "<p>天候情報 本日、営業中です！ トップ 山頂 ビーチコース ベース 積雪 75 cm 積雪 55 cm 新雪 0 cm</p>"
DYNALAND_FIXTURE = "<p>2026-12-30 AM5:00 Latest slope information 晴れ 滑走可 100 cm -6 °C 新雪</p>"
RYUOO_FIXTURE = "<p>Green season TODAY’S RYUOO 12/30 WED 雪 -3°C 70cm 天気予報 営業中</p>"


class OfflineTests(unittest.TestCase):
    def test_mizuho_two_areas(self):
        self.assertEqual(rs._parse_mizuho(MIZUHO_FIXTURE), (75, 55))
        self.assertEqual(rs._parse_mizuho("<p>トップ 山頂 ビーチコース ベース 積雪 70 cm</p>"), (70, None))
        self.assertIsNone(rs._parse_mizuho("<p>積雪 75 cm 積雪 55 cm</p>"))
        self.assertIsNone(rs._parse_mizuho("<html></html>"))

    def test_dynaland_and_ryuoo_templates(self):
        self.assertEqual(rs._parse_dynaland(DYNALAND_FIXTURE), (100, None))
        self.assertIsNone(rs._parse_dynaland("<p>滑走可 準備中</p>"))
        self.assertEqual(rs._parse_ryuoo(RYUOO_FIXTURE), (70, None))
        self.assertEqual(rs._parse_ryuoo("<p>雪 -5°C 65cm</p>"), (65, None))
        self.assertIsNone(rs._parse_ryuoo("<html></html>"))

    def test_label_sources(self):
        cases = {
            "takasu-snow-park": ("<p>山頂の状況 現在の積雪量 80cm 中腹の状況 現在の積雪量 60cm</p>", (80, None)),
            "sun-meadows-kiyosato-ski-area": ("<p>2026. 12.30 12:00 現在 積雪 40cm</p>", (40, None)),
            "fujimi-panorama-resort": ("<p>12/30 7:19更新 天気 晴れ 積雪 30cm</p>", (30, None)),
            "biwako-valley": ("<p>冬のびわ湖バレイを楽しもう！ 積雪30cm！</p>", (30, None)),
            "maiko-kogen-ski-resort": ("<p>Today’s -3 °C 積雪 山頂 : 65cm 雪質 圧雪</p>", (65, None)),
        }
        for rid, (html, expected) in cases.items():
            with self.subTest(rid=rid):
                self.assertEqual(rs._zero_none(rs.PARSERS[rid](html)), expected)
                self.assertEqual(rs.fetch_reported({rid: html})[rid], expected)

    def test_sources_and_multi_area_exclusions(self):
        resorts = json.loads((fc.ROOT / "data/resorts.json").read_text(encoding="utf-8"))["resorts"]
        by_id = {row["id"]: row for row in resorts}
        for rid in (
            "mizuho-highland", "takasu-snow-park", "sun-meadows-kiyosato-ski-area",
            "fujimi-panorama-resort", "dynaland-ski-area", "ryuoo-ski-park",
            "biwako-valley", "maiko-kogen-ski-resort",
        ):
            self.assertIn(rid, rs.STATUS_PAGES)
            self.assertIn(rid, rs.PARSERS)
            self.assertIn("note", by_id[rid])
        self.assertNotIn("myoko-suginohara-ski-resort", rs.STATUS_PAGES)
        self.assertNotIn("myoko-suginohara-ski-resort", rs.PARSERS)
        for rid in ("rusutsu-resort-ski-area", "snow-park-oze-tokura"):
            self.assertNotIn(rid, rs.STATUS_PAGES)
            self.assertNotIn(rid, rs.PARSERS)


class LiveTests(unittest.TestCase):
    def test_live_batch6(self):
        for rid in (
            "mizuho-highland", "takasu-snow-park", "sun-meadows-kiyosato-ski-area",
            "fujimi-panorama-resort", "dynaland-ski-area", "ryuoo-ski-park",
            "biwako-valley", "maiko-kogen-ski-resort",
        ):
            with self.subTest(rid=rid):
                text = rs.decode_page(fc.get_bytes(rs.STATUS_PAGES[rid], timeout=60))
                pair = rs._zero_none(rs.PARSERS[rid](text))
                self.assertIsNotNone(pair, f"{rid}: parser returned None")
                values = [value for value in pair if value is not None]
                self.assertTrue(values)
                self.assertTrue(all(0 < value <= 300 for value in values), f"{rid}: {pair}")
                self.assertEqual(rs.fetch_reported({rid: text})[rid], pair)


if __name__ == "__main__":
    unittest.main(verbosity=2)
