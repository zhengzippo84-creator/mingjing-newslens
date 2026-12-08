# -*- coding: utf-8 -*-
"""Text, URL and date helpers shared by the ingestion and analysis layers."""
from __future__ import annotations

import hashlib
import html as html_lib
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Iterable, List, Optional, Sequence, Set
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from .config import STOPWORDS_EN, STOPWORDS_ZH

try:  # lxml is bundled with the local runtime; stdlib remains a fallback.
    from lxml import html as lxml_html
except Exception:  # pragma: no cover - exercised only on bare Python
    lxml_html = None

UTC = timezone.utc
CJK_RE = re.compile(r"[\u3400-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'’\-]{1,}")
SPACE_RE = re.compile(r"[ \t\u00a0]+")
NEWLINE_RE = re.compile(r"\n{3,}")
TRACKING_KEYS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "spm", "from", "source", "ref", "referrer",
    "fbclid", "gclid", "mc_cid", "mc_eid", "yclid", "igshid", "share_token",
    "wt_mc", "ocid", "cmpid", "cid", "s_cid", "mod", "siteid",
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse the many date formats found in RSS/Atom without external deps."""
    if not value:
        return None
    raw = html_lib.unescape(str(value)).strip()
    if not raw:
        return None
    # RFC 822 / RFC 2822 (the RSS norm)
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        pass
    # ISO 8601, including a trailing Z and date-only strings
    candidate = raw.replace("Z", "+00:00")
    candidate = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", candidate)
    try:
        dt = datetime.fromisoformat(candidate)
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日 %H:%M",
        "%Y年%m月%d日", "%a, %d %b %Y %H:%M:%S %Z", "%d %b %Y %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=UTC)
        except Exception:
            continue
    # Last resort: pull a plausible YYYY-MM-DD out of the string.
    m = re.search(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})", raw)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=UTC)
        except ValueError:
            return None
    return None


def strip_html(value: Optional[str], keep_links: bool = False) -> str:
    if not value:
        return ""
    raw = str(value)
    if "<" not in raw or ">" not in raw:
        return clean_text(html_lib.unescape(raw))
    if lxml_html is not None:
        try:
            fragment = lxml_html.fragment_fromstring(raw, create_parent="div")
            for bad in fragment.xpath(".//script|.//style|.//noscript|.//iframe|.//svg"):
                bad.drop_tree()
            for node in fragment.xpath(".//br|.//p|.//div|.//li|.//h1|.//h2|.//h3|.//h4|.//blockquote"):
                node.tail = ("\n" + (node.tail or ""))
            text = fragment.text_content()
            if keep_links:
                links = [a.get("href") for a in fragment.xpath(".//a[@href]")]
                if links:
                    text += "\n" + "\n".join(links[:5])
            return clean_text(html_lib.unescape(text))
        except Exception:
            pass
    text = re.sub(r"(?is)<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h[1-6]>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return clean_text(html_lib.unescape(text))


def clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = SPACE_RE.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)
    return NEWLINE_RE.sub("\n\n", text).strip()


def truncate(value: Optional[str], limit: int = 220, ellipsis: str = "…") -> str:
    text = clean_text(value)
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    # Prefer a natural sentence boundary when one is close to the limit.
    for mark in ("。", "！", "？", ". ", "；", "; "):
        pos = cut.rfind(mark)
        if pos >= limit * 0.55:
            return cut[: pos + len(mark)].rstrip() + ("" if mark.endswith(" ") else ellipsis)
    return cut + ellipsis


def first_sentence(value: Optional[str], limit: int = 160) -> str:
    text = clean_text(value)
    if not text:
        return ""
    m = re.search(r"(.+?[。！？.!?])(?:\s|$)", text)
    return truncate(m.group(1) if m else text, limit)


def normalize_title(value: Optional[str]) -> str:
    title = clean_text(html_lib.unescape(value or ""))
    title = title.replace("’", "'").replace("“", '"').replace("”", '"')
    # Remove common source suffixes/prefixes.
    title = re.sub(r"\s*[-–—|｜]\s*(IT之家|36氪|钛媒体|爱范儿|少数派|量子位|雷峰网|极客公园|"
                   r"Solidot|新浪科技|新浪财经|中新财经|TechCrunch|The Verge|Ars Technica|"
                   r"WIRED|MIT Technology Review|CNBC|MarketWatch|Crunchbase News|ZDNET|"
                   r"Hacker News)\s*$", "", title, flags=re.I)
    title = re.sub(r"^(?:快讯|独家|突发|重磅|更新|视频)[:：\s]+", "", title)
    title = re.sub(r"\s+", " ", title).strip(" -–—|｜:：")
    return title


def canonical_url(url: Optional[str], base: Optional[str] = None) -> str:
    if not url:
        return ""
    raw = html_lib.unescape(str(url)).strip()
    if base:
        raw = urljoin(base, raw)
    if raw.startswith("//"):
        raw = "https:" + raw
    try:
        parts = urlsplit(raw)
    except Exception:
        return raw
    if parts.scheme not in ("http", "https"):
        return raw
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_KEYS and not k.lower().startswith("utm_")
    ]
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit(("https", host + port, path, urlencode(query), ""))


def article_id(url: str, title: str) -> str:
    seed = (canonical_url(url) or url or "") + "|" + normalize_title(title)
    return hashlib.sha1(seed.encode("utf-8", "ignore")).hexdigest()[:16]


def cjk_ratio(value: str) -> float:
    text = value or ""
    if not text:
        return 0.0
    letters = [c for c in text if not c.isspace() and not c.isdigit() and not unicodedata.category(c).startswith("P")]
    if not letters:
        return 0.0
    return len(CJK_RE.findall(text)) / max(1, len(letters))


def detect_lang(value: str) -> str:
    return "zh" if cjk_ratio(value) >= 0.12 else "en"


def _english_tokens(text: str) -> List[str]:
    out = []
    for word in WORD_RE.findall(text.lower()):
        word = word.strip("'-’")
        if len(word) < 3 or word in STOPWORDS_EN:
            continue
        # Light stemming for common plurals/gerunds.
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 4 and word.endswith("es") and not word.endswith("ses"):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


def _chinese_tokens(text: str) -> List[str]:
    out: List[str] = []
    for segment in re.findall(r"[\u3400-\u9fff]+", text):
        # Remove common stopword characters only at segment edges; bigrams are
        # more robust than a dictionary for news headlines.
        if len(segment) == 1:
            continue
        for i in range(len(segment) - 1):
            gram = segment[i:i + 2]
            if gram in STOPWORDS_ZH:
                continue
            out.append(gram)
        if len(segment) <= 6:
            out.append(segment)
    return out


def tokenize(value: str, include_single_cjk: bool = False) -> Set[str]:
    text = normalize_title(value)
    tokens: Set[str] = set(_english_tokens(text))
    tokens.update(_chinese_tokens(text))
    if include_single_cjk:
        tokens.update(c for c in CJK_RE.findall(text) if c not in STOPWORDS_ZH)
    return tokens


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def title_similarity(a: str, b: str) -> float:
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    jac = jaccard(ta, tb)
    containment = len(ta & tb) / max(1, min(len(ta), len(tb)))
    # Dice is more forgiving on short Chinese headlines than pure Jaccard.
    dice = 2 * len(ta & tb) / max(1, len(ta) + len(tb))
    return round(0.42 * jac + 0.28 * containment + 0.30 * dice, 4)


def extract_numbers(value: str) -> List[str]:
    text = value or ""
    patterns = [
        r"(?:[$€£¥￥]\s?\d[\d,.]*\s?(?:亿|万|billion|million|bn|m|k)?)",
        r"\d[\d,.]*\s?(?:%|％|亿美元|亿美元|亿元|万元|亿|万|billion|million|bn|m|k)",
        r"\b(?:19|20)\d{2}\b",
    ]
    found: List[str] = []
    for pattern in patterns:
        for m in re.findall(pattern, text, flags=re.I):
            item = m.strip()
            if item and item not in found:
                found.append(item)
    return found[:8]


def word_count(value: str) -> int:
    text = value or ""
    cjk = len(CJK_RE.findall(text))
    en = len(WORD_RE.findall(text))
    return cjk + en


def safe_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except Exception:
        return default


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def sha1(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8", "ignore")).hexdigest()


def reading_time(value: str) -> int:
    return max(1, int(math.ceil(word_count(value) / 420)))
