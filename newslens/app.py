# -*- coding: utf-8 -*-
"""Local HTTP server for 明镜 NewsLens.  Stdlib only at runtime."""
from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from .classify import auto_categories, domain_label, key_facts
from .config import APP_NAME, APP_VERSION, DEFAULT_PORT, FAVORITE_CATEGORIES, SOURCE_MAP
from .credibility import score_article
from .db import Database
from .discussion import discussion_payload, enrich_article, import_comments
from .service import NewsService, bootstrap_payload
from .textutil import iso, parse_datetime, utcnow
from .translate import TranslationError, translate_article

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT))
WEB_DIR = BUNDLE_DIR / "web"
if getattr(sys, "frozen", False):
    # A packaged exe keeps its database next to the executable, not inside
    # PyInstaller's temporary extraction directory.
    DATA_DIR = Path(sys.executable).resolve().parent / "data"
else:
    DATA_DIR = ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
DB_PATH = DATA_DIR / "newslens.db"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

_handlers = [logging.FileHandler(LOG_DIR / "newslens.log", encoding="utf-8")]
if sys.stdout is not None:
    _handlers.insert(0, logging.StreamHandler(sys.stdout))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=_handlers,
)
log = logging.getLogger("newslens")


class App:
    def __init__(self, db_path: str = str(DB_PATH)):
        self.db = Database(db_path)
        self.db.init()
        self.service = NewsService(self.db)
        self.discussion_pending: set = set()
        self.discussion_lock = threading.Lock()

    def start(self):
        self.service.start()

    # ------------------------------------------------------------------
    # response helpers
    # ------------------------------------------------------------------
    def list_item(self, article: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(article)
        item.pop("content", None)
        item["summary"] = (item.get("summary") or "")[:420]
        item["domain_label"] = domain_label(item.get("domain", ""), item.get("subdomain", ""))
        item["country"] = item.get("country") or "全球"
        item["scope"] = item.get("scope") or "international"
        item["scope_label"] = "国内" if item["scope"] == "domestic" else "国外"
        item["translation"] = item.get("translation") or None
        cred = item.get("credibility") or {}
        item["credibility"] = {
            "score": cred.get("score", item.get("credibility_score", 50)),
            "label": cred.get("label", item.get("credibility_label", "待核实")),
            "color": cred.get("color", "#8b96a5"),
            "source_count": cred.get("source_count", item.get("cluster_size", 1)),
            "summary": cred.get("summary", ""),
        }
        item["excerpt"] = (item.get("summary") or "")[:220]
        return item

    def article_detail(self, article_id: str) -> Optional[Dict[str, Any]]:
        article = self.db.get_article(article_id)
        if not article:
            return None
        if not article.get("credibility"):
            members = self.db.cluster_members(article.get("cluster_id") or article_id)
            cred = score_article(article, members)
            self.db.update_article_credibility(article_id, cred)
            article = self.db.get_article(article_id) or article
        members = self.db.cluster_members(article.get("cluster_id") or article_id)
        cluster = []
        for member in members:
            cluster.append({
                "id": member["id"],
                "title": member["title"],
                "source_id": member["source_id"],
                "source_name": member["source_name"],
                "source_short": member.get("source_short", ""),
                "source_color": member.get("source_color", "#8b96a5"),
                "url": member["url"],
                "published_at": member.get("published_at"),
                "credibility_score": member.get("credibility_score"),
                "domain_label": domain_label(member.get("domain", ""), member.get("subdomain", "")),
                "country": member.get("country", ""),
                "scope": member.get("scope", "international"),
            })
        discussion = discussion_payload(self.db, article_id)
        with self.discussion_lock:
            pending = article_id in self.discussion_pending
        article["domain_label"] = domain_label(article.get("domain", ""), article.get("subdomain", ""))
        article["translation"] = self.db.get_translation(article_id)
        article["facts"] = key_facts(
            article.get("title", ""), article.get("summary", ""), article.get("content", ""),
            article.get("entities") or [],
        )
        related_items, _ = self.db.query_articles(
            domain=article.get("domain", ""), sort="latest", limit=7, page=1
        )
        related = []
        for item in related_items:
            if item["id"] == article_id or item.get("cluster_id") == article.get("cluster_id"):
                continue
            related.append({
                "id": item["id"], "title": item["title"],
                "source_name": item.get("source_name", ""),
                "source_color": item.get("source_color", "#8b96a5"),
                "published_at": item.get("published_at"),
                "credibility_score": item.get("credibility_score"),
            })
            if len(related) >= 4:
                break
        return {
            "article": article,
            "cluster": cluster,
            "discussion": discussion,
            "discussion_pending": pending,
            "related": related,
        }

    def digest(self) -> Dict[str, Any]:
        items = self.db.all_recent(days=1, limit=240)
        if not items:
            return {"items": [], "summary": "今天还没有收录资讯，点击右上角「更新」开始。", "themes": []}
        items.sort(
            key=lambda a: (int(a.get("credibility_score") or 0) * 0.7
                           + int(a.get("cluster_size") or 1) * 6
                           + int(a.get("discussion_count") or 0) * 0.04),
            reverse=True,
        )
        top = items[:5]
        tag_counts: Dict[str, int] = {}
        for item in items:
            for tag in item.get("tags") or []:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        themes = [{"name": k, "count": v} for k, v in sorted(tag_counts.items(), key=lambda kv: -kv[1])[:6]]
        high = sum(1 for i in items if int(i.get("credibility_score") or 0) >= 80)
        summary = (
            f"过去 24 小时收录 {len(items)} 条资讯，其中 {high} 条获得高可信评级。"
            f"当前最集中的议题是{'、'.join(t['name'] for t in themes[:3]) or '多领域动态'}。"
        )
        top_items = [self.list_item(i) for i in top]
        translations = self.db.translations_for_ids([i["id"] for i in top])
        for item in top_items:
            if item["id"] in translations:
                item["translation"] = translations[item["id"]]
        return {
            "items": top_items,
            "summary": summary,
            "themes": themes,
            "count": len(items),
            "high": high,
        }

    def start_discussion(self, article_id: str, force: bool = False) -> bool:
        with self.discussion_lock:
            if article_id in self.discussion_pending:
                return False
            self.discussion_pending.add(article_id)

        def worker():
            try:
                article = self.db.get_article(article_id)
                if article:
                    enrich_article(self.db, article, force=force)
            except Exception as exc:
                log.warning("discussion enrichment failed for %s: %s", article_id, exc)
            finally:
                with self.discussion_lock:
                    self.discussion_pending.discard(article_id)

        threading.Thread(target=worker, daemon=True, name=f"discussion-{article_id}").start()
        return True

    def set_favorite(self, article_id: str, value: bool, categories=None):
        return self.db.toggle_favorite(article_id, value, categories)


APP: Optional[App] = None


class Handler(BaseHTTPRequestHandler):
    server_version = f"NewsLens/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------------
    # plumbing
    # ------------------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, payload: Any, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, body)

    def _error(self, message: str, status: int = 400):
        self._json({"error": message, "status": status}, status=status)

    def _read_json(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 4_000_000:
            raise ValueError("请求体过大")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _path(self):
        parsed = urllib.parse.urlsplit(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    # ------------------------------------------------------------------
    # routes
    # ------------------------------------------------------------------
    def do_GET(self):
        path, query = self._path()
        if path == "/api/health":
            self._json({"ok": True, "app": APP_NAME, "version": APP_VERSION, "time": iso(utcnow())})
            return
        if path == "/api/bootstrap":
            self._json(bootstrap_payload(APP.db, APP.service))
            return
        if path == "/api/status":
            self._json(APP.service.status())
            return
        if path == "/api/digest":
            self._json(APP.digest())
            return
        if path == "/api/settings":
            self._json({"settings": APP.db.all_settings()})
            return
        if path == "/api/sources":
            self._json({"sources": bootstrap_payload(APP.db, APP.service)["sources"]})
            return
        if path == "/api/articles":
            try:
                page = int((query.get("page") or ["1"])[0])
                limit = int((query.get("limit") or ["30"])[0])
            except ValueError:
                page, limit = 1, 30
            items, total = APP.db.query_articles(
                domain=(query.get("domain") or [""])[0],
                subdomain=(query.get("subdomain") or [""])[0],
                scope=(query.get("scope") or [""])[0],
                country=(query.get("country") or [""])[0],
                q=(query.get("q") or [""])[0],
                filter_key=(query.get("filter") or ["all"])[0],
                sort=(query.get("sort") or ["latest"])[0],
                favorite_category=(query.get("category") or [""])[0],
                page=page,
                limit=limit,
            )
            public = [APP.list_item(i) for i in items]
            translations = APP.db.translations_for_ids([i["id"] for i in items])
            for item in public:
                if item["id"] in translations:
                    item["translation"] = translations[item["id"]]
            self._json({
                "items": public, "total": total, "page": page, "limit": limit,
                "has_more": page * limit < total,
            })
            return
        if path.startswith("/api/articles/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 3:
                article_id = parts[2]
                detail = APP.article_detail(article_id)
                if not detail:
                    self._error("资讯不存在或已过期", 404)
                    return
                self._json(detail)
                return
            if len(parts) == 4 and parts[3] == "discussion":
                article_id = parts[2]
                if not APP.db.get_article(article_id):
                    self._error("资讯不存在或已过期", 404)
                    return
                payload = discussion_payload(APP.db, article_id)
                with APP.discussion_lock:
                    payload["pending"] = article_id in APP.discussion_pending
                self._json(payload)
                return
        if path == "/api/export":
            items, total = APP.db.query_articles(limit=100, page=1)
            self._json({"exported_at": iso(utcnow()), "count": total, "items": [APP.list_item(i) for i in items]})
            return
        # static files
        self._serve_static(path)

    def do_PUT(self):
        self.do_POST()

    def do_POST(self):
        path, _query = self._path()
        try:
            body = self._read_json()
        except Exception as exc:
            self._error(f"无效请求：{exc}", 400)
            return

        if path == "/api/refresh":
            started = APP.service.start_refresh("manual")
            self._json({"started": started, "status": APP.service.status()})
            return
        if path.startswith("/api/articles/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) >= 3:
                article_id = parts[2]
                if len(parts) == 4 and parts[3] == "favorite":
                    value = bool(body.get("value"))
                    categories = body.get("categories")
                    if categories is not None and not isinstance(categories, list):
                        categories = None
                    article = APP.set_favorite(article_id, value, categories)
                    if not article:
                        self._error("资讯不存在或已过期", 404)
                        return
                    self._json({"article": APP.list_item(article)})
                    return
                if len(parts) == 4 and parts[3] == "categories":
                    categories = body.get("categories") or []
                    article = APP.db.set_favorite_categories(article_id, categories)
                    if not article:
                        self._error("资讯不存在", 404)
                        return
                    self._json({"article": APP.list_item(article)})
                    return
                if len(parts) == 4 and parts[3] == "read":
                    APP.db.mark_read(article_id)
                    self._json({"ok": True})
                    return
                if len(parts) == 4 and parts[3] == "translate":
                    article = APP.db.get_article(article_id)
                    if not article:
                        self._error("资讯不存在或已过期", 404)
                        return
                    try:
                        translation = translate_article(APP.db, article, force=bool(body.get("force")))
                    except TranslationError as exc:
                        self._json({"error": str(exc), "translation": APP.db.get_translation(article_id)}, 503)
                        return
                    self._json({"translation": translation or {}})
                    return
                if len(parts) == 4 and parts[3] == "discussion":
                    started = APP.start_discussion(article_id, force=bool(body.get("force")))
                    self._json({"started": started, "pending": True})
                    return
                if len(parts) == 4 and parts[3] == "comments":
                    analysis = import_comments(APP.db, article_id, body.get("text") or "")
                    if analysis.get("error"):
                        self._error(analysis["error"], 400)
                        return
                    self._json({"analysis": analysis})
                    return
        if path == "/api/settings":
            try:
                settings = APP.db.update_settings(body)
                self._json({"settings": settings})
            except Exception as exc:
                self._error(str(exc), 400)
            return
        if path == "/api/cleanup":
            result = APP.db.cleanup(int(APP.db.get_setting("retention_days", 30) or 30))
            self._json(result)
            return
        self._error("未知接口", 404)

    # ------------------------------------------------------------------
    # static
    # ------------------------------------------------------------------
    def _serve_static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        rel = path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._error("Forbidden", 403)
            return
        if not target.is_file():
            # SPA fallback for unknown non-API paths.
            target = WEB_DIR / "index.html"
        try:
            data = target.read_bytes()
        except OSError:
            self._error("Not found", 404)
            return
        content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        cache = "no-cache"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # On Windows SO_REUSEADDR can let us bind to a port another server is
        # already using, which would create exactly the "wrong app on the
        # port" confusion.  Ask Windows for an exclusive bind instead.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


class QuietHTTPServer(ThreadingHTTPServer):
    """Suppress noisy client disconnect tracebacks."""
    def handle_error(self, request, client_address):
        exc_type = sys.exc_info()[0]
        if exc_type in (ConnectionResetError, BrokenPipeError, TimeoutError):
            return
        super().handle_error(request, client_address)


def _existing_instance(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as resp:
            if resp.status != 200:
                return False
            payload = json.loads(resp.read().decode("utf-8", "ignore"))
            return payload.get("app") == APP_NAME
    except Exception:
        return False


def _say(*parts) -> None:
    if sys.stdout is not None:
        print(*parts)


def _open_url(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        if os.name == "nt":
            try:
                os.startfile(url)  # type: ignore[attr-defined]
            except Exception:
                log.warning("could not open browser for %s", url)


def _start_server(args):
    global APP
    if _existing_instance(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        _say(f"明镜已经在运行：{url}")
        if not args.no_open:
            _open_url(url)
        return None, None, url

    port = args.port
    for candidate in range(args.port, args.port + 31):
        if _port_available(candidate):
            port = candidate
            break
    else:
        raise RuntimeError("没有找到可用端口，请关闭其他本地服务后重试。")

    APP = App(args.db)
    APP.start()
    server = QuietHTTPServer((args.host, port), Handler)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{port}/"
    return APP, server, url


def _tray_image():
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (10, 13, 17, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, 62, 62), radius=15, fill=(15, 21, 24, 255), outline=(125, 211, 199, 160), width=2)
    draw.ellipse((15, 15, 43, 43), outline=(125, 211, 199, 255), width=4)
    draw.ellipse((25, 25, 33, 33), fill=(125, 211, 199, 255))
    draw.line((41, 41, 52, 52), fill=(240, 179, 91, 255), width=5)
    return image


def _run_tray(app, server, url: str) -> None:
    """Windowed mode: keep the server alive without a console window.

    The tray menu is the user-facing on/off switch, so closing a black console
    by accident can no longer kill the app.
    """
    import pystray
    from pystray import Menu, MenuItem

    server_thread = threading.Thread(target=server.serve_forever, name="newslens-http", daemon=True)
    server_thread.start()

    def on_open(icon, item):
        _open_url(url)

    def on_refresh(icon, item):
        app.service.start_refresh("tray")

    def on_quit(icon, item):
        app.service.stop()
        try:
            server.shutdown()
        except Exception:
            pass
        icon.stop()

    icon = pystray.Icon(
        "newslens",
        _tray_image(),
        "明镜 NewsLens · 本地资讯雷达",
        menu=Menu(
            MenuItem("打开明镜", on_open, default=True),
            MenuItem("立即更新", on_refresh),
            Menu.SEPARATOR,
            MenuItem("退出", on_quit),
        ),
    )
    log.info("NewsLens tray started at %s", url)
    icon.run()


def main(argv=None):
    parser = argparse.ArgumentParser(description="明镜 NewsLens 本地资讯雷达")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--tray", action="store_true", help="运行在系统托盘（无控制台窗口）")
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args(argv)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    app = None
    server = None
    try:
        app, server, url = _start_server(args)
        if server is None:
            return 0
        use_tray = bool(args.tray or (getattr(sys, "frozen", False) and not args.no_tray))
        if use_tray:
            if not args.no_open:
                threading.Timer(0.6, lambda: _open_url(url)).start()
            _run_tray(app, server, url)
            return 0

        _say("=" * 62)
        _say("  明镜 NewsLens · 本地资讯雷达")
        _say(f"  {url}")
        _say(f"  数据保留：{app.db.get_setting('retention_days', 30)} 天 · Ctrl+C 停止")
        _say("=" * 62)
        if not args.no_open:
            threading.Timer(0.8, lambda: _open_url(url)).start()
        server.serve_forever()
        return 0
    except KeyboardInterrupt:
        _say("\n正在停止…")
        return 0
    except Exception as exc:
        log.exception("NewsLens failed to start")
        if getattr(sys, "frozen", False) and os.name == "nt":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, f"明镜启动失败：\n{exc}", "明镜 NewsLens", 0x10)
            except Exception:
                pass
        raise
    finally:
        if app is not None:
            app.service.stop()
        if server is not None:
            try:
                server.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
