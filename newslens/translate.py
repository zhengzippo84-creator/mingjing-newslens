# -*- coding: utf-8 -*-
"""Machine translation for foreign-language stories.

MyMemory's public endpoint is used because it requires no API key and works
from the local network used by this project.  Results are cached in SQLite;
we never translate the same story twice unless the reader explicitly asks.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Optional

from .db import Database
from .feeds import FetchError, http_get
from .textutil import clean_text, truncate

MYMEMORY_URL = "https://api.mymemory.translated.net/get"
# MyMemory raises the anonymous quota when a contact email is supplied.  This
# is a local placeholder, not a mailbox we read; it simply avoids the 429 wall.
MYMEMORY_EMAIL = "newslens@example.com"
_lock = threading.Lock()
_last_call = 0.0
MIN_INTERVAL = 0.75


class TranslationError(Exception):
    pass


def _rate_limit() -> None:
    global _last_call
    with _lock:
        now = time.time()
        wait = MIN_INTERVAL - (now - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def _request(text: str, source: str, target: str) -> str:
    _rate_limit()
    params = urllib.parse.urlencode({
        "q": text,
        "langpair": f"{source}|{target}",
        "de": MYMEMORY_EMAIL,
    })
    last_error: Optional[Exception] = None
    for attempt in range(3):
        try:
            status, body, _ = http_get(
                f"{MYMEMORY_URL}?{params}", timeout=30,
                headers={"Accept": "application/json"},
            )
        except FetchError as exc:
            last_error = exc
            message = str(exc)
            if "429" in message or "timed out" in message.lower() or "timeout" in message.lower():
                time.sleep(1.2 * (attempt + 1))
                continue
            raise TranslationError(f"翻译服务连接失败：{exc}") from exc
        if status == 429:
            last_error = TranslationError("翻译服务繁忙（429）")
            time.sleep(1.2 * (attempt + 1))
            continue
        if status != 200:
            raise TranslationError(f"翻译服务返回 HTTP {status}")
        try:
            payload = json.loads(body)
        except Exception as exc:
            raise TranslationError("翻译服务返回格式异常") from exc
        if payload.get("quotaFinished"):
            raise TranslationError("翻译服务今日额度已用完")
        response_status = payload.get("responseStatus")
        if response_status in (429, 403, 500, 502, 503, 504):
            last_error = TranslationError(f"翻译服务繁忙（{response_status}）")
            time.sleep(1.2 * (attempt + 1))
            continue
        data = payload.get("responseData") or {}
        translated = data.get("translatedText") or ""
        if not translated:
            details = payload.get("responseDetails") or "没有返回译文"
            raise TranslationError(str(details)[:160])
        return html_lib.unescape(translated).strip()
    raise TranslationError(f"翻译服务暂时不可用，请稍后重试：{last_error or '未知错误'}")


def _split_chunks(text: str, limit: int = 450) -> List[str]:
    text = clean_text(text)
    if len(text) <= limit:
        return [text]
    # Split on paragraphs first, then sentences, keeping chunks under the API
    # limit.  Titles are short; summaries are usually one or two chunks.
    pieces: List[str] = []
    for paragraph in re.split(r"\n{2,}", text):
        if len(paragraph) <= limit:
            pieces.append(paragraph)
            continue
        sentences = re.split(r"(?<=[.!?。！？])\s+", paragraph)
        current = ""
        for sentence in sentences:
            if len(current) + len(sentence) + 1 > limit and current:
                pieces.append(current.strip())
                current = sentence
            else:
                current = (current + " " + sentence).strip()
        if current:
            pieces.append(current.strip())
    return [p for p in pieces if p]


def translate_text(text: str, source: str = "en", target: str = "zh-CN") -> str:
    text = clean_text(text)
    if not text:
        return ""
    if len(text) > 1200:
        text = truncate(text, 1200, "")
    chunks = _split_chunks(text)
    translated_chunks = []
    for chunk in chunks:
        translated_chunks.append(_request(chunk, source, target))
    # Preserve paragraph breaks where possible.
    return "\n\n".join(translated_chunks).strip()


def translate_article(db: Database, article: Dict[str, Any], force: bool = False) -> Optional[Dict[str, Any]]:
    if not article:
        return None
    if article.get("scope") == "domestic" or article.get("lang") == "zh":
        return None
    existing = db.get_translation(article["id"])
    if existing and existing.get("title_zh") and not force:
        return existing

    title = clean_text(article.get("title", ""))
    summary = clean_text(article.get("summary", ""))
    if not title:
        return None
    # A visible separator survives MyMemory's newline normalisation better
    # than a blank line, and lets us align title and summary afterwards.
    raw = title + ("\n[[SEP]]\n" + summary if summary else "")
    source = article.get("lang") or "en"
    if source not in ("en", "fr", "de", "es", "it", "pt", "ja", "ko", "ar", "tr"):
        source = "en"
    try:
        translated = translate_text(raw, source=source, target="zh-CN")
    except TranslationError as exc:
        # Keep the error in the cache so the UI can explain what happened,
        # but do not pretend a translation exists.
        db.save_translation(article["id"], "", "", source_lang=source, error=str(exc))
        raise

    if summary:
        parts = re.split(r"\s*\[\[SEP\]\]\s*", translated, maxsplit=1)
        if len(parts) == 1:
            # Some providers drop the marker; fall back to the first line.
            parts = translated.split("\n", 1)
        title_zh = clean_text(parts[0])
        summary_zh = clean_text(parts[1]) if len(parts) > 1 else ""
    else:
        title_zh = clean_text(translated)
        summary_zh = ""
    if not title_zh:
        title_zh = translated
    return db.save_translation(
        article["id"], title_zh, summary_zh,
        source_lang=source, target_lang="zh-CN", provider="MyMemory",
    )
