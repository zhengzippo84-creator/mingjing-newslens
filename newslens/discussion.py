# -*- coding: utf-8 -*-
"""Public discussion retrieval and local, extractive comment analysis.

Providers:
  * Hacker News (Algolia API) — strong for technology stories.
  * Reddit (PullPush archive) — useful when the archive has the thread.
  * Manual paste — for any comment section the user can access.

The analyser is deliberately local and inspectable: theme hits, sentiment
lexicon, representative quotes.  It does not fabricate a consensus.
"""
from __future__ import annotations

import json
import math
import re
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .config import SOURCE_MAP, STOPWORDS_EN
from .db import Database
from .feeds import FetchError, http_get
from .textutil import (
    CJK_RE,
    WORD_RE,
    clean_text,
    detect_lang,
    iso,
    normalize_title,
    parse_datetime,
    strip_html,
    title_similarity,
    tokenize,
    truncate,
    utcnow,
)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36 NewsLens/1.0"

# ---------------------------------------------------------------------------
# Theme and sentiment lexicons
# ---------------------------------------------------------------------------
THEMES: List[Dict[str, Any]] = [
    {
        "id": "ai", "name": "AI 与模型", "color": "#7dd3c7",
        "keywords": ["AI", "人工智能", "大模型", "模型", "OpenAI", "ChatGPT", "Claude", "Gemini",
                     "DeepSeek", "LLM", "agent", "智能体", "训练", "推理", "AGI", "生成式", "算法"],
    },
    {
        "id": "chips", "name": "芯片与算力", "color": "#9db7ff",
        "keywords": ["芯片", "半导体", "GPU", "英伟达", "Nvidia", "台积电", "TSMC", "AMD", "Intel",
                     "HBM", "算力", "数据中心", "晶圆", "光刻", "制程", "服务器"],
    },
    {
        "id": "product", "name": "产品与体验", "color": "#f0b35b",
        "keywords": ["产品", "功能", "发布", "上线", "更新", "手机", "iPhone", "应用", "工具",
                     "界面", "体验", "硬件", "设备", "评测", "launch", "release", "feature", "device"],
    },
    {
        "id": "price", "name": "价格与成本", "color": "#ffb86b",
        "keywords": ["价格", "定价", "涨价", "降价", "收费", "订阅", "成本", "便宜", "贵", "免费",
                     "price", "pricing", "cost", "subscription", "expensive", "cheap", "free"],
    },
    {
        "id": "privacy", "name": "隐私与安全", "color": "#ff7a7a",
        "keywords": ["隐私", "安全", "漏洞", "泄露", "攻击", "数据", "监控", "加密", "诈骗",
                     "privacy", "security", "breach", "hack", "surveillance", "encryption", "scam"],
    },
    {
        "id": "regulation", "name": "监管与政策", "color": "#c4a7ff",
        "keywords": ["监管", "政策", "法律", "法案", "合规", "处罚", "反垄断", "禁令", "审查",
                     "regulation", "policy", "law", "antitrust", "ban", "compliance", "fine"],
    },
    {
        "id": "jobs", "name": "就业与替代", "color": "#f472b6",
        "keywords": ["就业", "工作", "岗位", "裁员", "失业", "替代", "技能", "招聘", "劳动",
                     "job", "jobs", "work", "layoff", "unemployment", "replace", "hiring", "labor"],
    },
    {
        "id": "markets", "name": "市场与估值", "color": "#6ee7b7",
        "keywords": ["股价", "市值", "估值", "涨", "跌", "牛市", "熊市", "投资", "回报", "财报",
                     "stock", "shares", "valuation", "market", "bull", "bear", "invest", "earnings"],
    },
    {
        "id": "macro", "name": "宏观与利率", "color": "#93c5fd",
        "keywords": ["利率", "降息", "加息", "通胀", "GDP", "经济", "衰退", "美联储", "央行", "汇率",
                     "rate", "inflation", "economy", "recession", "Fed", "central bank", "currency"],
    },
    {
        "id": "supply", "name": "供应链与制造", "color": "#fbbf24",
        "keywords": ["供应链", "制造", "工厂", "出口", "进口", "关税", "产能", "稀土", "订单",
                     "supply chain", "manufacturing", "factory", "export", "tariff", "capacity"],
    },
    {
        "id": "energy", "name": "能源与气候", "color": "#4ade80",
        "keywords": ["能源", "电力", "石油", "天然气", "核电", "光伏", "风电", "电池", "气候", "碳",
                     "energy", "power", "oil", "gas", "nuclear", "solar", "wind", "battery", "climate"],
    },
    {
        "id": "platform", "name": "平台与垄断", "color": "#a78bfa",
        "keywords": ["平台", "垄断", "生态", "抽成", "封禁", "竞争", "并购", "应用商店",
                     "platform", "monopoly", "ecosystem", "competition", "merger", "app store"],
    },
    {
        "id": "opensource", "name": "开源与开发者", "color": "#38bdf8",
        "keywords": ["开源", "开发者", "代码", "API", "GitHub", "社区", "许可证", "模型权重",
                     "open source", "developer", "code", "community", "license", "weights"],
    },
    {
        "id": "capital", "name": "资本与融资", "color": "#f59e0b",
        "keywords": ["融资", "估值", "IPO", "上市", "风投", "基金", "收购", "独角兽",
                     "funding", "raise", "IPO", "venture", "fund", "acquisition", "unicorn"],
    },
    {
        "id": "geopolitics", "name": "地缘政治", "color": "#fb7185",
        "keywords": ["制裁", "冲突", "战争", "选举", "地缘", "出口管制", "台海", "俄乌", "中东",
                     "sanction", "conflict", "war", "election", "geopolitics", "export control"],
    },
    {
        "id": "consumer", "name": "消费者权益", "color": "#fda4af",
        "keywords": ["消费者", "用户", "退款", "售后", "质量", "体验", "维权", "广告",
                     "consumer", "user", "refund", "warranty", "quality", "ads", "advertising"],
    },
]
THEME_MAP = {t["id"]: t for t in THEMES}

POSITIVE_WORDS = [
    "good", "great", "excellent", "impressive", "love", "useful", "promising", "bullish",
    "beat", "growth", "profit", "breakthrough", "innovative", "efficient", "affordable",
    "interesting", "reasonable", "fair", "correct", "agree", "makes sense", "thanks",
    "helpful", "works", "better", "improved", "solid", "strong", "clear", "nice", "cool",
    "amazing", "prefer", "approve", "support", "robust", "good point",
    "利好", "突破", "领先", "支持", "看好", "优秀", "惊喜", "增长", "盈利", "成功",
    "创新", "高效", "便宜", "值得", "改善", "机会", "乐观", "强劲", "超预期", "有用",
    "合理", "不错", "靠谱", "清晰", "进步", "认可",
]
NEGATIVE_WORDS = [
    "bad", "awful", "terrible", "scam", "risky", "fear", "worried", "concern", "layoff",
    "crash", "bubble", "decline", "loss", "fine", "lawsuit", "breach", "monopoly", "hate",
    "refuse", "refuses", "refused", "deny", "denied", "redact", "redacting", "censorship",
    "creepy", "scary", "weird", "wrong", "problem", "issue", "concern", "risk", "worse",
    "worsen", "shouldn't", "can't", "won't", "doesn't", "isn't", "couldn't", "broke",
    "broken", "flaw", "attack", "vulnerable", "dangerous", "harmful", "troubling",
    "dislike", "suspicious", "unacceptable", "disappointing", "frustrating", "wtf",
    "yikes", "ugh", "sad", "angry", "annoying", "bloat", "enshittification", "against",
    "opposed", "distrust", "doubt", "misleading", "false", "fake", "lie", "lying",
    "deceptive", "fraud", "exploit", "abuse", "abusive", "unreliable", "fragile",
    "overkill", "bloated", "slow", "buggy", "bug", "fail", "failed", "failing",
    "利空", "泡沫", "裁员", "风险", "担忧", "质疑", "骗局", "失败", "危机", "亏损",
    "下跌", "罚款", "诉讼", "贵", "糟糕", "失控", "垄断", "悲观", "疲软", "不及预期",
    "拒绝", "隐瞒", "审查", "危险", "问题", "缺陷", "漏洞", "崩溃", "失望", "愤怒",
    "反感", "不透明", "不可靠", "造假", "欺骗", "滥用", "倒退", "恶化", "糟糕", "警惕",
]
NEGATIONS = ["not", "never", "no", "hardly", "不", "没", "未", "别", "无", "非"]


def _term_in(text: str, term: str) -> bool:
    low = text.lower()
    t = term.lower()
    if re.fullmatch(r"[a-z0-9.&+\- ]+", t) and len(t) <= 6:
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low))
    return t in low


def _theme_for(text: str) -> Optional[str]:
    best_id = None
    best_score = 0
    for theme in THEMES:
        score = 0
        for kw in theme["keywords"]:
            if _term_in(text, kw):
                score += 2 if len(kw) >= 4 else 1
        if score > best_score:
            best_score = score
            best_id = theme["id"]
    return best_id if best_score >= 1 else None


def _sentiment(text: str) -> int:
    low = text.lower()
    pos = 0
    neg = 0
    for word in POSITIVE_WORDS:
        if _term_in(low, word):
            # Flip when a negation appears in the immediate vicinity.
            idx = low.find(word.lower())
            window = low[max(0, idx - 16):idx]
            if any(n in window for n in NEGATIONS):
                neg += 1
            else:
                pos += 1
    for word in NEGATIVE_WORDS:
        if _term_in(low, word):
            idx = low.find(word.lower())
            window = low[max(0, idx - 16):idx]
            if any(n in window for n in NEGATIONS):
                pos += 1
            else:
                neg += 1
    return pos - neg


def _clean_comment(body: str) -> str:
    text = strip_html(body or "")
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _valid_comment(text: str) -> bool:
    low = text.lower()
    if len(text) < 8:
        return False
    if low in ("[deleted]", "[removed]", "deleted", "removed"):
        return False
    if "automoderator" in low or "i am a bot" in low:
        return False
    if text.count("http") > 2 and len(text) < 80:
        return False
    return True


# ---------------------------------------------------------------------------
# Hacker News
# ---------------------------------------------------------------------------
def _epoch(days: int = 30) -> int:
    return int((utcnow() - timedelta(days=days)).timestamp())


def _ordered_tokens(value: str) -> List[str]:
    out: List[str] = []
    for raw in WORD_RE.findall(value or ""):
        token = raw.lower().strip("'-’")
        if len(token) < 3 or token in STOPWORDS_EN or token.isdigit():
            continue
        if token not in out:
            out.append(token)
    return out


def _search_queries(article: Dict[str, Any]) -> List[str]:
    """Build a small ladder of queries: broad entity first, then phrase-ordered
    tokens.  Broad queries bring back candidate stories; the title/entity match
    still decides whether the thread is actually about this story."""
    entities = [
        e.get("name", "") for e in (article.get("entities") or [])
        if int(e.get("weight") or 0) >= 6
        and e.get("name") not in ("AI", "LLM", "Chip", "Cloud", "Open source", "China", "United States", "GPU")
    ]
    tokens = _ordered_tokens(article.get("title", ""))
    if article.get("lang") == "zh":
        if not entities:
            return []
        return list(dict.fromkeys([" ".join(entities[:1]), " ".join(entities[:2])]))
    queries: List[str] = []
    if entities:
        queries.append(" ".join(entities[:2]))
        queries.append(" ".join(entities[:1] + tokens[:3]))
    queries.append(" ".join(tokens[:4]))
    queries.append(" ".join(tokens[:3]))
    return [q for q in dict.fromkeys(q for q in queries if q.strip())][:3]


def search_hn(article: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    queries = _search_queries(article)
    if not queries:
        return None
    article_url = article.get("canonical_url") or article.get("url")
    entities = [e.get("name", "") for e in (article.get("entities") or []) if int(e.get("weight") or 0) >= 6]
    best = None
    best_score = 0.0
    for query in queries:
        params = {
            "query": query,
            "tags": "story",
            "hitsPerPage": "14",
            "numericFilters": f"created_at_i>{_epoch(30)}",
        }
        url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(params)
        try:
            status, body, _ = http_get(url, timeout=20, headers={"Accept": "application/json"})
            if status != 200:
                continue
            payload = json.loads(body)
        except Exception:
            continue
        for hit in payload.get("hits") or []:
            title = hit.get("title") or ""
            if not title or int(hit.get("num_comments") or 0) <= 0:
                continue
            sim = title_similarity(article.get("title", ""), title)
            entity_hits = sum(1 for e in entities if _term_in(title, e))
            score = sim + entity_hits * 0.13
            accepted = False
            if article_url and hit.get("url") and article_url == hit.get("url"):
                accepted = True
                score = 1.0
            elif entity_hits >= 2 and sim >= 0.40:
                accepted = True
            elif entity_hits == 1 and sim >= 0.50:
                accepted = True
            elif entity_hits == 0 and sim >= 0.55:
                accepted = True
            if article.get("lang") == "zh" and entity_hits < 2:
                continue
            if accepted and score > best_score:
                best_score = score
                best = hit
        if best and best_score >= 0.42:
            break
    if best is None or best_score < 0.42:
        return None
    return {
        "provider": "hn",
        "external_id": str(best.get("objectID") or ""),
        "url": f"https://news.ycombinator.com/item?id={best.get('objectID')}",
        "title": best.get("title") or "",
        "score": int(best.get("points") or 0),
        "comment_count": int(best.get("num_comments") or 0),
        "created_at": best.get("created_at"),
        "match": round(best_score, 3),
    }


def fetch_hn_comments(story: Dict[str, Any], limit: int = 120) -> List[Dict[str, Any]]:
    sid = story.get("external_id")
    if not sid:
        return []
    try:
        status, body, _ = http_get(
            f"https://hn.algolia.com/api/v1/items/{sid}",
            timeout=25, headers={"Accept": "application/json"},
        )
        if status != 200:
            return []
        payload = json.loads(body)
    except Exception:
        return []
    out: List[Dict[str, Any]] = []

    def walk(node: Dict[str, Any], depth: int) -> None:
        if len(out) >= limit or depth > 5:
            return
        for child in node.get("children") or []:
            text = _clean_comment(child.get("text") or "")
            author = child.get("author") or ""
            if text and author != "deleted" and _valid_comment(text):
                out.append({
                    "provider": "hn",
                    "external_id": str(child.get("id") or ""),
                    "author": author,
                    "body": text,
                    "score": 0,
                    "depth": depth,
                    "permalink": f"https://news.ycombinator.com/item?id={child.get('id')}",
                    "created_at": child.get("created_at"),
                })
            walk(child, depth + 1)
            if len(out) >= limit:
                return

    walk(payload, 0)
    return out


# ---------------------------------------------------------------------------
# Reddit via PullPush
# ---------------------------------------------------------------------------
def search_reddit(article: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    queries = _search_queries(article)
    if not queries:
        return None
    query = queries[0]
    params = {
        "q": query,
        "size": "15",
        "sort": "desc",
        "after": str(_epoch(30)),
    }
    url = "https://api.pullpush.io/reddit/search/submission/?" + urllib.parse.urlencode(params)
    try:
        status, body, _ = http_get(url, timeout=25, headers={"Accept": "application/json"})
        if status != 200:
            return None
        payload = json.loads(body)
    except Exception:
        return None
    items = payload.get("data") or []
    entities = [e.get("name", "") for e in (article.get("entities") or []) if int(e.get("weight") or 0) >= 6]
    best = None
    best_score = 0.0
    for item in items:
        title = item.get("title") or ""
        if not title or int(item.get("num_comments") or 0) < 1:
            continue
        sim = title_similarity(article.get("title", ""), title)
        entity_hits = sum(1 for e in entities if _term_in(title, e))
        score = sim + entity_hits * 0.12
        if article.get("url") and item.get("url") and article.get("url") == item.get("url"):
            score = 1.0
        if article.get("lang") == "zh" and entity_hits < 2:
            continue
        if score > best_score:
            best_score = score
            best = item
    if best is None or best_score < 0.5:
        return None
    return {
        "provider": "reddit",
        "external_id": str(best.get("id") or ""),
        "url": "https://www.reddit.com" + (best.get("permalink") or ""),
        "title": best.get("title") or "",
        "score": int(best.get("score") or 0),
        "comment_count": int(best.get("num_comments") or 0),
        "subreddit": best.get("subreddit") or "",
        "created_at": iso(datetime.fromtimestamp(int(best.get("created_utc") or 0), tz=timezone.utc)),
        "match": round(best_score, 3),
    }


def fetch_reddit_comments(story: Dict[str, Any], limit: int = 120) -> List[Dict[str, Any]]:
    sid = story.get("external_id")
    if not sid:
        return []
    params = {"link_id": f"t3_{sid}", "size": str(min(100, limit)), "sort": "desc"}
    url = "https://api.pullpush.io/reddit/search/comment/?" + urllib.parse.urlencode(params)
    try:
        status, body, _ = http_get(url, timeout=28, headers={"Accept": "application/json"})
        if status != 200:
            return []
        payload = json.loads(body)
    except Exception:
        return []
    out = []
    for item in (payload.get("data") or [])[:limit]:
        text = _clean_comment(item.get("body") or "")
        author = item.get("author") or ""
        if not text or author in ("AutoModerator", "deleted") or not _valid_comment(text):
            continue
        out.append({
            "provider": "reddit",
            "external_id": str(item.get("id") or ""),
            "author": author,
            "body": text,
            "score": int(item.get("score") or 0),
            "depth": 0,
            "permalink": "https://www.reddit.com" + (item.get("permalink") or ""),
            "created_at": iso(datetime.fromtimestamp(int(item.get("created_utc") or 0), tz=timezone.utc)),
        })
    return out


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
def analyze_comments(comments: Sequence[Dict[str, Any]], article: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cleaned: List[Dict[str, Any]] = []
    seen: set = set()
    for c in comments:
        body = _clean_comment(c.get("body") or "")
        if not _valid_comment(body):
            continue
        key = body[:160].lower()
        if key in seen:
            continue
        seen.add(key)
        theme = _theme_for(body)
        sentiment = _sentiment(body)
        cleaned.append({
            **c,
            "body": body,
            "theme": theme,
            "sentiment": sentiment,
        })
    if not cleaned:
        return {
            "sample_size": 0,
            "providers": [],
            "themes": [],
            "sentiment": {"positive": 0, "neutral": 0, "negative": 0, "positive_pct": 0, "neutral_pct": 0, "negative_pct": 0, "label": "暂无"},
            "quotes": [],
            "keywords": [],
            "summary": "暂未找到可接入的公开讨论。可以点击「重新检索」，或把评论区的代表性留言粘贴进来做本地分析。",
            "controversy": None,
            "method": "local-theme-extraction-v1",
            "method_note": "基于公开评论的本地抽取式摘要，样本不代表全部读者。",
            "generated_at": iso(utcnow()),
            "has_data": False,
        }

    theme_counts: Counter = Counter()
    theme_sentiment: Dict[str, List[int]] = defaultdict(list)
    theme_comments: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    provider_counts: Counter = Counter()
    sentiments = {"positive": 0, "neutral": 0, "negative": 0}
    for c in cleaned:
        provider_counts[c.get("provider", "unknown")] += 1
        if c["sentiment"] > 0:
            sentiments["positive"] += 1
        elif c["sentiment"] < 0:
            sentiments["negative"] += 1
        else:
            sentiments["neutral"] += 1
        if c["theme"]:
            theme_counts[c["theme"]] += 1
            theme_sentiment[c["theme"]].append(c["sentiment"])
            theme_comments[c["theme"]].append(c)

    total = len(cleaned)
    themes = []
    for theme_id, count in theme_counts.most_common(6):
        theme = THEME_MAP.get(theme_id, {"name": theme_id, "color": "#8b96a5"})
        vals = theme_sentiment[theme_id]
        neg = sum(1 for v in vals if v < 0)
        pos = sum(1 for v in vals if v > 0)
        candidates = sorted(
            theme_comments[theme_id],
            key=lambda c: (c.get("score") or 0) + min(len(c["body"]), 400) / 20,
            reverse=True,
        )
        quote = None
        if candidates:
            c = candidates[0]
            quote = {
                "text": truncate(c["body"], 220),
                "author": c.get("author") or "anonymous",
                "provider": c.get("provider") or "",
                "score": int(c.get("score") or 0),
                "url": c.get("permalink") or "",
            }
        themes.append({
            "id": theme_id,
            "name": theme["name"],
            "color": theme.get("color", "#8b96a5"),
            "count": count,
            "percent": round(count / max(1, total) * 100),
            "negative_share": round(neg / max(1, len(vals)) * 100),
            "positive_share": round(pos / max(1, len(vals)) * 100),
            "quote": quote,
        })

    # Show unclassified chatter too, so percentages add up honestly.
    other_comments = [c for c in cleaned if not c["theme"]]
    other_count = len(other_comments)
    if other_count > 0:
        other_neg = sum(1 for c in other_comments if c["sentiment"] < 0)
        other_pos = sum(1 for c in other_comments if c["sentiment"] > 0)
        themes.append({
            "id": "other",
            "name": "其他 / 杂谈",
            "color": "#8b96a5",
            "count": other_count,
            "percent": round(other_count / max(1, total) * 100),
            "negative_share": round(other_neg / max(1, other_count) * 100),
            "positive_share": round(other_pos / max(1, other_count) * 100),
            "quote": None,
        })

    # Global representative quotes: high engagement, sufficient substance,
    # and preferably from different themes.
    ranked = sorted(
        cleaned,
        key=lambda c: (c.get("score") or 0) + min(len(c["body"]), 500) / 18,
        reverse=True,
    )
    quotes = []
    used_themes = set()
    for c in ranked:
        if c["theme"] in used_themes and len(quotes) < 4:
            continue
        used_themes.add(c["theme"])
        quotes.append({
            "text": truncate(c["body"], 240),
            "author": c.get("author") or "anonymous",
            "provider": c.get("provider") or "",
            "score": int(c.get("score") or 0),
            "url": c.get("permalink") or "",
            "theme": THEME_MAP.get(c["theme"], {}).get("name", "其他") if c["theme"] else "其他",
        })
        if len(quotes) >= 4:
            break

    pos_pct = round(sentiments["positive"] / total * 100)
    neg_pct = round(sentiments["negative"] / total * 100)
    neu_pct = max(0, 100 - pos_pct - neg_pct)
    if pos_pct >= 45 and neg_pct <= 25:
        mood = "偏积极"
    elif neg_pct >= 45 and pos_pct <= 25:
        mood = "偏谨慎"
    elif pos_pct >= 30 and neg_pct >= 30:
        mood = "分化"
    else:
        mood = "中性"

    controversy = None
    for theme in themes:
        if theme.get("id") == "other":
            continue
        if theme["count"] >= 2 and theme["negative_share"] >= 45:
            controversy = {
                "theme": theme["name"],
                "detail": f"「{theme['name']}」下有 {theme['negative_share']}% 的相关评论持负面态度",
            }
            break

    top_themes = [t for t in themes if t["id"] != "other"]
    top_names = [t["name"] for t in top_themes[:3]]
    if len(top_names) >= 2:
        focus = f"讨论主要集中在「{top_names[0]}」（{top_themes[0]['percent']}%）与「{top_names[1]}」"
    elif top_names:
        focus = f"讨论主要集中在「{top_names[0]}」"
    else:
        focus = "讨论主题较分散"
    summary = f"在 {total} 条公开评论中，{focus}。整体情绪{mood}：{pos_pct}% 积极、{neg_pct}% 负面、{neu_pct}% 中性。"
    if total < 3:
        summary = f"样本较少（{total} 条），以下仅作方向性参考。" + summary
    if controversy:
        summary += f" 争议焦点是「{controversy['theme']}」，值得对照原文与反方材料。"
    if quotes:
        summary += " 代表性观点见下方引用。"

    # Keywords: frequency over cleaned comments, excluding stopword-ish tokens.
    token_counts: Counter = Counter()
    for c in cleaned:
        token_counts.update(tokenize(c["body"]))
    keywords = [w for w, _ in token_counts.most_common(14) if len(w) >= 2][:10]

    return {
        "sample_size": total,
        "providers": [{"id": k, "count": v} for k, v in provider_counts.most_common()],
        "themes": themes,
        "sentiment": {
            **sentiments,
            "positive_pct": pos_pct,
            "neutral_pct": neu_pct,
            "negative_pct": neg_pct,
            "label": mood,
        },
        "quotes": quotes,
        "keywords": keywords,
        "summary": summary,
        "controversy": controversy,
        "method": "local-theme-extraction-v1",
        "method_note": "基于公开评论的本地抽取式摘要，样本不代表全部读者；引文保留原作者语境。",
        "generated_at": iso(utcnow()),
        "has_data": True,
    }


def _provider_label(provider: str) -> str:
    return {"hn": "Hacker News", "reddit": "Reddit", "manual": "手动导入"}.get(provider, provider)


def discussion_payload(db: Database, article_id: str, comment_limit: int = 120) -> Dict[str, Any]:
    article = db.get_article(article_id)
    if not article:
        return {"analysis": {}, "comments": [], "discussions": []}
    comments = db.comments_for(article_id, limit=comment_limit)
    discussions = db.discussions_for(article_id)
    for d in discussions:
        d["provider_label"] = _provider_label(d.get("provider", ""))
    for c in comments:
        c["provider_label"] = _provider_label(c.get("provider", ""))
    return {
        "analysis": article.get("discussion_summary") or {},
        "comments": comments,
        "discussions": discussions,
    }


def enrich_article(db: Database, article: Dict[str, Any], force: bool = False, use_reddit: bool = True) -> Dict[str, Any]:
    """Retrieve and cache public discussion for one article.  Network failures
    degrade gracefully; they never prevent the article itself from loading."""
    article_id = article["id"]
    existing = article.get("discussion_summary") or {}
    if not force and existing.get("has_data"):
        generated = parse_datetime(existing.get("generated_at"))
        if generated and (utcnow() - generated) < timedelta(hours=8):
            return existing
    if not db.get_setting("discussion_enabled", True):
        return existing

    all_comments: List[Dict[str, Any]] = []
    providers: List[str] = []
    hn_enabled = bool(db.get_setting("hn_enabled", True))
    reddit_enabled = bool(db.get_setting("reddit_enabled", True)) and use_reddit

    if hn_enabled:
        story = search_hn(article)
        if story:
            comments = fetch_hn_comments(story)
            if comments:
                db.upsert_discussion(article_id, "hn", story)
                db.replace_comments(article_id, "hn", comments)
                all_comments.extend(comments)
                providers.append("hn")
        time.sleep(0.1)

    # Reddit is slower and its archive coverage is uneven.  Automatic passes
    # stay on HN; an explicit "重新检索" also asks Reddit.
    if reddit_enabled and (force or len(all_comments) < 6):
        story = search_reddit(article)
        if story:
            comments = fetch_reddit_comments(story)
            if comments:
                db.upsert_discussion(article_id, "reddit", story)
                db.replace_comments(article_id, "reddit", comments)
                all_comments.extend(comments)
                providers.append("reddit")
        time.sleep(0.1)

    # Keep existing manual comments in the mix.
    manual = [c for c in db.comments_for(article_id, limit=200) if c.get("provider") == "manual"]
    if manual:
        all_comments.extend(manual)
        providers.append("manual")

    if not all_comments and existing.get("has_data"):
        return existing

    analysis = analyze_comments(all_comments, article)
    analysis["providers"] = [
        {"id": p, "label": _provider_label(p),
         "count": sum(1 for c in all_comments if c.get("provider") == p)}
        for p in dict.fromkeys(providers)
    ]
    db.save_analysis(article_id, analysis)
    return analysis


def import_comments(db: Database, article_id: str, text: str) -> Dict[str, Any]:
    article = db.get_article(article_id)
    if not article:
        return {"error": "article not found"}
    lines = [line.strip() for line in re.split(r"\r?\n", text or "") if line.strip()]
    parsed: List[Dict[str, Any]] = []
    for i, line in enumerate(lines[:120]):
        line = re.sub(r"^[-*•]\s*", "", line)
        line = re.sub(r"^\d+[.)、]\s*", "", line)
        author = ""
        m = re.match(r"^\[([^\]]{1,40})\]\s*(.+)$", line)
        if m:
            author, line = m.group(1), m.group(2)
        else:
            m = re.match(r"^([^:：]{1,24})[:：]\s*(.+)$", line)
            if m and len(m.group(2)) > 8:
                author, line = m.group(1), m.group(2)
        body = _clean_comment(line)
        if len(body) < 6:
            continue
        parsed.append({
            "provider": "manual",
            "external_id": f"manual-{i}",
            "author": author or "读者导入",
            "body": body,
            "score": 0,
            "depth": 0,
            "permalink": "",
            "created_at": iso(utcnow()),
        })
    if not parsed:
        return {"error": "没有识别到有效评论，请每行粘贴一条留言。"}
    db.replace_comments(article_id, "manual", parsed)
    db.upsert_discussion(article_id, "manual", {
        "external_id": "manual",
        "url": article.get("url", ""),
        "title": "手动导入的评论区样本",
        "score": 0,
        "comment_count": len(parsed),
    })
    all_comments = [c for c in db.comments_for(article_id, limit=300)
                    if c.get("provider") in ("hn", "reddit", "manual")]
    analysis = analyze_comments(all_comments, article)
    analysis["providers"] = [
        {"id": p, "label": _provider_label(p),
         "count": sum(1 for c in all_comments if c.get("provider") == p)}
        for p in dict.fromkeys(c.get("provider", "") for c in all_comments)
    ]
    db.save_analysis(article_id, analysis)
    return analysis
