# -*- coding: utf-8 -*-
"""Static configuration: domains, sources, retention and UI metadata."""
from __future__ import annotations

from typing import Any, Dict, List

APP_NAME = "明镜"
APP_SUBTITLE = "NEWS INTELLIGENCE"
APP_VERSION = "1.3.0"
DEFAULT_PORT = 8899

# Ordered navigation tree.  The front-end renders this as the left rail.
DOMAINS: List[Dict[str, Any]] = [
    {
        "id": "tech",
        "name": "科技",
        "en": "TECH",
        "desc": "技术演进、产品变化与产业变量",
        "color": "#7dd3c7",
        "icon": "cpu",
        "children": [
            {"id": "ai", "name": "AI 与前沿", "desc": "模型、智能体与研究突破"},
            {"id": "gadgets", "name": "消费电子", "desc": "手机、汽车与智能硬件"},
            {"id": "chips", "name": "芯片与算力", "desc": "半导体、数据中心与基础设施"},
            {"id": "internet", "name": "互联网与平台", "desc": "平台生态、流量与商业模式"},
            {"id": "software", "name": "软件与工具", "desc": "开发者、效率工具与开源"},
            {"id": "science", "name": "科学发现", "desc": "基础研究、航天与生命科学"},
        ],
    },
    {
        "id": "money",
        "name": "赚钱",
        "en": "MONEY",
        "desc": "钱往哪里流，机会在哪里出现",
        "color": "#f0b35b",
        "icon": "trend",
        "children": [
            {"id": "macro", "name": "宏观经济", "desc": "增长、通胀、利率与就业"},
            {"id": "companies", "name": "公司与财报", "desc": "业绩、战略与人事变动"},
            {"id": "markets", "name": "市场与投资", "desc": "股债汇商与资产配置"},
            {"id": "startups", "name": "创业与融资", "desc": "融资、并购与退出"},
            {"id": "consumer", "name": "消费与商业", "desc": "零售、品牌与需求变化"},
        ],
    },
    {
        "id": "society",
        "name": "政治与社会",
        "en": "POLITICS & SOCIETY",
        "desc": "冲突、抗议、选举与公共危机，不回避现场",
        "color": "#ff8a8a",
        "icon": "globe",
        "children": [
            {"id": "world-politics", "name": "国际政治", "desc": "政府、外交、战争与安全"},
            {"id": "unrest", "name": "社会动荡", "desc": "抗议、骚乱、罢工与公共秩序"},
            {"id": "conflict", "name": "冲突与安全", "desc": "军事行动、袭击与地区冲突"},
            {"id": "elections", "name": "选举与治理", "desc": "选举、公投与政权更替"},
            {"id": "humanitarian", "name": "人道与灾难", "desc": "灾害、难民与公共卫生"},
        ],
    },
    {
        "id": "policy",
        "name": "政策与监管",
        "en": "POLICY",
        "desc": "规则变化如何重塑行业",
        "color": "#9db7ff",
        "icon": "shield",
        "children": [
            {"id": "tech-policy", "name": "科技监管", "desc": "AI 治理、数据与平台规则"},
            {"id": "fin-reg", "name": "金融监管", "desc": "央行、证券与合规动态"},
        ],
    },
    {
        "id": "world",
        "name": "全球变量",
        "en": "WORLD",
        "desc": "供应链、能源与地缘政治",
        "color": "#c4a7ff",
        "icon": "globe",
        "children": [
            {"id": "supply-chain", "name": "供应链", "desc": "制造、贸易与产业迁移"},
            {"id": "energy", "name": "能源与资源", "desc": "电力、石油与关键矿产"},
            {"id": "geopolitics", "name": "地缘政治", "desc": "冲突、选举与跨境政策"},
        ],
    },
]

DOMAIN_MAP: Dict[str, Dict[str, Any]] = {}
SUBDOMAIN_MAP: Dict[str, Dict[str, Any]] = {}
for _domain in DOMAINS:
    DOMAIN_MAP[_domain["id"]] = _domain
    for _child in _domain["children"]:
        SUBDOMAIN_MAP[_child["id"]] = {**_child, "parent": _domain["id"]}

# Source tiers drive part of the credibility score.  official=primary source,
# tier1=major mainstream desk, tier2=specialist/industry, tier3=community/aggregator.
SOURCES: List[Dict[str, Any]] = [
    {
        "id": "ithome", "name": "IT之家", "short": "IT", "color": "#e5484d",
        "feed": "https://www.ithome.com/rss/", "site": "https://www.ithome.com/",
        "domain": "tech", "subdomain": "gadgets", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "科技资讯与消费电子",
    },
    {
        "id": "36kr", "name": "36氪", "short": "36", "color": "#3b82f6",
        "feed": "https://www.36kr.com/feed", "site": "https://www.36kr.com/",
        "domain": "money", "subdomain": "startups", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "创投、公司与新经济",
    },
    {
        "id": "tmtpost", "name": "钛媒体", "short": "钛", "color": "#ff6b35",
        "feed": "https://www.tmtpost.com/rss", "site": "https://www.tmtpost.com/",
        "domain": "tech", "subdomain": "internet", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "科技与商业深度报道",
    },
    {
        "id": "ifanr", "name": "爱范儿", "short": "爱", "color": "#ff3b30",
        "feed": "https://www.ifanr.com/feed", "site": "https://www.ifanr.com/",
        "domain": "tech", "subdomain": "gadgets", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "数字生活与产品体验",
    },
    {
        "id": "sspai", "name": "少数派", "short": "少", "color": "#e04a4a",
        "feed": "https://sspai.com/feed", "site": "https://sspai.com/",
        "domain": "tech", "subdomain": "software", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "效率工具与数字生活",
    },
    {
        "id": "qbitai", "name": "量子位", "short": "量", "color": "#7c5cff",
        "feed": "https://www.qbitai.com/feed", "site": "https://www.qbitai.com/",
        "domain": "tech", "subdomain": "ai", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "人工智能前沿",
    },
    {
        "id": "leiphone", "name": "雷峰网", "short": "雷", "color": "#00a3ff",
        "feed": "https://www.leiphone.com/feed", "site": "https://www.leiphone.com/",
        "domain": "tech", "subdomain": "ai", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "AI 与硬科技",
    },
    {
        "id": "geekpark", "name": "极客公园", "short": "极", "color": "#d7ff3f",
        "feed": "https://www.geekpark.net/rss", "site": "https://www.geekpark.net/",
        "domain": "tech", "subdomain": "internet", "tier": 2, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "科技创新与产品",
    },
    {
        "id": "solidot", "name": "Solidot", "short": "S", "color": "#4ade80",
        "feed": "https://www.solidot.org/index.rss", "site": "https://www.solidot.org/",
        "domain": "tech", "subdomain": "science", "tier": 3, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "科技与科学社区",
    },
    {
        "id": "chinanews_finance", "name": "中新财经", "short": "中", "color": "#c0392b",
        "feed": "https://www.chinanews.com.cn/rss/finance.xml", "site": "https://www.chinanews.com.cn/",
        "domain": "money", "subdomain": "macro", "tier": 1, "lang": "zh",
        "kind": "rss", "region": "中国", "desc": "财经政策与产业",
    },
    {
        "id": "techcrunch", "name": "TechCrunch", "short": "TC", "color": "#0a9e01",
        "feed": "https://techcrunch.com/feed/", "site": "https://techcrunch.com/",
        "domain": "tech", "subdomain": "internet", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "科技公司与创业",
    },
    {
        "id": "verge", "name": "The Verge", "short": "V", "color": "#fa4b2a",
        "feed": "https://www.theverge.com/rss/index.xml", "site": "https://www.theverge.com/",
        "domain": "tech", "subdomain": "gadgets", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "消费科技与平台",
    },
    {
        "id": "arstechnica", "name": "Ars Technica", "short": "Ars", "color": "#ff4e00",
        "feed": "https://feeds.arstechnica.com/arstechnica/index", "site": "https://arstechnica.com/",
        "domain": "tech", "subdomain": "software", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "技术、科学与政策",
    },
    {
        "id": "wired", "name": "WIRED", "short": "W", "color": "#d4d4d4",
        "feed": "https://www.wired.com/feed/rss", "site": "https://www.wired.com/",
        "domain": "tech", "subdomain": "science", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "科技文化与未来",
    },
    {
        "id": "mittr", "name": "MIT Tech Review", "short": "MIT", "color": "#a3e635",
        "feed": "https://www.technologyreview.com/feed/", "site": "https://www.technologyreview.com/",
        "domain": "tech", "subdomain": "ai", "tier": 1, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "技术趋势与深度分析",
    },
    {
        "id": "cnbc", "name": "CNBC", "short": "CNBC", "color": "#005594",
        "feed": "https://www.cnbc.com/id/100003114/device/rss/rss.html", "site": "https://www.cnbc.com/",
        "domain": "money", "subdomain": "markets", "tier": 1, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "全球市场与商业",
    },
    {
        "id": "marketwatch", "name": "MarketWatch", "short": "MW", "color": "#00a650",
        "feed": "https://feeds.content.dowjones.io/public/rss/mw_topstories", "site": "https://www.marketwatch.com/",
        "domain": "money", "subdomain": "markets", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "市场行情与投资",
    },
    {
        "id": "zdnet", "name": "ZDNET", "short": "ZD", "color": "#e60000",
        "feed": "https://www.zdnet.com/news/rss.xml", "site": "https://www.zdnet.com/",
        "domain": "tech", "subdomain": "software", "tier": 2, "lang": "en",
        "kind": "rss", "region": "美国", "desc": "企业技术与数字化",
    },
    {
        "id": "fed", "name": "美联储", "short": "FED", "color": "#5b8def",
        "feed": "https://www.federalreserve.gov/feeds/press_all.xml", "site": "https://www.federalreserve.gov/",
        "domain": "policy", "subdomain": "fin-reg", "tier": "official", "lang": "en",
        "kind": "rss", "region": "美国", "desc": "货币政策与银行监管",
    },
    {
        "id": "sec", "name": "美国 SEC", "short": "SEC", "color": "#8b9bb4",
        "feed": "https://www.sec.gov/news/pressreleases.rss", "site": "https://www.sec.gov/",
        "domain": "policy", "subdomain": "fin-reg", "tier": "official", "lang": "en",
        "kind": "rss", "region": "美国", "desc": "证券监管与执法",
    },
    {
        "id": "france24", "name": "France 24", "short": "F24", "color": "#ffd166",
        "feed": "https://www.france24.com/en/world/rss", "site": "https://www.france24.com/en/",
        "domain": "society", "subdomain": "world-politics", "tier": 1, "lang": "en",
        "kind": "rss", "region": "法国", "country": "法国", "scope": "international",
        "desc": "法国国际新闻与地缘政治",
    },
    {
        "id": "npr_world", "name": "NPR World", "short": "NPR", "color": "#e11d48",
        "feed": "https://feeds.npr.org/1004/rss.xml", "site": "https://www.npr.org/sections/world/",
        "domain": "society", "subdomain": "world-politics", "tier": 1, "lang": "en",
        "kind": "rss", "region": "美国", "country": "美国", "scope": "international",
        "desc": "美国公共广播的国际报道",
    },
    {
        "id": "un_news", "name": "UN News", "short": "UN", "color": "#5b9bd5",
        "feed": "https://news.un.org/feed/subscribe/en/news/all/rss.xml", "site": "https://news.un.org/en/",
        "domain": "society", "subdomain": "humanitarian", "tier": "official", "lang": "en",
        "kind": "rss", "region": "全球", "country": "全球", "scope": "international",
        "desc": "联合国人道、危机与全球治理",
    },
    {
        "id": "anadolu_world", "name": "Anadolu Agency", "short": "AA", "color": "#e63946",
        "feed": "https://www.aa.com.tr/en/rss/default?cat=world", "site": "https://www.aa.com.tr/en/world",
        "domain": "society", "subdomain": "conflict", "tier": 2, "lang": "en",
        "kind": "rss", "region": "土耳其", "country": "土耳其", "scope": "international",
        "desc": "土耳其通讯社的中东与全球报道",
    },
    {
        "id": "hn", "name": "Hacker News", "short": "HN", "color": "#ff6600",
        "feed": "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=40",
        "site": "https://news.ycombinator.com/",
        "domain": "tech", "subdomain": "software", "tier": 3, "lang": "en",
        "kind": "hn", "region": "全球", "desc": "技术社区热度与讨论",
    },
]

SOURCE_MAP: Dict[str, Dict[str, Any]] = {s["id"]: s for s in SOURCES}

# Normalise region metadata for every source.  `region` was already used for
# display; country/scope make the domestic-vs-international split explicit.
for _source in SOURCES:
    _country = _source.get("country") or _source.get("region") or "全球"
    _source["country"] = _country
    _source.setdefault("scope", "domestic" if _country == "中国" else "international")
    _source["scope_label"] = "国内" if _source["scope"] == "domestic" else "国外"

# Auto-classification buckets for favourites.  A favourite can belong to more
# than one bucket; conditions are deliberately explainable.
FAVORITE_CATEGORIES: List[Dict[str, Any]] = [
    {
        "id": "investment", "name": "投资线索", "icon": "trend", "color": "#f0b35b",
        "desc": "融资、财报、利率、资产价格与交易机会",
    },
    {
        "id": "product", "name": "产品灵感", "icon": "spark", "color": "#7dd3c7",
        "desc": "新产品、新能力、可借鉴的交互与商业模式",
    },
    {
        "id": "risk", "name": "风险预警", "icon": "alert", "color": "#ff7a7a",
        "desc": "裁员、诉讼、召回、监管处罚与下行信号",
    },
    {
        "id": "deep", "name": "深度研判", "icon": "book", "color": "#9db7ff",
        "desc": "高可信、长文本或带有明确分析框架",
    },
    {
        "id": "verify", "name": "待核实", "icon": "search", "color": "#c4a7ff",
        "desc": "单一信源、措辞夸张或关键信息缺失",
    },
    {
        "id": "watch", "name": "长期观察", "icon": "eye", "color": "#8b96a5",
        "desc": "暂不行动，但值得持续跟踪的变量",
    },
]
FAVORITE_CATEGORY_MAP = {c["id"]: c for c in FAVORITE_CATEGORIES}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "retention_days": 30,
    "refresh_times": "07:30,19:30",
    "auto_refresh": True,
    "fetch_on_start": True,
    "max_items_per_source": 80,
    "auto_enrich": True,
    "auto_enrich_limit": 12,
    "discussion_enabled": True,
    "reddit_enabled": True,
    "hn_enabled": True,
    "translation_enabled": True,
    "auto_translate_limit": 6,
    "llm_enabled": False,
    "llm_base_url": "https://api.deepseek.com",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    "digest_size": 5,
}

STOPWORDS_ZH = set(
    "的 了 和 与 及 或 在 是 为 对 从 到 将 已 被 把 让 向 于 中 上 下 这 那 一个 一种 "
    "我们 他们 你们 自己 可以 可能 已经 正在 表示 认为 称 据 报道 消息 记者 编辑 "
    "什么 如何 为什么 以及 但是 因为 所以 如果 没有 不是 就是 还是 这个 那个 这些 那些 "
    "公司 市场 今日 昨天 今天 目前 进行 相关 方面 问题 情况 出现 发布 宣布 显示 数据".split()
)
STOPWORDS_EN = set(
    "the a an and or but if then than that this these those is are was were be been being "
    "to of in on at for from by with as about into over after before under above between "
    "it its his her their our your my we you they he she i not no yes more most less least "
    "new news says said say report reports reported according could would should may might "
    "will can has have had do does did how what why when where who which while also just "
    "up down out off than too very much many some any all one two three first last "
    "company companies market markets today yesterday tomorrow week year years month".split()
)

SENSATIONAL_PATTERNS = [
    "震惊", "炸裂", "王炸", "彻底", "失控", "崩了", "完了", "疯了", "刚刚", "突发",
    "重磅", "揭秘", "内幕", "惊天", "史上最", "前所未有", "一夜之间", "全网",
    "shocking", "you won't believe", "bombshell", "explosive", "slams", "destroys",
    "obliterates", "just in", "breaking", "panic", "meltdown", "crisis",
]
ANONYMOUS_PATTERNS = [
    "知情人士", "消息人士", "接近", "网传", "传闻", "据说", "有人称", "疑似",
    "rumor", "reportedly", "sources say", "people familiar", "allegedly", "unconfirmed",
]
SPECULATION_PATTERNS = [
    "或将", "有望", "预计", "可能会", "或将", "将会", "拟", "考虑", "传闻",
    "could", "may", "might", "expected to", "plans to", "reportedly", "speculation",
]
ATTRIBUTION_PATTERNS = [
    "表示", "称", "公告", "声明", "报告", "文件", "数据显示", "采访", "回应",
    "according to", "said", "stated", "announced", "filing", "report", "spokesperson",
    "press release", "official",
]
OFFICIAL_PATTERNS = [
    "公告", "财报", "招股书", "监管文件", "新闻稿", "白皮书", "官方",
    "press release", "filing", "annual report", "earnings", "official statement",
]
