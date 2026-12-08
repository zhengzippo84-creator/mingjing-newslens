# -*- coding: utf-8 -*-
"""SQLite persistence layer.  One connection per operation keeps the server
thread-safe without a global lock; WAL handles the read/write overlap."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .config import DEFAULT_SETTINGS, FAVORITE_CATEGORIES, SOURCE_MAP
from .textutil import iso, utcnow

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    canonical_url TEXT,
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    content TEXT DEFAULT '',
    source_id TEXT NOT NULL,
    source_name TEXT DEFAULT '',
    author TEXT DEFAULT '',
    lang TEXT DEFAULT 'zh',
    domain TEXT DEFAULT 'tech',
    subdomain TEXT DEFAULT 'internet',
    country TEXT DEFAULT '',
    scope TEXT DEFAULT 'international',
    published_at TEXT,
    fetched_at TEXT,
    image_url TEXT DEFAULT '',
    tags TEXT DEFAULT '[]',
    entities TEXT DEFAULT '[]',
    content_type TEXT DEFAULT 'news',
    numbers TEXT DEFAULT '[]',
    reading_time INTEGER DEFAULT 1,
    credibility_score INTEGER DEFAULT 50,
    credibility_label TEXT DEFAULT '待核实',
    credibility_json TEXT DEFAULT '{}',
    cluster_id TEXT,
    cluster_size INTEGER DEFAULT 1,
    discussion_count INTEGER DEFAULT 0,
    discussion_providers TEXT DEFAULT '[]',
    discussion_summary TEXT DEFAULT '{}',
    is_favorite INTEGER DEFAULT 0,
    favorite_categories TEXT DEFAULT '[]',
    favorite_note TEXT DEFAULT '',
    favorited_at TEXT,
    read_at TEXT,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_domain ON articles(domain, subdomain, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_score ON articles(credibility_score DESC);
CREATE INDEX IF NOT EXISTS idx_articles_cluster ON articles(cluster_id);
CREATE INDEX IF NOT EXISTS idx_articles_favorite ON articles(is_favorite, favorited_at DESC);

CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    article_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    external_id TEXT DEFAULT '',
    author TEXT DEFAULT '',
    body TEXT NOT NULL,
    score INTEGER DEFAULT 0,
    depth INTEGER DEFAULT 0,
    permalink TEXT DEFAULT '',
    created_at TEXT,
    fetched_at TEXT,
    FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_comments_article ON comments(article_id, provider);

CREATE TABLE IF NOT EXISTS discussions (
    article_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    external_id TEXT DEFAULT '',
    url TEXT DEFAULT '',
    title TEXT DEFAULT '',
    score INTEGER DEFAULT 0,
    comment_count INTEGER DEFAULT 0,
    fetched_at TEXT,
    PRIMARY KEY(article_id, provider),
    FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS translations (
    article_id TEXT PRIMARY KEY,
    source_lang TEXT DEFAULT 'en',
    target_lang TEXT DEFAULT 'zh-CN',
    title_zh TEXT DEFAULT '',
    summary_zh TEXT DEFAULT '',
    provider TEXT DEFAULT 'MyMemory',
    created_at TEXT,
    error TEXT DEFAULT '',
    FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT DEFAULT 'manual',
    started_at TEXT,
    finished_at TEXT,
    status TEXT DEFAULT 'running',
    stats TEXT DEFAULT '{}',
    error TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS source_status (
    source_id TEXT PRIMARY KEY,
    last_fetch TEXT,
    last_ok TEXT,
    status TEXT DEFAULT 'idle',
    item_count INTEGER DEFAULT 0,
    error TEXT DEFAULT '',
    etag TEXT DEFAULT '',
    last_modified TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

ARTICLE_COLUMNS = [
    "id", "url", "canonical_url", "title", "summary", "content", "source_id",
    "source_name", "author", "lang", "domain", "subdomain", "country", "scope",
    "published_at", "fetched_at", "image_url", "tags", "entities", "content_type",
    "numbers", "reading_time", "credibility_score", "credibility_label", "credibility_json",
    "cluster_id", "cluster_size", "discussion_count", "discussion_providers",
    "discussion_summary", "is_favorite", "favorite_categories", "favorite_note",
    "favorited_at", "read_at", "created_at",
]


def _json(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return fallback


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def local_day_start_utc() -> str:
    now = datetime.now().astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return iso(start.astimezone(timezone.utc)) or ""


class Database:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    @contextmanager
    def conn(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=30000")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def init(self) -> None:
        with self.conn() as con:
            con.executescript(SCHEMA)
            existing = {r["name"] for r in con.execute("PRAGMA table_info(articles)")}
            for column in ARTICLE_COLUMNS:
                if column not in existing:
                    # Only string-ish defaults are needed for forward migrations.
                    con.execute(f"ALTER TABLE articles ADD COLUMN {column} TEXT")
            for key, value in DEFAULT_SETTINGS.items():
                con.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                    (key, _dumps(value)),
                )
            for source in SOURCE_MAP.values():
                con.execute(
                    "INSERT OR IGNORE INTO source_status(source_id, status) VALUES(?, 'idle')",
                    (source["id"],),
                )
                con.execute(
                    "UPDATE articles SET country=?, scope=? "
                    "WHERE source_id=? AND (country IS NULL OR country='' OR scope IS NULL OR scope='')",
                    (source.get("country", ""), source.get("scope", "international"), source["id"]),
                )

    # ------------------------------------------------------------------
    # settings
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.conn() as con:
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return DEFAULT_SETTINGS.get(key, default)
        return _json(row["value"], default)

    def set_setting(self, key: str, value: Any) -> None:
        with self.conn() as con:
            con.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, _dumps(value)),
            )

    def all_settings(self) -> Dict[str, Any]:
        with self.conn() as con:
            rows = con.execute("SELECT key, value FROM settings").fetchall()
        result = dict(DEFAULT_SETTINGS)
        for row in rows:
            result[row["key"]] = _json(row["value"], DEFAULT_SETTINGS.get(row["key"]))
        # Never send the API key to the browser in plain text.
        if result.get("llm_api_key"):
            result["llm_api_key_set"] = True
            result["llm_api_key"] = ""
        else:
            result["llm_api_key_set"] = False
        return result

    def update_settings(self, values: Dict[str, Any]) -> Dict[str, Any]:
        allowed = set(DEFAULT_SETTINGS)
        for key, value in values.items():
            if key not in allowed:
                continue
            if key == "llm_api_key" and value == "":
                continue
            if key == "retention_days":
                try:
                    value = max(7, min(90, int(value)))
                except Exception:
                    value = 30
            if key == "auto_enrich_limit":
                try:
                    value = max(0, min(60, int(value)))
                except Exception:
                    value = 18
            if key == "auto_translate_limit":
                try:
                    value = max(0, min(30, int(value)))
                except Exception:
                    value = 6
            if key == "digest_size":
                try:
                    value = max(3, min(10, int(value)))
                except Exception:
                    value = 5
            self.set_setting(key, value)
        return self.all_settings()

    # ------------------------------------------------------------------
    # articles
    # ------------------------------------------------------------------
    def upsert_articles(self, articles: Sequence[Dict[str, Any]]) -> int:
        if not articles:
            return 0
        now = iso(utcnow())
        written = 0
        with self.conn() as con:
            for a in articles:
                if not a.get("id"):
                    continue
                values = {
                    "id": a["id"],
                    "url": a.get("url", ""),
                    "canonical_url": a.get("canonical_url") or a.get("url", ""),
                    "title": a.get("title", ""),
                    "summary": a.get("summary", ""),
                    "content": a.get("content", ""),
                    "source_id": a.get("source_id", ""),
                    "source_name": a.get("source_name", ""),
                    "author": a.get("author", ""),
                    "lang": a.get("lang", "zh"),
                    "domain": a.get("domain", "tech"),
                    "subdomain": a.get("subdomain", "internet"),
                    "country": a.get("country", ""),
                    "scope": a.get("scope", "international"),
                    "published_at": a.get("published_at"),
                    "fetched_at": a.get("fetched_at") or now,
                    "image_url": a.get("image_url", ""),
                    "tags": _dumps(a.get("tags") or []),
                    "entities": _dumps(a.get("entities") or []),
                    "content_type": a.get("content_type", "news"),
                    "numbers": _dumps(a.get("numbers") or []),
                    "reading_time": int(a.get("reading_time") or 1),
                    "cluster_id": a.get("cluster_id") or a["id"],
                    "cluster_size": int(a.get("cluster_size") or 1),
                    "created_at": now,
                }
                con.execute(
                    """
                    INSERT INTO articles (
                        id, url, canonical_url, title, summary, content, source_id,
                        source_name, author, lang, domain, subdomain, country, scope,
                        published_at, fetched_at, image_url, tags, entities, content_type,
                        numbers, reading_time, cluster_id, cluster_size, created_at
                    ) VALUES (
                        :id, :url, :canonical_url, :title, :summary, :content, :source_id,
                        :source_name, :author, :lang, :domain, :subdomain, :country, :scope,
                        :published_at, :fetched_at, :image_url, :tags, :entities, :content_type,
                        :numbers, :reading_time, :cluster_id, :cluster_size, :created_at
                    )
                    ON CONFLICT(id) DO UPDATE SET
                        url=excluded.url,
                        canonical_url=excluded.canonical_url,
                        title=excluded.title,
                        summary=excluded.summary,
                        content=CASE WHEN length(excluded.content) > length(articles.content)
                                     THEN excluded.content ELSE articles.content END,
                        source_name=excluded.source_name,
                        author=excluded.author,
                        lang=excluded.lang,
                        domain=excluded.domain,
                        subdomain=excluded.subdomain,
                        country=excluded.country,
                        scope=excluded.scope,
                        published_at=COALESCE(articles.published_at, excluded.published_at),
                        fetched_at=excluded.fetched_at,
                        image_url=CASE WHEN excluded.image_url <> '' THEN excluded.image_url ELSE articles.image_url END,
                        tags=excluded.tags,
                        entities=excluded.entities,
                        content_type=excluded.content_type,
                        numbers=excluded.numbers,
                        reading_time=excluded.reading_time
                    """,
                    values,
                )
                written += 1
        return written

    def count_articles(self) -> int:
        with self.conn() as con:
            return int(con.execute("SELECT COUNT(*) FROM articles").fetchone()[0] or 0)

    def recent_for_clustering(self, days: int = 4, limit: int = 2500) -> List[Dict[str, Any]]:
        cutoff = iso(utcnow() - timedelta(days=days))
        with self.conn() as con:
            rows = con.execute(
                "SELECT * FROM articles WHERE COALESCE(published_at, fetched_at) >= ? "
                "ORDER BY published_at DESC LIMIT ?",
                (cutoff, limit),
            ).fetchall()
        return [self._article(row) for row in rows]

    def get_article(self, article_id: str) -> Optional[Dict[str, Any]]:
        with self.conn() as con:
            row = con.execute("SELECT * FROM articles WHERE id=?", (article_id,)).fetchone()
        return self._article(row) if row else None

    def cluster_members(self, cluster_id: str) -> List[Dict[str, Any]]:
        with self.conn() as con:
            rows = con.execute(
                "SELECT * FROM articles WHERE cluster_id=? ORDER BY published_at ASC",
                (cluster_id,),
            ).fetchall()
        return [self._article(row) for row in rows]

    def save_cluster_results(self, items: Sequence[Dict[str, Any]]) -> None:
        """Batch update cluster membership, size and per-article credibility."""
        if not items:
            return
        with self.conn() as con:
            for item in items:
                cred = item.get("credibility") or {}
                con.execute(
                    "UPDATE articles SET cluster_id=?, cluster_size=?, credibility_score=?, "
                    "credibility_label=?, credibility_json=? WHERE id=?",
                    (
                        item.get("cluster_id"), int(item.get("cluster_size") or 1),
                        int(cred.get("score") or 50), cred.get("label") or "待核实",
                        _dumps(cred), item.get("id"),
                    ),
                )

    def update_clusters(self, clusters: Dict[str, Dict[str, Any]]) -> None:
        """clusters: cluster_id -> {members:[ids], size, score, label, credibility}."""
        with self.conn() as con:
            for cid, info in clusters.items():
                for article_id in info.get("members", []):
                    con.execute(
                        "UPDATE articles SET cluster_id=?, cluster_size=? WHERE id=?",
                        (cid, int(info.get("size") or 1), article_id),
                    )
                cred = info.get("credibility")
                if cred:
                    for article_id in info.get("members", []):
                        con.execute(
                            "UPDATE articles SET credibility_score=?, credibility_label=?, credibility_json=? WHERE id=?",
                            (int(cred.get("score") or 50), cred.get("label") or "待核实", _dumps(cred), article_id),
                        )

    def update_article_credibility(self, article_id: str, cred: Dict[str, Any]) -> None:
        with self.conn() as con:
            con.execute(
                "UPDATE articles SET credibility_score=?, credibility_label=?, credibility_json=? WHERE id=?",
                (int(cred.get("score") or 50), cred.get("label") or "待核实", _dumps(cred), article_id),
            )

    def set_cluster(self, article_id: str, cluster_id: str, size: int) -> None:
        with self.conn() as con:
            con.execute(
                "UPDATE articles SET cluster_id=?, cluster_size=? WHERE id=?",
                (cluster_id, int(size), article_id),
            )

    def query_articles(
        self,
        domain: str = "",
        subdomain: str = "",
        scope: str = "",
        country: str = "",
        q: str = "",
        filter_key: str = "all",
        sort: str = "latest",
        favorite_category: str = "",
        page: int = 1,
        limit: int = 30,
    ) -> Tuple[List[Dict[str, Any]], int]:
        where: List[str] = []
        params: List[Any] = []
        if subdomain:
            where.append("subdomain = ?")
            params.append(subdomain)
        elif domain:
            where.append("domain = ?")
            params.append(domain)
        if scope:
            where.append("scope = ?")
            params.append(scope)
        if country:
            where.append("country = ?")
            params.append(country)
        if q:
            terms = [t for t in re_split_query(q) if t][:5]
            for term in terms:
                where.append("(title LIKE ? OR summary LIKE ? OR content LIKE ? OR tags LIKE ? OR entities LIKE ?)")
                like = f"%{term}%"
                params.extend([like, like, like, like, like])
        if filter_key == "high":
            where.append("credibility_score >= 80")
        elif filter_key == "verify":
            where.append("credibility_score < 58")
        elif filter_key == "discussed":
            where.append("discussion_count > 0")
        elif filter_key == "saved":
            where.append("is_favorite = 1")
        elif filter_key == "unread":
            where.append("read_at IS NULL")
        if favorite_category:
            where.append("is_favorite = 1 AND favorite_categories LIKE ?")
            params.append(f'%"{favorite_category}"%')
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        order = {
            "credible": "credibility_score DESC, published_at DESC",
            "discussed": "discussion_count DESC, published_at DESC",
            "oldest": "published_at ASC",
            "saved": "favorited_at DESC",
        }.get(sort, "published_at DESC")
        page = max(1, int(page or 1))
        limit = max(1, min(100, int(limit or 30)))
        offset = (page - 1) * limit
        with self.conn() as con:
            total = con.execute(f"SELECT COUNT(*) AS n FROM articles{clause}", params).fetchone()["n"]
            rows = con.execute(
                f"SELECT * FROM articles{clause} ORDER BY {order} LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
        return [self._article(row) for row in rows], int(total)

    def all_recent(self, days: int = 1, limit: int = 200) -> List[Dict[str, Any]]:
        cutoff = iso(utcnow() - timedelta(days=days))
        with self.conn() as con:
            rows = con.execute(
                "SELECT * FROM articles WHERE COALESCE(published_at, fetched_at) >= ? "
                "ORDER BY published_at DESC LIMIT ?",
                (cutoff, limit),
            ).fetchall()
        return [self._article(row) for row in rows]

    def domain_counts(self) -> Dict[str, Any]:
        with self.conn() as con:
            rows = con.execute(
                "SELECT domain, subdomain, COUNT(*) AS n FROM articles GROUP BY domain, subdomain"
            ).fetchall()
            total = con.execute("SELECT COUNT(*) AS n FROM articles").fetchone()["n"]
        domains: Dict[str, int] = {}
        subdomains: Dict[str, int] = {}
        for row in rows:
            domains[row["domain"]] = domains.get(row["domain"], 0) + row["n"]
            subdomains[row["subdomain"]] = row["n"]
        return {"total": total, "domains": domains, "subdomains": subdomains}

    def region_counts(self) -> Dict[str, Any]:
        with self.conn() as con:
            rows = con.execute(
                "SELECT scope, country, COUNT(*) AS n FROM articles GROUP BY scope, country"
            ).fetchall()
        scopes = {"domestic": 0, "international": 0}
        countries: Dict[str, int] = {}
        for row in rows:
            scope = row["scope"] or "international"
            scopes[scope] = scopes.get(scope, 0) + row["n"]
            country = row["country"] or "未知"
            countries[country] = countries.get(country, 0) + row["n"]
        ordered = sorted(countries.items(), key=lambda kv: (-kv[1], kv[0]))
        return {"scopes": scopes, "countries": [{"name": k, "count": v} for k, v in ordered]}

    def stats(self) -> Dict[str, Any]:
        today = local_day_start_utc()
        with self.conn() as con:
            def one(sql: str, params: Sequence[Any] = ()) -> int:
                return int(con.execute(sql, params).fetchone()[0] or 0)

            total = one("SELECT COUNT(*) FROM articles")
            today_count = one("SELECT COUNT(*) FROM articles WHERE COALESCE(published_at, fetched_at) >= ?", (today,))
            high = one("SELECT COUNT(*) FROM articles WHERE credibility_score >= 80")
            verify = one("SELECT COUNT(*) FROM articles WHERE credibility_score < 58")
            discussed = one("SELECT COUNT(*) FROM articles WHERE discussion_count > 0")
            favorites = one("SELECT COUNT(*) FROM articles WHERE is_favorite = 1")
            sources = one("SELECT COUNT(DISTINCT source_id) FROM articles")
            last = con.execute("SELECT * FROM runs WHERE status='success' ORDER BY id DESC LIMIT 1").fetchone()
            running = con.execute("SELECT * FROM runs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
        return {
            "total": total,
            "today": today_count,
            "high": high,
            "verify": verify,
            "discussed": discussed,
            "favorites": favorites,
            "sources": sources,
            "last_run": self._run(last) if last else None,
            "running": self._run(running) if running else None,
        }

    def favorite_counts(self) -> Dict[str, int]:
        with self.conn() as con:
            rows = con.execute(
                "SELECT favorite_categories FROM articles WHERE is_favorite=1"
            ).fetchall()
        counts = {c["id"]: 0 for c in FAVORITE_CATEGORIES}
        for row in rows:
            for category in _json(row["favorite_categories"], []):
                if category in counts:
                    counts[category] += 1
        counts["all"] = len(rows)
        return counts

    def toggle_favorite(self, article_id: str, value: bool, categories: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
        article = self.get_article(article_id)
        if not article:
            return None
        now = iso(utcnow())
        if value:
            if categories is None:
                from .classify import auto_categories
                categories = auto_categories(article)
            valid = {c["id"] for c in FAVORITE_CATEGORIES}
            categories = [c for c in categories if c in valid] or ["watch"]
            with self.conn() as con:
                con.execute(
                    "UPDATE articles SET is_favorite=1, favorite_categories=?, favorited_at=COALESCE(favorited_at, ?) WHERE id=?",
                    (_dumps(categories), now, article_id),
                )
        else:
            with self.conn() as con:
                con.execute(
                    "UPDATE articles SET is_favorite=0, favorite_categories='[]', favorited_at=NULL, favorite_note='' WHERE id=?",
                    (article_id,),
                )
        return self.get_article(article_id)

    def set_favorite_categories(self, article_id: str, categories: List[str]) -> Optional[Dict[str, Any]]:
        valid = {c["id"] for c in FAVORITE_CATEGORIES}
        categories = [c for c in categories if c in valid] or ["watch"]
        with self.conn() as con:
            con.execute(
                "UPDATE articles SET favorite_categories=? WHERE id=? AND is_favorite=1",
                (_dumps(categories), article_id),
            )
        return self.get_article(article_id)

    def mark_read(self, article_id: str) -> None:
        with self.conn() as con:
            con.execute("UPDATE articles SET read_at=COALESCE(read_at, ?) WHERE id=?", (iso(utcnow()), article_id))

    # ------------------------------------------------------------------
    # discussions / comments
    # ------------------------------------------------------------------
    def upsert_discussion(self, article_id: str, provider: str, data: Dict[str, Any]) -> None:
        with self.conn() as con:
            con.execute(
                """
                INSERT INTO discussions(article_id, provider, external_id, url, title, score, comment_count, fetched_at)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(article_id, provider) DO UPDATE SET
                    external_id=excluded.external_id, url=excluded.url, title=excluded.title,
                    score=excluded.score, comment_count=excluded.comment_count, fetched_at=excluded.fetched_at
                """,
                (
                    article_id, provider, str(data.get("external_id") or ""), data.get("url", ""),
                    data.get("title", ""), int(data.get("score") or 0),
                    int(data.get("comment_count") or 0), iso(utcnow()),
                ),
            )

    def replace_comments(self, article_id: str, provider: str, comments: Sequence[Dict[str, Any]]) -> None:
        with self.conn() as con:
            con.execute("DELETE FROM comments WHERE article_id=? AND provider=?", (article_id, provider))
            for c in comments:
                con.execute(
                    """
                    INSERT OR REPLACE INTO comments(id, article_id, provider, external_id, author, body, score, depth, permalink, created_at, fetched_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        c.get("id") or f"{article_id}:{provider}:{c.get('external_id','')}",
                        article_id, provider, str(c.get("external_id") or ""),
                        c.get("author", ""), c.get("body", ""), int(c.get("score") or 0),
                        int(c.get("depth") or 0), c.get("permalink", ""), c.get("created_at"),
                        iso(utcnow()),
                    ),
                )

    def comments_for(self, article_id: str, limit: int = 160) -> List[Dict[str, Any]]:
        with self.conn() as con:
            rows = con.execute(
                "SELECT * FROM comments WHERE article_id=? ORDER BY score DESC, created_at DESC LIMIT ?",
                (article_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def discussions_for(self, article_id: str) -> List[Dict[str, Any]]:
        with self.conn() as con:
            rows = con.execute("SELECT * FROM discussions WHERE article_id=?", (article_id,)).fetchall()
        return [dict(row) for row in rows]

    def save_analysis(self, article_id: str, analysis: Dict[str, Any]) -> None:
        providers = analysis.get("providers") or []
        with self.conn() as con:
            con.execute(
                "UPDATE articles SET discussion_summary=?, discussion_count=?, discussion_providers=? WHERE id=?",
                (
                    _dumps(analysis), int(analysis.get("sample_size") or 0),
                    _dumps(providers), article_id,
                ),
            )

    # ------------------------------------------------------------------
    # translations
    # ------------------------------------------------------------------
    def get_translation(self, article_id: str) -> Optional[Dict[str, Any]]:
        with self.conn() as con:
            row = con.execute("SELECT * FROM translations WHERE article_id=?", (article_id,)).fetchone()
        return dict(row) if row else None

    def translations_for_ids(self, ids: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self.conn() as con:
            rows = con.execute(
                f"SELECT * FROM translations WHERE article_id IN ({placeholders})", list(ids)
            ).fetchall()
        return {row["article_id"]: dict(row) for row in rows}

    def save_translation(
        self,
        article_id: str,
        title_zh: str,
        summary_zh: str,
        source_lang: str = "en",
        target_lang: str = "zh-CN",
        provider: str = "MyMemory",
        error: str = "",
    ) -> Dict[str, Any]:
        with self.conn() as con:
            con.execute(
                """
                INSERT INTO translations(article_id, source_lang, target_lang, title_zh, summary_zh, provider, created_at, error)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(article_id) DO UPDATE SET
                    source_lang=excluded.source_lang, target_lang=excluded.target_lang,
                    title_zh=excluded.title_zh, summary_zh=excluded.summary_zh,
                    provider=excluded.provider, created_at=excluded.created_at, error=excluded.error
                """,
                (
                    article_id, source_lang, target_lang, title_zh, summary_zh,
                    provider, iso(utcnow()), error[:500],
                ),
            )
        return self.get_translation(article_id) or {}

    # ------------------------------------------------------------------
    # runs / source health / retention
    # ------------------------------------------------------------------
    def start_run(self, kind: str = "manual") -> int:
        with self.conn() as con:
            cur = con.execute(
                "INSERT INTO runs(kind, started_at, status) VALUES(?,?, 'running')",
                (kind, iso(utcnow())),
            )
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, stats: Dict[str, Any], error: str = "") -> None:
        with self.conn() as con:
            con.execute(
                "UPDATE runs SET finished_at=?, status=?, stats=?, error=? WHERE id=?",
                (iso(utcnow()), status, _dumps(stats), error[:2000], run_id),
            )

    def last_run(self) -> Optional[Dict[str, Any]]:
        with self.conn() as con:
            row = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return self._run(row) if row else None

    def source_statuses(self) -> List[Dict[str, Any]]:
        with self.conn() as con:
            rows = con.execute("SELECT * FROM source_status").fetchall()
        return [dict(row) for row in rows]

    def update_source_status(self, source_id: str, **fields) -> None:
        allowed = {"last_fetch", "last_ok", "status", "item_count", "error", "etag", "last_modified"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        assignments = ", ".join(f"{k}=?" for k in updates)
        with self.conn() as con:
            con.execute(
                f"UPDATE source_status SET {assignments} WHERE source_id=?",
                list(updates.values()) + [source_id],
            )

    def cleanup(self, retention_days: int = 30) -> Dict[str, int]:
        cutoff = iso(utcnow() - timedelta(days=max(1, retention_days)))
        with self.conn() as con:
            before = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            con.execute(
                "DELETE FROM articles WHERE COALESCE(published_at, fetched_at) < ?",
                (cutoff,),
            )
            after = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            con.execute("DELETE FROM runs WHERE started_at < ?", (iso(utcnow() - timedelta(days=90)),))
        return {"removed": int(before - after), "remaining": int(after), "cutoff": cutoff}

    def vacuum(self) -> None:
        with self.conn() as con:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.execute("VACUUM")

    # ------------------------------------------------------------------
    # serialisation
    # ------------------------------------------------------------------
    def _article(self, row: sqlite3.Row) -> Dict[str, Any]:
        article = dict(row)
        article["tags"] = _json(article.get("tags"), [])
        article["entities"] = _json(article.get("entities"), [])
        article["numbers"] = _json(article.get("numbers"), [])
        article["favorite_categories"] = _json(article.get("favorite_categories"), [])
        article["discussion_providers"] = _json(article.get("discussion_providers"), [])
        article["credibility"] = _json(article.get("credibility_json"), {})
        article["discussion_summary"] = _json(article.get("discussion_summary"), {})
        article["is_favorite"] = bool(article.get("is_favorite"))
        source = SOURCE_MAP.get(article.get("source_id", ""), {})
        article["source_short"] = source.get("short", "")
        article["source_color"] = source.get("color", "#8b96a5")
        article["source_tier"] = source.get("tier", 2)
        article["source_region"] = source.get("region", "")
        if not article.get("country"):
            article["country"] = source.get("country") or source.get("region") or "全球"
        if not article.get("scope"):
            article["scope"] = source.get("scope") or ("domestic" if article["country"] == "中国" else "international")
        article["scope_label"] = "国内" if article.get("scope") == "domestic" else "国外"
        article["domain_name"] = ""
        return article

    def _run(self, row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        data["stats"] = _json(data.get("stats"), {})
        return data


def re_split_query(q: str) -> List[str]:
    return [part for part in str(q).replace("，", " ").replace(",", " ").split() if part.strip()]
