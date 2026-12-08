# -*- coding: utf-8 -*-
"""RSS/Atom and Hacker News ingestion."""
from __future__ import annotations

import gzip
import html as html_lib
import io
import json
import re
import ssl
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urljoin

from .classify import classify_domain, content_type, extract_entities
from .config import SOURCE_MAP
from .textutil import (
    canonical_url,
    clean_text,
    detect_lang,
    extract_numbers,
    first_sentence,
    iso,
    normalize_title,
    parse_datetime,
    strip_html,
    truncate,
    utcnow,
)

try:
    from lxml import etree
except Exception:  # pragma: no cover
    etree = None

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36 NewsLens/1.0"
)
ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"


class FetchError(Exception):
    pass


def _decode_body(raw: bytes, content_type: str = "") -> str:
    if not raw:
        return ""
    # gzip/deflate are sometimes served without Content-Encoding.
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    elif raw[:2] == b"x\x9c":
        try:
            raw = zlib.decompress(raw)
        except Exception:
            pass
    charset = ""
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        charset = m.group(1)
    for encoding in (charset, "utf-8", "gb18030", "big5", "latin-1"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except Exception:
            continue
    return raw.decode("utf-8", "ignore")


def http_get(
    url: str,
    timeout: int = 22,
    headers: Optional[Dict[str, str]] = None,
    etag: Optional[str] = None,
    last_modified: Optional[str] = None,
) -> Tuple[int, str, Dict[str, str]]:
    hdrs = {
        "User-Agent": UA,
        "Accept": ACCEPT,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
    }
    if headers:
        hdrs.update(headers)
    if etag:
        hdrs["If-None-Match"] = etag
    if last_modified:
        hdrs["If-Modified-Since"] = last_modified
    req = urllib.request.Request(url, headers=hdrs)
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
            raw = resp.read(8_000_000)
            body = _decode_body(raw, resp.headers.get("Content-Type", ""))
            out_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, body, out_headers
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return 304, "", {k.lower(): v for k, v in exc.headers.items()}
        raise FetchError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(str(exc.reason)) from exc
    except Exception as exc:
        raise FetchError(str(exc)) from exc


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if tag else ""


def _children(node) -> Iterable[Any]:
    return list(node) if node is not None else []


def _text(node) -> str:
    if node is None:
        return ""
    return "".join(node.itertext()).strip()


def _find_text(node, names: Sequence[str]) -> str:
    for child in _children(node):
        if _local(child.tag) in names:
            value = _text(child)
            if value:
                return value
    return ""


def _find_all(node, names: Sequence[str]) -> List[Any]:
    return [c for c in _children(node) if _local(c.tag) in names]


def _atom_link(entry) -> str:
    fallback = ""
    for child in _children(entry):
        if _local(child.tag) != "link":
            continue
        href = child.get("href") or ""
        rel = (child.get("rel") or "alternate").lower()
        if href and rel == "alternate":
            return href
        if href and not fallback:
            fallback = href
    return fallback or _find_text(entry, ["link", "id"])


def _image_from_html(value: str, base: str) -> str:
    if not value:
        return ""
    m = re.search(r"<img[^>]+(?:src|data-src)=['\"]([^'\"]+)['\"]", value, re.I)
    if not m:
        return ""
    return canonical_url(m.group(1), base)


def _image(entry, content_html: str, base: str) -> str:
    for child in _children(entry):
        name = _local(child.tag)
        if name in ("content", "thumbnail"):
            url = child.get("url") or child.get("href") or ""
            medium = (child.get("medium") or "").lower()
            if url and (name == "thumbnail" or medium in ("image", "thumbnail") or "image" in (child.get("type") or "")):
                return canonical_url(url, base)
        if name == "enclosure":
            url = child.get("url") or ""
            if url and "image" in (child.get("type") or "").lower():
                return canonical_url(url, base)
    return _image_from_html(content_html, base)


def _parse_xml(body: str):
    if etree is not None:
        parser = etree.XMLParser(
            recover=True, huge_tree=True, resolve_entities=False,
            no_network=True, remove_comments=True,
        )
        root = etree.fromstring(body.encode("utf-8", "ignore"), parser=parser)
        if root is None:
            raise FetchError("XML 解析失败")
        return root
    # Bare-stdlib fallback: repair the most common unescaped ampersands.
    import xml.etree.ElementTree as ET
    repaired = re.sub(r"&(?!#\d+;|#x[0-9a-fA-F]+;|[a-zA-Z][\w.-]*;)", "&amp;", body)
    return ET.fromstring(repaired)


def parse_feed(body: str, source: Dict[str, Any], max_items: int = 80) -> List[Dict[str, Any]]:
    root = _parse_xml(body)
    items = []
    for node in root.iter():
        if _local(node.tag) in ("item", "entry"):
            items.append(node)
    # Some feeds wrap items in odd namespaces; de-duplicate by object id.
    seen_nodes = set()
    unique_items = []
    for item in items:
        if id(item) not in seen_nodes:
            seen_nodes.add(id(item))
            unique_items.append(item)
    items = unique_items
    if not items:
        raise FetchError("订阅源中没有条目")

    channel = next((c for c in _children(root) if _local(c.tag) == "channel"), root)
    feed_title = _find_text(channel, ["title"]) or source.get("name", "")
    out: List[Dict[str, Any]] = []
    now = utcnow()
    cutoff = now - timedelta(days=45)  # service applies the strict 30-day window
    for item in items[: max(max_items * 2, max_items)]:
        title = normalize_title(_find_text(item, ["title"]))
        if not title:
            continue
        link = _atom_link(item) or _find_text(item, ["link", "guid"])
        link = canonical_url(link, source.get("site", ""))
        if not link or not link.startswith("http"):
            continue
        raw_content = (
            _find_text(item, ["encoded", "content"])
            or _find_text(item, ["description", "summary"])
        )
        content = strip_html(raw_content)
        summary = truncate(strip_html(_find_text(item, ["description", "summary", "subtitle"])), 320)
        if not summary:
            summary = truncate(content, 260)
        date_raw = (
            _find_text(item, ["pubdate", "published", "updated", "date", "created"])
            or _find_text(item, ["issued", "modified"])
        )
        published = parse_datetime(date_raw)
        if published is None:
            # Undated entries are usually stale or navigational; skip them.
            continue
        if published < cutoff or published > now + timedelta(hours=12):
            continue
        author = (
            _find_text(item, ["creator", "author", "name"])
            or _find_text(item, ["byline"])
            or source.get("name", "")
        )
        author = re.sub(r"<[^>]+>", "", author).strip()[:80]
        image = _image(item, raw_content, link)
        domain, subdomain, tags = classify_domain(title, summary, source["id"])
        lang = detect_lang(f"{title} {summary}") or source.get("lang", "zh")
        entities = extract_entities(title, summary)
        article = {
            "id": "",
            "url": link,
            "canonical_url": link,
            "title": title,
            "summary": summary,
            "content": truncate(content, 24000),
            "source_id": source["id"],
            "source_name": source.get("name", feed_title),
            "author": author,
            "lang": lang,
            "domain": domain,
            "subdomain": subdomain,
            "country": source.get("country", source.get("region", "全球")),
            "scope": source.get("scope", "international"),
            "published_at": iso(published),
            "fetched_at": iso(now),
            "image_url": image,
            "tags": tags,
            "entities": entities,
            "content_type": content_type(title, source["id"]),
            "numbers": extract_numbers(f"{title} {summary}")[:6],
            "reading_time": max(1, int(len(content) / 420)),
        }
        out.append(article)
        if len(out) >= max_items:
            break
    return out


def fetch_hn(source: Dict[str, Any], max_items: int = 40) -> List[Dict[str, Any]]:
    status, body, _ = http_get(source["feed"], timeout=25)
    if status != 200:
        raise FetchError(f"HTTP {status}")
    payload = json.loads(body)
    hits = payload.get("hits") or []
    now = utcnow()
    out: List[Dict[str, Any]] = []
    for hit in hits[:max_items]:
        title = normalize_title(hit.get("title") or hit.get("story_title") or "")
        if not title:
            continue
        url = canonical_url(hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}")
        created = datetime.fromtimestamp(int(hit.get("created_at_i") or 0), tz=timezone.utc)
        if created < now - timedelta(days=45):
            continue
        summary = f"Hacker News 首页 · {int(hit.get('points') or 0)} points · {int(hit.get('num_comments') or 0)} comments"
        domain, subdomain, tags = classify_domain(title, summary, source["id"])
        article = {
            "id": "",
            "url": url,
            "canonical_url": url,
            "title": title,
            "summary": summary,
            "content": clean_text(hit.get("story_text") or ""),
            "source_id": source["id"],
            "source_name": source.get("name", "Hacker News"),
            "author": hit.get("author") or "",
            "lang": "en",
            "domain": domain,
            "subdomain": subdomain,
            "country": source.get("country", "全球"),
            "scope": source.get("scope", "international"),
            "published_at": iso(created),
            "fetched_at": iso(now),
            "image_url": "",
            "tags": list(dict.fromkeys(tags + ["社区热议"])),
            "entities": extract_entities(title, summary),
            "content_type": "community",
            "numbers": extract_numbers(title)[:6],
            "reading_time": 1,
            "hn_id": str(hit.get("objectID") or ""),
            "hn_points": int(hit.get("points") or 0),
            "hn_comments": int(hit.get("num_comments") or 0),
        }
        out.append(article)
    return out


def fetch_source(source: Dict[str, Any], max_items: int = 80) -> List[Dict[str, Any]]:
    if source.get("kind") == "hn":
        return fetch_hn(source, max_items=min(max_items, 50))
    status, body, _ = http_get(source["feed"])
    if status == 304:
        return []
    if status != 200:
        raise FetchError(f"HTTP {status}")
    if not body.strip():
        raise FetchError("空响应")
    # Some anti-bot pages return HTML with 200.  Give a precise error.
    head = body.lstrip()[:120].lower()
    if head.startswith("<!doctype html") or head.startswith("<html"):
        raise FetchError("返回 HTML 而非 RSS（可能触发反爬）")
    return parse_feed(body, source, max_items=max_items)
