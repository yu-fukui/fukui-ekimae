import importlib.util
import unittest
from datetime import date
from pathlib import Path

spec = importlib.util.spec_from_file_location("compose", Path(__file__).resolve().parent.parent / "scripts/compose.py")
compose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compose)


def shop(slug, category="gourmet", genre="和食", **kw):
    return {"slug": slug, "name": f"店{slug}", "zone": "ekimae", "town": "中央", "category": category,
            "genre": genre, "instagram": kw.pop("instagram", ""), "is_paid": kw.pop("is_paid", False), **kw}


class ComposeTest(unittest.TestCase):
    def test_three_slots_and_mention(self):
        shops = [shop("a", instagram="a_official"), shop("c", genre="カフェ・スイーツ", instagram="c_ig"), shop("b", genre="居酒屋", instagram="b_ig"),
                 shop("d", genre="イタリアン・フレンチ", instagram="d_ig"), shop("n", "night", "バー", instagram="n_bar")]
        items = compose.compose(date(2026, 10, 10), shops, {"seen": [], "pr_last": {}})
        # 2026-10-10 は土曜：18:30 あり。11:30 の自動紹介はやめた（12/21）
        self.assertEqual([i["scheduled_at"][11:16] for i in items], ["14:30", "18:30", "19:30"])
        dinner = items[1]["text"]
        self.assertIn("https://www.instagram.com/", dinner)
        self.assertNotIn("@", dinner.split("https://")[0])
        self.assertFalse(any(i["scheduled_at"][11:16] == "20:30" for i in items))  # 20:30 の夜のお店はやめた（11/23）

    def test_manual_posts_keep_question_slot(self):
        shops = [shop("a", instagram="a_official"), shop("c", genre="カフェ・スイーツ", instagram="c_ig"), shop("b", genre="居酒屋", instagram="b_ig"),
                 shop("d", genre="イタリアン・フレンチ", instagram="d_ig"), shop("n", "night", "バー", instagram="n_bar")]
        items = compose.compose(date(2026, 10, 10), shops, {"seen": [], "pr_last": {}}, manual=2)
        self.assertEqual([i["scheduled_at"][11:16] for i in items], ["14:30", "19:30"])

    def test_dinner_only_tue_thu_sat(self):
        shops = [shop(str(i), instagram=f"ig{i}") for i in range(10)]
        for d in range(21, 28):   # 2026-12-21 は月曜
            hms = [i["scheduled_at"][11:16] for i in compose.compose(date(2026, 12, d), shops, {"seen": [], "pr_last": {}})]
            self.assertNotIn("11:30", hms)
            self.assertEqual("18:30" in hms, date(2026, 12, d).weekday() in (1, 3, 5))

    def test_fact_goes_first_even_if_seen_but_only_once(self):
        old = compose.SHOP_FACTS
        compose.SHOP_FACTS = {"b": {"slug": "b", "fact": "公式にある意外な事実。", "url": "https://example.com/"}}
        try:
            shops = [shop("a", instagram="a_ig"), shop("b", instagram="b_ig"), shop("c", instagram="c_ig")]
            featured = {"seen": ["b"], "pr_last": {}, "facts_used": []}
            items = compose.compose(date(2026, 12, 22), shops, featured)   # 火曜
            dinner = [i for i in items if i["scheduled_at"][11:16] == "18:30"][0]["text"]
            self.assertTrue(dinner.startswith("公式にある意外な事実。"))
            self.assertEqual(featured["facts_used"], ["b"])
            items = compose.compose(date(2026, 12, 24), shops, featured)   # 木曜：b は事実つきで出したので先にしない
            dinner = [i for i in items if i["scheduled_at"][11:16] == "18:30"][0]["text"]
            self.assertFalse(dinner.startswith("公式にある意外な事実。"))
        finally:
            compose.SHOP_FACTS = old

    def test_paid_shop_gets_pr_once_per_30_days(self):
        shops = [shop("a", instagram="a_ig"), shop("p", is_paid=True, catch="駅前の老舗"), shop("n", "night", "バー", instagram="n_ig")]
        featured = {"seen": [], "pr_last": {}}
        first = compose.compose(date(2026, 10, 10), shops, featured)
        self.assertTrue(any(i["text"].startswith("【PR】") for i in first))
        self.assertIn("駅前の老舗", "\n".join(i["text"] for i in first))
        again = compose.compose(date(2026, 10, 20), shops, featured)
        self.assertFalse(any(i["text"].startswith("【PR】") for i in again))
        later = compose.compose(date(2026, 11, 9), shops, featured)
        self.assertTrue(any(i["text"].startswith("【PR】") for i in later))

    def test_no_repeat_until_all_shown(self):
        shops = [shop(str(i), instagram=f"ig{i}") for i in range(3)] + [shop("n", "night", "バー", instagram="n_ig")]
        featured = {"seen": [], "pr_last": {}}
        # 10/1 木・10/3 土・10/6 火（18:30 のある日）
        dinner = [[i for i in compose.compose(date(2026, 10, d), shops, featured) if i["scheduled_at"][11:16] == "18:30"][0]["text"] for d in (1, 3, 6)]
        self.assertEqual(len(set(dinner)), 3)

    def test_only_shops_with_instagram(self):
        shops = [shop("noig"), shop("ig", instagram="ig_ok"), shop("n0", "night", "バー"), shop("n1", "night", "バー", instagram="bar_ok")]
        for d in range(1, 6):
            items = compose.compose(date(2026, 10, d), shops, {"seen": [], "pr_last": {}})
            text = "\n".join(i["text"] for i in items)
            self.assertNotIn("店noig", text)
            self.assertNotIn("店n0", text)

    def test_shared_account_is_later_and_not_mentioned(self):
        shops = [shop("own", instagram="own_ig"), shop("chain", instagram="chain_hq", instagram_shared=True), shop("n", "night", "バー", instagram="n_ig")]
        featured = {"seen": [], "pr_last": {}}
        # 共通アカウントでない店が先（10/1 木の 18:30）。共通アカウントの店は次の 18:30（10/3 土）に回る
        first = "\n".join(i["text"] for i in compose.compose(date(2026, 10, 1), shops, featured))
        self.assertIn("店own", first)
        self.assertNotIn("店chain", first)
        later = "\n".join(i["text"] for i in compose.compose(date(2026, 10, 3), shops, featured))
        self.assertIn("店chain", later)
        self.assertNotIn("chain_hq", later)

    def test_izakaya_not_in_lunch(self):
        shops = [shop("iz", genre="居酒屋", instagram="iz_ig"), shop("wa", instagram="wa_ig"), shop("n", "night", "バー", instagram="n_ig")]
        for d in range(1, 6):
            items = compose.compose(date(2026, 10, d), shops, {"seen": [], "pr_last": {}})
            self.assertNotIn("店iz", items[0]["text"])

    def test_no_lunch_shop_not_in_lunch(self):
        shops = [shop("se336a944", genre="寿司・海鮮", instagram="s"), shop("a", instagram="a"), shop("n", "night", "バー", instagram="n")]
        items = compose.compose(date(2026, 10, 13), shops, {"seen": [], "pr_last": {}})
        self.assertNotIn("店se336a944", items[0]["text"])

    def test_skip_shop_closed_on_holiday(self):
        self.assertFalse(compose.open_on({"holiday": "日曜・祝日"}, date(2026, 10, 12)))
        self.assertTrue(compose.open_on({"holiday": "日曜・祝日"}, date(2026, 10, 13)))
        self.assertTrue(compose.open_on({"holiday": "火曜（祝日は営業）"}, date(2026, 10, 12)))
        self.assertTrue(compose.open_on({"holiday": "火曜"}, date(2026, 10, 12)))

    def test_skip_shop_closed_that_day(self):
        # 2026-10-06 は火曜
        shops = [shop("tue", instagram="t_ig", holiday="火曜"), shop("ok", instagram="o_ig", holiday="水曜"), shop("n", "night", "バー", instagram="n_ig")]
        for _ in range(3):
            items = compose.compose(date(2026, 10, 6), shops, {"seen": [], "pr_last": {}})
            self.assertNotIn("店tue", "\n".join(i["text"] for i in items))

    def test_question_slot(self):
        shops = [shop("a", instagram="a_ig"), shop("n", "night", "バー", instagram="n_ig")]
        items = compose.compose(date(2026, 10, 8), shops, {"seen": [], "pr_last": {}})
        q = [i for i in items if i["scheduled_at"][11:16] == "14:30"][0]["text"]
        self.assertIn(q, compose.QUESTIONS)
        self.assertNotIn("http", q)

    def test_skip_test_copy(self):
        shops = [shop("x-gtest", is_paid=True, instagram="x_ig"), shop("a", instagram="a_ig"), shop("n", "night", "バー", instagram="n_ig")]
        for d in range(1, 4):
            items = compose.compose(date(2026, 10, d), shops, {"seen": [], "pr_last": {}})
            self.assertNotIn("店x-gtest", "\n".join(i["text"] for i in items))


if __name__ == "__main__":
    unittest.main()


class UtmAndLunchTest(unittest.TestCase):
    def test_utm_is_added_to_shop_links(self):
        text = f"本文\n{compose.SITE}shop/s123/"
        out = compose.with_utm(text, "1130", "p-1")
        self.assertIn("shop/s123/?utm_source=threads&utm_medium=social&utm_campaign=ekimae_1130&utm_content=p-1", out)

    def test_utm_is_skipped_when_too_long(self):
        text = "あ" * 470 + f"\n{compose.SITE}shop/s123/"
        self.assertEqual(compose.with_utm(text, "1130", "p-1"), text)

    def test_evening_only_shops_are_not_lunch(self):
        self.assertFalse(compose.opens_by_noon({"hours": "18:00〜24:00"}))
        self.assertTrue(compose.opens_by_noon({"hours": "11:30〜14:00 / 17:00〜22:00"}))
        self.assertTrue(compose.opens_by_noon({"hours": ""}))

