# -*- coding: utf-8 -*-
"""Offline unit tests for the deterministic parts of NewsLens."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import timedelta

from newslens.classify import auto_categories, classify_domain, extract_entities
from newslens.credibility import score_article
from newslens.db import Database
from newslens.discussion import analyze_comments
from newslens.service import build_clusters
from newslens.textutil import article_id, canonical_url, iso, normalize_title, parse_datetime, utcnow


def make_article(**overrides):
    base = {
        "id": "a1",
        "title": "OpenAI 发布新一代模型，推理成本下降 40%",
        "summary": "OpenAI 表示，新模型在多项基准上提升，并将 API 价格下调。",
        "content": "OpenAI 在官方博客中表示，新模型在推理任务上提升了 40%，API 价格同步下调。" * 4,
        "source_id": "techcrunch",
        "source_name": "TechCrunch",
        "url": "https://example.com/a",
        "canonical_url": "https://example.com/a",
        "published_at": iso(utcnow()),
        "lang": "zh",
        "domain": "tech",
        "subdomain": "ai",
        "country": "美国",
        "scope": "international",
        "tags": ["AI"],
        "entities": [{"name": "OpenAI", "kind": "company", "weight": 10}],
        "content_type": "news",
        "author": "Reporter",
    }
    base.update(overrides)
    return base


class TextTests(unittest.TestCase):
    def test_normalize_title(self):
        self.assertEqual(normalize_title("OpenAI 发布新模型 - IT之家"), "OpenAI 发布新模型")
        self.assertEqual(normalize_title("快讯：某公司融资 1 亿美元"), "某公司融资 1 亿美元")

    def test_canonical_url(self):
        url = canonical_url("https://www.example.com/a/?utm_source=x&id=2#top")
        self.assertEqual(url, "https://example.com/a?id=2")

    def test_date(self):
        self.assertIsNotNone(parse_datetime("Sat, 05 Dec 2026 15:15:29 GMT"))
        self.assertIsNotNone(parse_datetime("2026-12-05T15:15:29Z"))
        self.assertIsNone(parse_datetime("not a date"))

    def test_article_id_stable(self):
        a = article_id("https://example.com/a?utm_source=x", "标题")
        b = article_id("https://example.com/a", "标题")
        self.assertEqual(a, b)


class ClassifyTests(unittest.TestCase):
    def test_ai(self):
        domain, sub, tags = classify_domain("OpenAI 发布新模型", "推理成本下降", "techcrunch")
        self.assertEqual(domain, "tech")
        self.assertEqual(sub, "ai")
        self.assertIn("AI", tags)

    def test_money(self):
        domain, sub, _ = classify_domain("英伟达财报营收超预期，股价上涨", "数据中心业务增长", "cnbc")
        self.assertEqual(domain, "money")
        self.assertIn(sub, ("companies", "markets"))

    def test_policy(self):
        domain, sub, _ = classify_domain("欧盟对平台启动反垄断调查", "数据合规与处罚", "arstechnica")
        self.assertEqual(domain, "policy")
        self.assertEqual(sub, "tech-policy")

    def test_social_unrest_not_filtered(self):
        domain, sub, tags = classify_domain("法国多地爆发暴乱，示威者与警察发生冲突", "", "france24")
        self.assertEqual(domain, "society")
        self.assertEqual(sub, "unrest")
        self.assertIn("社会动荡", tags)

    def test_election(self):
        domain, sub, _ = classify_domain("美国大选投票开始，候选人最后冲刺", "", "npr_world")
        self.assertEqual(domain, "society")
        self.assertEqual(sub, "elections")

    def test_entities(self):
        names = [e["name"] for e in extract_entities("英伟达 CEO 黄仁勋与 OpenAI 的 Sam Altman 会面")]
        self.assertIn("Nvidia", names)
        self.assertIn("Jensen Huang", names)
        self.assertIn("OpenAI", names)

    def test_auto_categories(self):
        a = make_article(credibility_score=85, cluster_size=3, content_type="analysis")
        cats = auto_categories(a)
        self.assertIn("deep", cats)
        self.assertNotIn("verify", cats)


class CredibilityTests(unittest.TestCase):
    def test_cross_source_beats_single(self):
        a = make_article()
        single = score_article(a, [a])
        other = make_article(id="a2", source_id="cnbc", source_name="CNBC", url="https://example.com/b")
        multi = score_article(a, [a, other])
        self.assertGreater(multi["score"], single["score"])
        self.assertEqual(multi["source_count"], 2)
        self.assertTrue(any(s["key"] == "corroboration" for s in multi["signals"]))

    def test_sensational_penalty(self):
        normal = make_article(title="OpenAI 发布新模型")
        loud = make_article(title="震惊！OpenAI 彻底失控，行业一夜变天！！！")
        self.assertLess(score_article(loud, [loud])["score"], score_article(normal, [normal])["score"])

    def test_labels(self):
        a = make_article()
        self.assertIn(score_article(a, [a])["label"], ("高可信", "较可信", "待核实", "存疑"))


class ClusteringTests(unittest.TestCase):
    def test_same_story_clusters(self):
        now = utcnow()
        a = make_article(id="1", title="天问二号完成首次小行星采样", source_id="ithome", published_at=iso(now),
                         url="https://example.com/a1", canonical_url="https://example.com/a1")
        b = make_article(id="2", title="天问二号探测器首次成功开展小行星采样", source_id="36kr",
                         published_at=iso(now - timedelta(minutes=20)),
                         url="https://example.com/a2", canonical_url="https://example.com/a2")
        groups = build_clusters([a, b])
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 2)

    def test_unrelated_stays_separate(self):
        now = utcnow()
        a = make_article(id="1", title="天问二号完成首次小行星采样", published_at=iso(now),
                         url="https://example.com/space", canonical_url="https://example.com/space")
        b = make_article(id="2", title="英伟达发布新一代 GPU", published_at=iso(now),
                         url="https://example.com/gpu", canonical_url="https://example.com/gpu")
        groups = build_clusters([a, b])
        self.assertEqual(len(groups), 2)


class CommentTests(unittest.TestCase):
    def test_themes_and_sentiment(self):
        comments = [
            {"provider": "hn", "author": "a", "body": "The price is way too expensive and the privacy risk is scary.", "score": 10},
            {"provider": "hn", "author": "b", "body": "This is a great breakthrough, very useful for developers.", "score": 8},
            {"provider": "hn", "author": "c", "body": "Regulation will kill this product before it ships.", "score": 6},
        ]
        result = analyze_comments(comments)
        self.assertEqual(result["sample_size"], 3)
        self.assertTrue(result["themes"])
        self.assertGreater(result["sentiment"]["positive"] + result["sentiment"]["negative"], 0)
        self.assertIn("条公开评论", result["summary"])
        self.assertTrue(result["has_data"])

    def test_empty(self):
        result = analyze_comments([])
        self.assertFalse(result["has_data"])
        self.assertEqual(result["sample_size"], 0)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "test.db"))
        self.db.init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_upsert_and_query(self):
        a = make_article()
        self.db.upsert_articles([a])
        items, total = self.db.query_articles(q="OpenAI")
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["id"], "a1")
        self.assertEqual(self.db.stats()["total"], 1)

    def test_favorite(self):
        self.db.upsert_articles([make_article(credibility_score=85, cluster_size=3)])
        result = self.db.toggle_favorite("a1", True)
        self.assertTrue(result["is_favorite"])
        self.assertTrue(result["favorite_categories"])
        self.assertEqual(self.db.favorite_counts()["all"], 1)

    def test_retention(self):
        old = make_article(id="old", published_at=iso(utcnow() - timedelta(days=40)))
        new = make_article(id="new", published_at=iso(utcnow()))
        self.db.upsert_articles([old, new])
        result = self.db.cleanup(30)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(self.db.count_articles(), 1)

    def test_region_filter(self):
        domestic = make_article(id="cn", source_id="ithome", source_name="IT之家",
                                country="中国", scope="domestic", url="https://example.com/cn",
                                canonical_url="https://example.com/cn")
        foreign = make_article(id="fr", source_id="france24", source_name="France 24",
                               country="法国", scope="international", url="https://example.com/fr",
                               canonical_url="https://example.com/fr")
        self.db.upsert_articles([domestic, foreign])
        items, total = self.db.query_articles(scope="domestic")
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["country"], "中国")
        regions = self.db.region_counts()
        self.assertEqual(regions["scopes"]["domestic"], 1)
        self.assertEqual(regions["scopes"]["international"], 1)


if __name__ == "__main__":
    unittest.main()
