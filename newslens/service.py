# -*- coding: utf-8 -*-
"""Ingestion orchestration, clustering, credibility scoring and scheduling."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .classify import auto_categories, classify_domain
from .config import DOMAINS, FAVORITE_CATEGORIES, SOURCES, SOURCE_MAP
from .credibility import score_article
from .db import Database
from .discussion import enrich_article
from .feeds import FetchError, fetch_source
from .textutil import (
    article_id,
    iso,
    normalize_title,
    parse_datetime,
    title_similarity,
    tokenize,
    utcnow,
)

GENERIC_ENTITIES = {"AI", "LLM", "Chip", "Cloud", "Open source", "China", "United States", "GPU"}


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def _article_tokens(article: Dict[str, Any]) -> Set[str]:
    tokens = set(tokenize(article.get("title", "")))
    for entity in article.get("entities") or []:
        if int(entity.get("weight") or 0) >= 5 and entity.get("name") not in GENERIC_ENTITIES:
            tokens.add("ent:" + str(entity.get("name", "")).lower())
    return tokens


def _article_entities(article: Dict[str, Any]) -> Set[str]:
    return {
        str(e.get("name", ""))
        for e in (article.get("entities") or [])
        if int(e.get("weight") or 0) >= 5 and e.get("name") not in GENERIC_ENTITIES
    }


def build_clusters(articles: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Union near-duplicate stories with an inverted token index.

    Same-language duplicates use title similarity.  Cross-language pairs need
    at least two independent named entities and a close publication time.
    """
    ordered = sorted(
        [a for a in articles if a.get("title")],
        key=lambda a: a.get("published_at") or "",
        reverse=True,
    )
    if not ordered:
        return []
    uf = UnionFind(len(ordered))
    index: Dict[str, List[int]] = {}
    entities = [_article_entities(a) for a in ordered]
    tokens = [_article_tokens(a) for a in ordered]
    published = [parse_datetime(a.get("published_at")) for a in ordered]

    for i, article in enumerate(ordered):
        candidates: Set[int] = set()
        for token in tokens[i]:
            bucket = index.get(token)
            if bucket:
                # Very common tokens are noisy and expensive.
                if len(bucket) <= 260:
                    candidates.update(bucket[-100:])
        for j in candidates:
            if abs(i - j) > 1800:
                continue
            dt_i, dt_j = published[i], published[j]
            if dt_i and dt_j and abs((dt_i - dt_j).total_seconds()) > 96 * 3600:
                continue
            a, b = ordered[i], ordered[j]
            same_url = bool(a.get("canonical_url") and a.get("canonical_url") == b.get("canonical_url"))
            if same_url:
                uf.union(i, j)
                continue
            same_lang = (a.get("lang") or "zh") == (b.get("lang") or "zh")
            sim = title_similarity(a.get("title", ""), b.get("title", ""))
            overlap = len(entities[i] & entities[j])
            if same_lang and sim >= 0.50:
                uf.union(i, j)
            elif same_lang and overlap >= 3 and sim >= 0.28:
                uf.union(i, j)
            elif (not same_lang) and overlap >= 2 and sim >= 0.12:
                uf.union(i, j)
        for token in tokens[i]:
            index.setdefault(token, []).append(i)

    groups: Dict[int, List[Dict[str, Any]]] = {}
    for i, article in enumerate(ordered):
        groups.setdefault(uf.find(i), []).append(article)
    return list(groups.values())


class NewsService:
    def __init__(self, db: Database):
        self.db = db
        self.lock = threading.Lock()
        self.refreshing = False
        self.stop_event = threading.Event()
        self.progress: Dict[str, Any] = {
            "phase": "idle", "message": "等待更新", "done": 0, "total": len(SOURCES),
            "articles": 0, "discussions": 0, "started_at": None, "finished_at": None,
            "stats": {},
        }
        self.scheduler_thread: Optional[threading.Thread] = None
        self._last_startup_check = 0.0

    # ------------------------------------------------------------------
    # public lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self.scheduler_thread and self.scheduler_thread.is_alive():
            return
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, name="newslens-scheduler", daemon=True)
        self.scheduler_thread.start()
        if self.db.get_setting("fetch_on_start", True):
            last = self.db.last_run()
            should = not last or last.get("status") != "success"
            if last and last.get("finished_at"):
                finished = parse_datetime(last.get("finished_at"))
                should = should or not finished or (utcnow() - finished) > timedelta(hours=4)
            if self.db.count_articles() == 0:
                should = True
            if should:
                threading.Timer(1.5, lambda: self.start_refresh("startup")).start()

    def stop(self) -> None:
        self.stop_event.set()

    def start_refresh(self, kind: str = "manual") -> bool:
        with self.lock:
            if self.refreshing:
                return False
            self.refreshing = True
        thread = threading.Thread(target=self._refresh_worker, args=(kind,), name="newslens-refresh", daemon=True)
        thread.start()
        return True

    def status(self) -> Dict[str, Any]:
        with self.lock:
            progress = dict(self.progress)
        last = self.db.last_run()
        return {
            "refreshing": self.refreshing,
            "progress": progress,
            "last_run": last,
            "next_run": self.next_run_iso(),
            "retention_days": self.db.get_setting("retention_days", 30),
            "auto_refresh": self.db.get_setting("auto_refresh", True),
            "refresh_times": self.db.get_setting("refresh_times", "07:30,19:30"),
            "stats": self.db.stats(),
        }

    # ------------------------------------------------------------------
    # refresh pipeline
    # ------------------------------------------------------------------
    def _set_progress(self, **fields) -> None:
        with self.lock:
            self.progress.update(fields)

    def _refresh_worker(self, kind: str) -> None:
        run_id = self.db.start_run(kind)
        started = utcnow()
        stats: Dict[str, Any] = {
            "kind": kind, "fetched": 0, "written": 0, "new": 0,
            "sources_ok": 0, "sources_failed": 0, "failed": [],
            "clusters": 0, "discussions": 0, "removed": 0,
        }
        try:
            self._set_progress(
                phase="fetching", message="正在连接信源…", done=0, total=len(SOURCES),
                articles=0, discussions=0, started_at=iso(started), finished_at=None, stats=stats,
            )
            max_items = int(self.db.get_setting("max_items_per_source", 80) or 80)
            before_count = self.db.count_articles()
            fetched: List[Dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=8) as pool:
                future_map = {pool.submit(fetch_source, source, max_items): source for source in SOURCES}
                done = 0
                for future in as_completed(future_map):
                    source = future_map[future]
                    done += 1
                    try:
                        items = future.result()
                        now = iso(utcnow())
                        for item in items:
                            item["id"] = article_id(item["url"], item["title"])
                        fetched.extend(items)
                        stats["sources_ok"] += 1
                        stats["fetched"] += len(items)
                        self.db.update_source_status(
                            source["id"], last_fetch=now, last_ok=now, status="ok",
                            item_count=len(items), error="",
                        )
                    except Exception as exc:
                        stats["sources_failed"] += 1
                        stats["failed"].append({"source": source["name"], "error": str(exc)[:240]})
                        self.db.update_source_status(
                            source["id"], last_fetch=iso(utcnow()), status="error",
                            item_count=0, error=str(exc)[:500],
                        )
                    self._set_progress(
                        done=done, total=len(SOURCES),
                        message=f"已检查 {done}/{len(SOURCES)} 个信源 · 抓取 {len(fetched)} 条",
                        articles=len(fetched), stats=dict(stats),
                    )

            # Merge duplicates that arrived from multiple feeds.
            merged: Dict[str, Dict[str, Any]] = {}
            for item in fetched:
                existing = merged.get(item["id"])
                if not existing:
                    merged[item["id"]] = item
                    continue
                if len(item.get("content") or "") > len(existing.get("content") or ""):
                    existing["content"] = item["content"]
                if len(item.get("summary") or "") > len(existing.get("summary") or ""):
                    existing["summary"] = item["summary"]
                existing["tags"] = list(dict.fromkeys((existing.get("tags") or []) + (item.get("tags") or [])))
                entity_map = {
                    e.get("name"): e for e in (existing.get("entities") or []) if e.get("name")
                }
                for entity in item.get("entities") or []:
                    if entity.get("name") and entity["name"] not in entity_map:
                        entity_map[entity["name"]] = entity
                existing["entities"] = list(entity_map.values())
                if item.get("image_url") and not existing.get("image_url"):
                    existing["image_url"] = item["image_url"]
            articles = list(merged.values())
            stats["written"] = self.db.upsert_articles(articles)

            self._set_progress(phase="clustering", message="正在做跨信源聚类与真实性评分…", stats=dict(stats))
            recent = self.db.recent_for_clustering(days=4, limit=2600)
            groups = build_clusters(recent)
            results: List[Dict[str, Any]] = []
            for group in groups:
                group.sort(key=lambda a: a.get("published_at") or "")
                cid = group[0]["id"]
                source_ids = {a.get("source_id") for a in group if a.get("source_id")}
                size = max(1, len(source_ids))
                for article in group:
                    cred = score_article(article, group)
                    results.append({
                        "id": article["id"], "cluster_id": cid, "cluster_size": size,
                        "credibility": cred,
                    })
            self.db.save_cluster_results(results)
            stats["clusters"] = sum(1 for g in groups if len({a.get("source_id") for a in g}) > 1)

            cleanup = self.db.cleanup(int(self.db.get_setting("retention_days", 30) or 30))
            stats["removed"] = cleanup.get("removed", 0)
            after_count = self.db.count_articles()
            stats["new"] = max(0, after_count - before_count)

            # Discussion enrichment is best-effort and intentionally happens
            # after the feed is already usable.
            auto_enrich = bool(self.db.get_setting("auto_enrich", True))
            limit = int(self.db.get_setting("auto_enrich_limit", 12) or 0)
            if auto_enrich and limit > 0:
                self._set_progress(
                    phase="enriching",
                    message="正在补充公开讨论与评论区摘要…",
                    stats=dict(stats),
                )
                candidates = self.db.all_recent(days=7, limit=260)
                candidates.sort(
                    key=lambda a: (int(a.get("credibility_score") or 0) * 0.7
                                   + int(a.get("cluster_size") or 1) * 5
                                   + (20 if a.get("lang") == "en" else 0)),
                    reverse=True,
                )
                enriched = 0
                attempts = 0
                max_attempts = max(limit * 3, 12)
                for article in candidates:
                    if enriched >= limit or attempts >= max_attempts:
                        break
                    if (article.get("discussion_summary") or {}).get("has_data"):
                        continue
                    if article.get("lang") == "zh":
                        strong = [e for e in (article.get("entities") or []) if int(e.get("weight") or 0) >= 6]
                        if len(strong) < 2:
                            continue
                    attempts += 1
                    try:
                        analysis = enrich_article(self.db, article, use_reddit=False)
                        if analysis.get("has_data") and int(analysis.get("sample_size") or 0) >= 3:
                            enriched += 1
                            stats["discussions"] += 1
                            self._set_progress(
                                discussions=enriched,
                                message=f"已补充 {enriched}/{limit} 篇讨论摘要…",
                                stats=dict(stats),
                            )
                    except Exception:
                        continue
                    time.sleep(0.05)

            stats["duration_ms"] = int((utcnow() - started).total_seconds() * 1000)
            self.db.finish_run(run_id, "success", stats)
            self._set_progress(
                phase="idle", message="更新完成", finished_at=iso(utcnow()),
                done=len(SOURCES), total=len(SOURCES), stats=dict(stats),
            )
        except Exception as exc:
            stats["error"] = str(exc)
            self.db.finish_run(run_id, "error", stats, str(exc))
            self._set_progress(phase="error", message=f"更新失败：{exc}", finished_at=iso(utcnow()), stats=dict(stats))
        finally:
            with self.lock:
                self.refreshing = False

    # ------------------------------------------------------------------
    # scheduler
    # ------------------------------------------------------------------
    def _parse_times(self) -> List[Tuple[int, int]]:
        raw = str(self.db.get_setting("refresh_times", "07:30,19:30") or "")
        out = []
        for part in raw.replace("；", ",").replace("，", ",").split(","):
            m = re_match_time(part.strip())
            if m:
                out.append((int(m.group(1)), int(m.group(2))))
        return sorted(set(out)) or [(7, 30), (19, 30)]

    def next_run_iso(self) -> Optional[str]:
        now = datetime.now().astimezone()
        times = self._parse_times()
        candidates = []
        for hour, minute in times:
            candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate <= now:
                candidate += timedelta(days=1)
            candidates.append(candidate)
        return iso(min(candidates).astimezone(timezone.utc)) if candidates else None

    def _scheduler_loop(self) -> None:
        # Let the server finish binding before the first network burst.
        time.sleep(2)
        while not self.stop_event.is_set():
            try:
                if self.db.get_setting("auto_refresh", True):
                    now = datetime.now().astimezone()
                    last = self.db.last_run()
                    last_success = parse_datetime(last.get("finished_at")) if last and last.get("status") == "success" else None
                    due = False
                    for hour, minute in self._parse_times():
                        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                        if scheduled <= now < scheduled + timedelta(minutes=15):
                            if not last_success or last_success < scheduled.astimezone(timezone.utc):
                                due = True
                                break
                    if due and not self.refreshing:
                        self.start_refresh("scheduled")
            except Exception:
                pass
            self.stop_event.wait(25)


def re_match_time(value: str):
    import re
    return re.match(r"^(\d{1,2}):(\d{2})$", value)


def bootstrap_payload(db: Database, service: NewsService) -> Dict[str, Any]:
    counts = db.domain_counts()
    region_counts = db.region_counts()
    favorite_counts = db.favorite_counts()
    domains = []
    for domain in DOMAINS:
        children = []
        for child in domain["children"]:
            children.append({
                **child,
                "count": counts["subdomains"].get(child["id"], 0),
            })
        domains.append({
            **domain,
            "count": counts["domains"].get(domain["id"], 0),
            "children": children,
        })
    statuses = {s["source_id"]: s for s in db.source_statuses()}
    sources = []
    for source in SOURCES:
        item = {k: source[k] for k in ("id", "name", "short", "color", "domain", "subdomain", "tier", "lang", "region", "country", "scope", "scope_label", "desc", "site")}
        item["status"] = statuses.get(source["id"], {})
        sources.append(item)
    return {
        "domains": domains,
        "favorite_categories": [
            {**c, "count": favorite_counts.get(c["id"], 0)} for c in FAVORITE_CATEGORIES
        ],
        "stats": db.stats(),
        "counts": counts,
        "regions": region_counts,
        "sources": sources,
        "settings": db.all_settings(),
        "status": service.status(),
        "server_time": iso(utcnow()),
    }
