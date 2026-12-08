# -*- coding: utf-8 -*-
"""Explainable, deterministic credibility screening.

This is a triage layer: source tier + independent corroboration + transparency
signals - sensationalism / anonymity / thin content.  It deliberately does not
pretend to be a fact-checking oracle.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Sequence

from .config import (
    ANONYMOUS_PATTERNS,
    ATTRIBUTION_PATTERNS,
    OFFICIAL_PATTERNS,
    SENSATIONAL_PATTERNS,
    SOURCE_MAP,
    SPECULATION_PATTERNS,
)
from .textutil import clamp, extract_numbers, parse_datetime, truncate, utcnow

TIER_LABEL = {
    "official": "官方一手信源",
    1: "主流权威媒体",
    2: "行业/专业媒体",
    3: "社区/聚合信源",
}
TIER_BONUS = {"official": 20, 1: 18, 2: 14, 3: 8}


def _contains(text: str, term: str) -> bool:
    low = text.lower()
    t = term.lower()
    if re.fullmatch(r"[a-z0-9.&+\- ]+", t) and len(t) <= 6:
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low))
    return t in low


def _count(text: str, patterns: Sequence[str]) -> int:
    return sum(1 for p in patterns if _contains(text, p))


def _label(score: int) -> str:
    if score >= 80:
        return "高可信"
    if score >= 58:
        return "较可信"
    if score >= 40:
        return "待核实"
    return "存疑"


def _color(label: str) -> str:
    return {"高可信": "#6ee7b7", "较可信": "#7dd3c7", "待核实": "#f0b35b", "存疑": "#ff7a7a"}.get(label, "#8b96a5")


def score_article(article: Dict[str, Any], cluster_articles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    source = SOURCE_MAP.get(article.get("source_id", ""), {})
    title = article.get("title", "") or ""
    summary = article.get("summary", "") or ""
    content = article.get("content", "") or ""
    text = f"{title}\n{summary}\n{content[:5000]}"
    tier = source.get("tier", 2)
    base = 42
    signals: List[Dict[str, Any]] = []

    authority = TIER_BONUS.get(tier, 12)
    signals.append({
        "key": "source", "kind": "positive" if authority >= 18 else "info",
        "label": "信源等级", "delta": authority,
        "detail": TIER_LABEL.get(tier, "行业信源"),
    })

    # Independent corroboration, deduplicated by source.
    sources: Dict[str, Dict[str, Any]] = {}
    for item in cluster_articles:
        sid = item.get("source_id") or ""
        if sid and sid not in sources:
            sources[sid] = {
                "id": sid,
                "name": item.get("source_name") or SOURCE_MAP.get(sid, {}).get("name", sid),
                "url": item.get("url", ""),
                "title": item.get("title", ""),
                "tier": SOURCE_MAP.get(sid, {}).get("tier", 2),
            }
    source_count = max(1, len(sources))
    if source_count <= 1:
        corroboration = -2
        signals.append({
            "key": "corroboration", "kind": "warning", "delta": corroboration,
            "label": "单一信源",
            "detail": "尚未发现其他独立媒体跟进，建议等待交叉印证",
        })
    else:
        corroboration = {2: 10, 3: 18}.get(source_count, 24)
        if source_count >= 3:
            corroboration += 3
        signals.append({
            "key": "corroboration", "kind": "positive", "delta": corroboration,
            "label": f"{source_count} 家信源交叉",
            "detail": "不同媒体对同一事件进行了独立报道",
        })

    # Primary-source / official-document bonus.
    primary = 0
    if tier == "official":
        primary = 6
        signals.append({
            "key": "primary", "kind": "positive", "delta": primary,
            "label": "一手材料", "detail": "来自监管机构或官方发布渠道",
        })
    elif _count(text, OFFICIAL_PATTERNS) >= 1:
        primary = 4
        signals.append({
            "key": "primary", "kind": "positive", "delta": primary,
            "label": "引用官方材料", "detail": "文中出现公告、财报或监管文件等线索",
        })

    attribution = 0
    if _count(text, ATTRIBUTION_PATTERNS) >= 1:
        attribution = 5
        signals.append({
            "key": "attribution", "kind": "positive", "delta": attribution,
            "label": "消息有归属", "detail": "包含明确的消息来源、回应或可核对的表述",
        })

    specificity = 0
    numbers = extract_numbers(f"{title} {summary}")
    entities = article.get("entities") or []
    if numbers or len(entities) >= 2:
        specificity = 5
        detail = "包含具体数字或可识别主体"
        if numbers:
            detail = f"包含具体数字：{', '.join(numbers[:3])}"
        signals.append({
            "key": "specificity", "kind": "positive", "delta": specificity,
            "label": "信息具体", "detail": detail,
        })

    transparency = 0
    if article.get("author"):
        transparency += 2
    if len(content) >= 500:
        transparency += 2
    if transparency:
        signals.append({
            "key": "transparency", "kind": "info", "delta": transparency,
            "label": "文本完整度", "detail": "有署名或正文信息较完整" if transparency >= 4 else "具备部分可核对信息",
        })

    recency = 0
    published = parse_datetime(article.get("published_at"))
    if published and (utcnow() - published) <= timedelta(hours=12):
        recency = 2
        signals.append({
            "key": "recency", "kind": "info", "delta": recency,
            "label": "时效性", "detail": "发布于 12 小时内",
        })

    penalty = 0
    hits = [p for p in SENSATIONAL_PATTERNS if _contains(title, p) and p not in ("突发", "breaking", "just in")]
    if hits:
        d = -12
        penalty += d
        signals.append({
            "key": "sensational", "kind": "warning", "delta": d,
            "label": "标题情绪化", "detail": f"出现「{hits[0]}」等煽动性措辞",
        })
    if len(re.findall(r"[!！?？]", title)) >= 3 or re.search(r"[A-Z]{12,}", title):
        d = -4
        penalty += d
        signals.append({
            "key": "punctuation", "kind": "warning", "delta": d,
            "label": "排版异常", "detail": "标题存在夸张标点或全大写片段",
        })
    anon = [p for p in ANONYMOUS_PATTERNS if _contains(text, p)]
    if anon:
        d = -6
        penalty += d
        signals.append({
            "key": "anonymous", "kind": "warning", "delta": d,
            "label": "匿名消息源", "detail": f"出现「{anon[0]}」等不可直接核对的来源",
        })
    spec = [p for p in SPECULATION_PATTERNS if _contains(title, p)]
    if spec and not any(_contains(text, p) for p in OFFICIAL_PATTERNS):
        d = -4
        penalty += d
        signals.append({
            "key": "speculation", "kind": "warning", "delta": d,
            "label": "推测性表述", "detail": f"标题含「{spec[0]}」，事实尚未落地",
        })
    if len(summary) + len(content) < 160:
        d = -4
        penalty += d
        signals.append({
            "key": "thin", "kind": "warning", "delta": d,
            "label": "信息偏薄", "detail": "可读正文较少，关键细节不足",
        })

    raw_score = base + authority + corroboration + primary + attribution + specificity + transparency + recency + penalty
    score = int(round(clamp(raw_score, 8, 97)))
    label = _label(score)
    if source_count >= 3 and score < 58:
        label = "待核实"
    if score >= 80 and source_count <= 1 and tier not in ("official", 1):
        label = "较可信"
        score = min(score, 79)

    if score >= 80:
        summary_text = f"多家信源交叉，信息要素较完整；仍建议打开原文核对关键数字。"
    elif score >= 58:
        summary_text = "信源可靠度尚可，但交叉印证或一手材料有限，适合作为线索而非结论。"
    elif score >= 40:
        summary_text = "目前证据不足以形成判断，建议等待更多独立信源或官方口径。"
    else:
        summary_text = "标题或信源存在明显风险信号，请谨慎对待并优先查找原始材料。"

    source_details = list(sources.values())
    source_details.sort(key=lambda x: ({"official": 0, 1: 1, 2: 2, 3: 3}.get(x.get("tier"), 4), x.get("name", "")))
    return {
        "score": score,
        "label": label,
        "color": _color(label),
        "signals": signals,
        "sources": source_details,
        "source_count": source_count,
        "summary": summary_text,
        "method": "source-tier + cross-source + transparency - risk-markers",
        "disclaimer": "这是算法初筛，不替代人工事实核查；请以原始报道和官方材料为准。",
        "updated_at": utcnow().isoformat().replace("+00:00", "Z"),
    }
