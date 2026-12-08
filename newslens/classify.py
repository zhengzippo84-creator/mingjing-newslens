# -*- coding: utf-8 -*-
"""Rule-based domain classification, entity extraction and auto-favourites.

The rules are intentionally visible and editable.  They are a first pass, not a
claim of semantic omniscience: the UI always lets the reader inspect the source.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Sequence, Set, Tuple

from .config import DOMAIN_MAP, FAVORITE_CATEGORIES, SOURCE_MAP, SUBDOMAIN_MAP
from .textutil import clean_text, extract_numbers, normalize_title

# ---------------------------------------------------------------------------
# Entities: canonical label + aliases.  English aliases are matched with word
# boundaries; Chinese aliases are matched as substrings.
# ---------------------------------------------------------------------------
ENTITY_DEFS: List[Tuple[str, List[str], str, int]] = [
    ("OpenAI", ["OpenAI", "开放人工智能"], "company", 10),
    ("Nvidia", ["Nvidia", "NVIDIA", "英伟达"], "company", 10),
    ("Microsoft", ["Microsoft", "微软"], "company", 9),
    ("Apple", ["Apple", "苹果公司", "苹果"], "company", 9),
    ("Google", ["Google", "谷歌"], "company", 9),
    ("Alphabet", ["Alphabet"], "company", 7),
    ("Meta", ["Meta", "Facebook", "脸书"], "company", 8),
    ("Amazon", ["Amazon", "亚马逊"], "company", 8),
    ("Tesla", ["Tesla", "特斯拉"], "company", 9),
    ("SpaceX", ["SpaceX", "太空探索技术"], "company", 7),
    ("Anthropic", ["Anthropic"], "company", 8),
    ("DeepSeek", ["DeepSeek", "深度求索"], "company", 9),
    ("Alibaba", ["Alibaba", "阿里巴巴", "阿里"], "company", 8),
    ("Tencent", ["Tencent", "腾讯"], "company", 8),
    ("ByteDance", ["ByteDance", "字节跳动", "字节"], "company", 8),
    ("Huawei", ["Huawei", "华为"], "company", 9),
    ("Xiaomi", ["Xiaomi", "小米"], "company", 8),
    ("Samsung", ["Samsung", "三星电子", "三星"], "company", 8),
    ("TSMC", ["TSMC", "台积电"], "company", 9),
    ("AMD", ["AMD", "超威半导体"], "company", 8),
    ("Intel", ["Intel", "英特尔"], "company", 8),
    ("Qualcomm", ["Qualcomm", "高通"], "company", 8),
    ("Broadcom", ["Broadcom", "博通"], "company", 7),
    ("ASML", ["ASML", "阿斯麦"], "company", 7),
    ("Arm", ["Arm"], "company", 6),
    ("SoftBank", ["SoftBank", "软银"], "company", 6),
    ("Baidu", ["Baidu", "百度"], "company", 7),
    ("JD.com", ["JD.com", "京东"], "company", 6),
    ("Pinduoduo", ["Pinduoduo", "拼多多", "Temu"], "company", 7),
    ("Meituan", ["Meituan", "美团"], "company", 7),
    ("Didi", ["Didi", "滴滴"], "company", 6),
    ("BYD", ["BYD", "比亚迪"], "company", 8),
    ("CATL", ["CATL", "宁德时代"], "company", 8),
    ("Sony", ["Sony", "索尼"], "company", 6),
    ("Nintendo", ["Nintendo", "任天堂"], "company", 6),
    ("Netflix", ["Netflix", "奈飞"], "company", 6),
    ("Disney", ["Disney", "迪士尼"], "company", 6),
    ("Salesforce", ["Salesforce"], "company", 5),
    ("Oracle", ["Oracle", "甲骨文"], "company", 5),
    ("SAP", ["SAP"], "company", 5),
    ("IBM", ["IBM"], "company", 5),
    ("Uber", ["Uber", "优步"], "company", 5),
    ("Airbnb", ["Airbnb", "爱彼迎"], "company", 5),
    ("Stripe", ["Stripe"], "company", 5),
    ("Coinbase", ["Coinbase"], "company", 6),
    ("Binance", ["Binance", "币安"], "company", 6),
    ("JPMorgan", ["JPMorgan", "摩根大通"], "company", 7),
    ("Goldman Sachs", ["Goldman Sachs", "高盛"], "company", 7),
    ("Morgan Stanley", ["Morgan Stanley", "摩根士丹利"], "company", 6),
    ("BlackRock", ["BlackRock", "贝莱德"], "company", 6),
    ("Berkshire Hathaway", ["Berkshire Hathaway", "伯克希尔"], "company", 6),
    ("Toyota", ["Toyota", "丰田"], "company", 6),
    ("Volkswagen", ["Volkswagen", "大众汽车"], "company", 5),
    ("Boeing", ["Boeing", "波音"], "company", 5),
    ("Airbus", ["Airbus", "空客"], "company", 5),
    ("Federal Reserve", ["Federal Reserve", "美联储", "Fed"], "org", 9),
    ("ECB", ["European Central Bank", "ECB", "欧洲央行"], "org", 7),
    ("SEC", ["Securities and Exchange Commission", "美国证券交易委员会", "SEC"], "org", 8),
    ("IMF", ["IMF", "International Monetary Fund", "国际货币基金组织"], "org", 6),
    ("OPEC", ["OPEC", "欧佩克"], "org", 6),
    ("Jensen Huang", ["Jensen Huang", "黄仁勋"], "person", 8),
    ("Elon Musk", ["Elon Musk", "马斯克"], "person", 8),
    ("Sam Altman", ["Sam Altman", "奥特曼"], "person", 8),
    ("Mark Zuckerberg", ["Mark Zuckerberg", "扎克伯格"], "person", 7),
    ("Tim Cook", ["Tim Cook", "库克"], "person", 6),
    ("Donald Trump", ["Donald Trump", "特朗普"], "person", 8),
    ("Jerome Powell", ["Jerome Powell", "鲍威尔"], "person", 7),
    ("Lei Jun", ["Lei Jun", "雷军"], "person", 6),
    ("ChatGPT", ["ChatGPT"], "tech", 8),
    ("Claude", ["Claude"], "tech", 7),
    ("Gemini", ["Gemini"], "tech", 7),
    ("Llama", ["Llama"], "tech", 6),
    ("Qwen", ["Qwen", "通义千问"], "tech", 6),
    ("Sora", ["Sora"], "tech", 6),
    ("AI", ["人工智能", "生成式 AI", "生成式AI", "AI"], "tech", 5),
    ("LLM", ["大模型", "大语言模型", "LLM"], "tech", 6),
    ("Bitcoin", ["Bitcoin", "比特币"], "asset", 8),
    ("Ethereum", ["Ethereum", "以太坊"], "asset", 7),
    ("Stablecoin", ["Stablecoin", "稳定币"], "asset", 7),
    ("GPU", ["GPU", "图形处理器"], "tech", 7),
    ("HBM", ["HBM", "高带宽内存"], "tech", 7),
    ("Chip", ["芯片", "半导体", "晶圆", "光刻"], "tech", 6),
    ("Robotaxi", ["Robotaxi", "自动驾驶", "无人驾驶"], "tech", 7),
    ("Robot", ["机器人", "人形机器人", "具身智能"], "tech", 6),
    ("Quantum", ["量子计算", "量子", "quantum"], "tech", 6),
    ("Open source", ["开源", "open source"], "tech", 5),
    ("Cloud", ["云计算", "云服务", "data center", "数据中心"], "tech", 5),
    ("China", ["中国", "China", "Chinese"], "geo", 5),
    ("United States", ["美国", "United States", "U.S.", "Washington"], "geo", 5),
    ("European Union", ["欧盟", "European Union", "EU"], "geo", 4),
    ("Japan", ["日本", "Japan"], "geo", 4),
    ("South Korea", ["韩国", "South Korea", "Korea"], "geo", 4),
    ("India", ["印度", "India"], "geo", 4),
    ("Taiwan", ["台湾", "Taiwan"], "geo", 4),
    ("Russia", ["俄罗斯", "Russia"], "geo", 4),
    ("Ukraine", ["乌克兰", "Ukraine"], "geo", 4),
    ("Middle East", ["中东", "Middle East"], "geo", 4),
    ("Israel", ["以色列", "Israel"], "geo", 4),
]

EN_ENTITY_INDEX: Dict[str, Tuple[str, str, int]] = {}
ZH_ENTITY_INDEX: Dict[str, Tuple[str, str, int]] = {}
for _canonical, _aliases, _kind, _weight in ENTITY_DEFS:
    for _alias in _aliases:
        if re.fullmatch(r"[\u3400-\u9fff]+", _alias):
            ZH_ENTITY_INDEX[_alias] = (_canonical, _kind, _weight)
        else:
            EN_ENTITY_INDEX[_alias.lower()] = (_canonical, _kind, _weight)
EN_ENTITY_RE = re.compile(
    r"(?<![\w])(?:" + "|".join(re.escape(a) for a in sorted(EN_ENTITY_INDEX, key=len, reverse=True)) + r")(?![\w])",
    re.I,
)


def extract_entities(*values: str, limit: int = 12) -> List[Dict[str, Any]]:
    text = " ".join(v for v in values if v)
    if not text:
        return []
    found: Dict[str, Dict[str, Any]] = {}
    for match in EN_ENTITY_RE.finditer(text):
        alias = match.group(0).lower()
        canonical, kind, weight = EN_ENTITY_INDEX.get(alias, ("", "", 0))
        if canonical and canonical not in found:
            found[canonical] = {"name": canonical, "kind": kind, "weight": weight}
    for alias, (canonical, kind, weight) in ZH_ENTITY_INDEX.items():
        if alias in text and canonical not in found:
            found[canonical] = {"name": canonical, "kind": kind, "weight": weight}
    ordered = sorted(found.values(), key=lambda x: (-x["weight"], x["name"]))
    return ordered[:limit]


def entity_names(entities: Iterable[Dict[str, Any]]) -> List[str]:
    return [e["name"] for e in entities]


# ---------------------------------------------------------------------------
# Domain rules
# ---------------------------------------------------------------------------
SUBDOMAIN_KEYWORDS: Dict[str, List[Tuple[str, int]]] = {
    "ai": [
        ("人工智能", 5), ("AI", 4), ("大模型", 5), ("语言模型", 5), ("生成式", 4),
        ("智能体", 4), ("agent", 3), ("OpenAI", 4), ("ChatGPT", 4), ("Claude", 4),
        ("Gemini", 4), ("DeepSeek", 5), ("Anthropic", 4), ("训练", 2), ("推理", 2),
        ("机器学习", 4), ("神经网络", 4), ("算法", 2), ("多模态", 4), ("AGI", 5),
        ("机器人", 2), ("具身智能", 4), ("算力", 2),
    ],
    "gadgets": [
        ("手机", 4), ("iPhone", 5), ("华为", 2), ("小米", 3), ("汽车", 3), ("电动车", 4),
        ("特斯拉", 3), ("耳机", 4), ("眼镜", 3), ("相机", 4), ("评测", 3), ("上手", 3),
        ("折叠屏", 5), ("平板", 4), ("手表", 4), ("智能家居", 4), ("硬件", 2),
        ("VR", 3), ("AR", 3), ("头显", 5), ("无人机", 4),
    ],
    "chips": [
        ("芯片", 6), ("半导体", 6), ("台积电", 5), ("英伟达", 4), ("Nvidia", 4),
        ("AMD", 4), ("英特尔", 4), ("Intel", 4), ("高通", 4), ("光刻", 6), ("晶圆", 6),
        ("HBM", 5), ("数据中心", 3), ("服务器", 3), ("GPU", 4), ("制程", 4),
        ("封装", 3), ("存储器", 3), ("算力", 2),
    ],
    "internet": [
        ("平台", 2), ("电商", 4), ("抖音", 4), ("TikTok", 4), ("微信", 4), ("社交", 4),
        ("流量", 3), ("广告", 3), ("外卖", 4), ("直播", 4), ("美团", 3), ("阿里", 2),
        ("腾讯", 2), ("字节", 3), ("小红书", 4), ("出海", 3), ("内容", 2),
        ("订阅", 2), ("创作者", 3), ("搜索", 2),
    ],
    "software": [
        ("软件", 4), ("开源", 5), ("开发者", 4), ("API", 3), ("操作系统", 5),
        ("Windows", 4), ("Linux", 5), ("浏览器", 4), ("应用", 2), ("SaaS", 4),
        ("编程", 4), ("GitHub", 4), ("工具", 2), ("效率", 3), ("代码", 3),
        ("数据库", 4), ("安全漏洞", 4), ("插件", 3),
    ],
    "science": [
        ("科学", 4), ("研究", 3), ("论文", 4), ("航天", 5), ("火箭", 5), ("卫星", 4),
        ("生物", 4), ("医疗", 3), ("基因", 4), ("物理", 4), ("材料", 3), ("气候", 4),
        ("考古", 4), ("太空", 4), ("疫苗", 3), ("药物", 3), ("实验", 2),
    ],
    "macro": [
        ("经济", 4), ("GDP", 5), ("通胀", 5), ("CPI", 5), ("利率", 5), ("降息", 5),
        ("加息", 5), ("美联储", 4), ("央行", 4), ("就业", 4), ("失业", 4), ("汇率", 4),
        ("国债", 4), ("财政", 4), ("关税", 4), ("衰退", 4), ("PMI", 5), ("经济增长", 4),
    ],
    "companies": [
        ("财报", 6), ("营收", 5), ("利润", 5), ("业绩", 5), ("股价", 4), ("市值", 5),
        ("裁员", 5), ("CEO", 4), ("收购", 5), ("合并", 4), ("战略", 2), ("上市", 3),
        ("IPO", 4), ("董事会", 4), ("高管", 3), ("重组", 4), ("破产", 5),
    ],
    "markets": [
        ("股市", 5), ("美股", 5), ("A股", 5), ("港股", 5), ("债券", 5), ("原油", 4),
        ("黄金", 4), ("比特币", 4), ("基金", 3), ("投资", 2), ("标普", 5), ("纳斯达克", 5),
        ("道指", 5), ("期货", 4), ("收益率", 4), ("资产", 3), ("避险", 4), ("牛市", 5),
        ("熊市", 5),
    ],
    "startups": [
        ("融资", 6), ("天使轮", 6), ("A轮", 6), ("B轮", 6), ("估值", 5), ("创业", 5),
        ("独角兽", 5), ("VC", 4), ("风投", 5), ("并购", 4), ("退出", 3), ("IPO", 3),
        ("孵化", 3), ("种子轮", 6), ("投资人", 4), ("创投", 5),
    ],
    "consumer": [
        ("消费", 4), ("零售", 5), ("品牌", 4), ("电商", 3), ("双十一", 5), ("直播带货", 5),
        ("餐饮", 4), ("旅游", 3), ("奢侈品", 4), ("价格", 2), ("销量", 4), ("门店", 4),
        ("会员", 3), ("订阅", 2), ("用户", 2),
    ],
    "tech-policy": [
        ("监管", 5), ("反垄断", 6), ("数据安全", 6), ("隐私", 5), ("AI法案", 6),
        ("合规", 4), ("处罚", 4), ("立法", 5), ("版权", 4), ("内容审核", 5),
        ("算法治理", 6), ("网络安全", 5), ("禁令", 4), ("调查", 3),
    ],
    "world-politics": [
        ("政治", 5), ("政府", 3), ("总统", 5), ("首相", 5), ("议会", 5), ("外交", 5),
        ("白宫", 5), ("克里姆林宫", 5), ("欧盟", 4), ("联合国", 4), ("北约", 5),
        ("国务院", 4), ("领导人", 4), ("峰会", 3), ("双边", 3), ("制裁", 4),
        ("politics", 4), ("president", 4), ("prime minister", 4), ("parliament", 4),
        ("diplomacy", 4), ("white house", 4), ("kremlin", 4), ("united nations", 4),
        ("nato", 4), ("sanctions", 4),
    ],
    "unrest": [
        ("暴乱", 8), ("骚乱", 8), ("抗议", 7), ("示威", 7), ("游行", 6), ("罢工", 6),
        ("动乱", 8), ("宵禁", 7), ("紧急状态", 6), ("镇压", 7), ("政变", 8),
        ("枪击", 6), ("爆炸", 5), ("伤亡", 4), ("人群", 3), ("警察", 3),
        ("riot", 7), ("protest", 7), ("demonstration", 6), ("unrest", 7),
        ("uprising", 7), ("curfew", 6), ("martial law", 7), ("shooting", 5),
        ("blast", 4), ("crackdown", 6), ("strike", 4),
    ],
    "conflict": [
        ("战争", 7), ("冲突", 6), ("空袭", 7), ("导弹", 6), ("军队", 5), ("停火", 6),
        ("袭击", 6), ("恐怖", 6), ("边境", 5), ("军事", 5), ("无人机", 4),
        ("war", 6), ("conflict", 5), ("airstrike", 6), ("missile", 5), ("troops", 5),
        ("ceasefire", 6), ("attack", 5), ("terror", 5), ("military", 4),
        ("border", 4), ("drone", 4),
    ],
    "elections": [
        ("选举", 7), ("投票", 6), ("大选", 7), ("竞选", 6), ("候选人", 6),
        ("执政", 5), ("反对党", 5), ("公投", 7), ("议会席位", 5),
        ("election", 6), ("vote", 5), ("campaign", 5), ("candidate", 5),
        ("referendum", 6), ("opposition", 4), ("coalition", 4),
    ],
    "humanitarian": [
        ("难民", 7), ("饥荒", 7), ("地震", 6), ("洪水", 6), ("飓风", 6),
        ("山火", 6), ("灾害", 6), ("人道", 7), ("救援", 5), ("疫情", 4),
        ("公共卫生", 5), ("伤亡", 4),
        ("refugee", 6), ("famine", 6), ("earthquake", 5), ("flood", 5),
        ("wildfire", 5), ("disaster", 5), ("humanitarian", 6), ("outbreak", 4),
    ],
    "fin-reg": [
        ("证监会", 5), ("SEC", 5), ("金融监管", 6), ("银行", 3), ("保险", 3),
        ("支付", 3), ("反洗钱", 6), ("稳定币", 5), ("加密监管", 6), ("牌照", 4),
        ("处罚", 4), ("调查", 3), ("央行", 3), ("货币政策", 4),
    ],
    "supply-chain": [
        ("供应链", 6), ("出口", 4), ("进口", 4), ("制造", 3), ("工厂", 4), ("关税", 5),
        ("贸易", 4), ("稀土", 6), ("港口", 4), ("航运", 5), ("产能", 3), ("订单", 3),
    ],
    "energy": [
        ("能源", 5), ("石油", 5), ("天然气", 5), ("电力", 4), ("核电", 5), ("光伏", 5),
        ("风电", 5), ("锂", 4), ("电池", 3), ("矿产", 5), ("OPEC", 5), ("油价", 5),
        ("电网", 4), ("储能", 5),
    ],
    "geopolitics": [
        ("地缘", 5), ("冲突", 5), ("战争", 5), ("选举", 5), ("制裁", 5), ("外交", 4),
        ("北约", 5), ("中东", 4), ("俄乌", 5), ("台海", 5), ("白宫", 4), ("国会", 4),
    ],
}

TAG_RULES: List[Tuple[str, List[str]]] = [
    ("AI", ["AI", "人工智能", "大模型", "生成式", "OpenAI", "ChatGPT", "Claude", "DeepSeek", "智能体"]),
    ("芯片", ["芯片", "半导体", "台积电", "英伟达", "Nvidia", "光刻", "晶圆", "HBM", "GPU"]),
    ("财报", ["财报", "营收", "利润", "业绩", "earnings", "revenue", "profit"]),
    ("融资", ["融资", "估值", "A轮", "B轮", "种子轮", "funding", "raises", "valuation"]),
    ("监管", ["监管", "反垄断", "合规", "处罚", "立法", "regulation", "antitrust", "probe"]),
    ("裁员", ["裁员", "layoff", "job cuts", "重组", "失业"]),
    ("价格战", ["价格战", "降价", "补贴", "免费", "price war", "cuts prices"]),
    ("开源", ["开源", "open source", "GitHub", "Llama", "Qwen"]),
    ("机器人", ["机器人", "人形机器人", "具身智能", "robot", "humanoid"]),
    ("自动驾驶", ["自动驾驶", "无人驾驶", "Robotaxi", "autonomous driving"]),
    ("稳定币", ["稳定币", "stablecoin", "USDC", "USDT"]),
    ("加密", ["比特币", "以太坊", "加密货币", "Bitcoin", "Ethereum", "crypto"]),
    ("降息", ["降息", "rate cut", "cut rates", "宽松"]),
    ("加息", ["加息", "rate hike", "tightening"]),
    ("关税", ["关税", "tariff", "贸易战", "trade war"]),
    ("能源", ["能源", "石油", "天然气", "电力", "光伏", "风电", "核电", "OPEC"]),
    ("出海", ["出海", "海外市场", "全球化", "export", "overseas"]),
    ("并购", ["并购", "收购", "合并", "acquisition", "merger", "takeover"]),
    ("IPO", ["IPO", "上市", "招股", "public offering"]),
    ("安全", ["安全", "漏洞", "泄露", "攻击", "breach", "hack", "vulnerability"]),
    ("隐私", ["隐私", "数据安全", "privacy", "data protection"]),
    ("航天", ["航天", "火箭", "卫星", "space", "rocket", "satellite"]),
    ("生物科技", ["生物", "基因", "药物", "医疗", "biotech", "gene", "drug"]),
    ("消费", ["消费", "零售", "品牌", "电商", "consumer", "retail"]),
    ("宏观", ["GDP", "通胀", "CPI", "利率", "就业", "美联储", "央行", "inflation", "rate"]),
    ("供应链", ["供应链", "出口", "进口", "制造", "稀土", "supply chain", "export"]),
    ("地缘", ["地缘", "制裁", "冲突", "战争", "选举", "sanction", "conflict", "war"]),
    ("政治", ["政治", "政府", "总统", "首相", "议会", "外交", "白宫", "politics", "president", "parliament"]),
    ("社会动荡", ["暴乱", "骚乱", "抗议", "示威", "游行", "罢工", "宵禁", "riot", "protest", "unrest", "uprising"]),
    ("冲突", ["战争", "空袭", "导弹", "袭击", "停火", "军事", "war", "airstrike", "missile", "ceasefire"]),
    ("选举", ["选举", "投票", "大选", "竞选", "公投", "election", "vote", "referendum"]),
    ("灾害", ["地震", "洪水", "飓风", "山火", "灾害", "难民", "人道", "earthquake", "flood", "disaster", "refugee"]),
]

RISK_PATTERNS = [
    "裁员", "倒闭", "破产", "召回", "泄露", "诉讼", "起诉", "处罚", "罚款", "调查",
    "下调", "危机", "泡沫", "衰退", "暴跌", "崩盘", "亏损", "违约", "制裁", "禁令",
    "暴乱", "骚乱", "抗议", "战争", "冲突", "枪击", "袭击", "宵禁",
    "layoff", "lawsuit", "recall", "breach", "fine", "probe", "downturn", "recession",
    "plunge", "crash", "loss", "default", "sanction", "ban", "riot", "protest", "war", "shooting",
]
INVESTMENT_PATTERNS = [
    "融资", "估值", "IPO", "上市", "财报", "营收", "利润", "股价", "市值", "利率",
    "降息", "加息", "通胀", "GDP", "关税", "并购", "收购", "基金", "ETF", "债券",
    "原油", "黄金", "比特币", "美元", "汇率", "投资", "回报", "收益率", "资本",
    "funding", "valuation", "earnings", "revenue", "stock", "shares", "rate cut",
    "inflation", "tariff", "acquisition", "merger", "bond", "yield", "invest",
]
PRODUCT_PATTERNS = [
    "发布", "上线", "推出", "新品", "新功能", "更新", "开源", "模型", "工具", "应用",
    "手机", "芯片", "硬件", "眼镜", "耳机", "机器人", "自动驾驶", "操作系统",
    "launch", "release", "unveil", "new feature", "open source", "model", "device",
    "app", "tool", "chip", "robot",
]
DEEP_PATTERNS = [
    "深度", "分析", "复盘", "专访", "对话", "研究", "报告", "趋势", "拆解", "为什么",
    "如何", "背后", "逻辑", "展望", "annual report", "analysis", "interview", "deep dive",
    "report", "outlook", "explained",
]


def _contains(text: str, term: str) -> bool:
    low = text.lower()
    t = term.lower()
    # Short ASCII tokens need word boundaries: "AI" must not match "said".
    if re.fullmatch(r"[a-z0-9.&+\- ]+", t) and len(t) <= 6:
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low))
    return t in low


def _count_hits(text: str, patterns: Sequence[str]) -> int:
    return sum(1 for p in patterns if _contains(text, p))


def classify_domain(title: str, summary: str, source_id: str) -> Tuple[str, str, List[str]]:
    source = SOURCE_MAP.get(source_id, {})
    text = f"{title}\n{title}\n{summary}"  # title is weighted 2x
    scores: Dict[str, float] = {sub: 0.0 for sub in SUBDOMAIN_KEYWORDS}
    for sub, keywords in SUBDOMAIN_KEYWORDS.items():
        for word, weight in keywords:
            if _contains(text, word):
                scores[sub] += weight
    default_sub = source.get("subdomain", "internet")
    # Editorial desks have a strong prior.  A business desk should not become
    # a tech feed merely because every story now mentions AI.
    desk_bias = {
        "36kr": 6.0, "chinanews_finance": 5.0, "cnbc": 5.0, "marketwatch": 5.0,
        "fed": 8.0, "sec": 8.0, "ithome": 3.0, "ifanr": 3.0, "verge": 3.0,
        "tmtpost": 2.0, "leiphone": 3.0, "qbitai": 4.0, "sspai": 3.0,
        "france24": 5.0, "npr_world": 5.0, "un_news": 6.0, "anadolu_world": 5.0,
    }.get(source.get("id", ""), 2.0)
    scores[default_sub] = scores.get(default_sub, 0) + desk_bias
    best_sub = max(scores, key=lambda k: scores[k]) if scores else default_sub
    if scores.get(best_sub, 0) <= 2.0:
        best_sub = default_sub
    parent = SUBDOMAIN_MAP.get(best_sub, {}).get("parent", source.get("domain", "tech"))

    # Political / social events are first-class content.  They must not be
    # swallowed by the policy or world desks when the story is a riot, war,
    # election or disaster.
    society_score = max(
        scores.get("world-politics", 0), scores.get("unrest", 0),
        scores.get("conflict", 0), scores.get("elections", 0),
        scores.get("humanitarian", 0),
    )
    society_hit = society_score >= 9
    if society_hit:
        parent = "society"
        best_sub = max(
            ("world-politics", "unrest", "conflict", "elections", "humanitarian"),
            key=lambda k: scores.get(k, 0),
        )

    # Policy / world overrides only when the signal is strong; otherwise keep
    # the editorial desk's default so the feed does not drift.
    policy_score = scores.get("tech-policy", 0) + scores.get("fin-reg", 0)
    if not society_hit and policy_score >= 10 and parent not in ("policy",):
        parent = "policy"
        best_sub = "tech-policy" if scores.get("tech-policy", 0) >= scores.get("fin-reg", 0) else "fin-reg"
    world_score = max(scores.get("supply-chain", 0), scores.get("energy", 0), scores.get("geopolitics", 0))
    if not society_hit and world_score >= 11 and parent not in ("world",):
        parent = "world"
        best_sub = max(("supply-chain", "energy", "geopolitics"), key=lambda k: scores.get(k, 0))

    tags = []
    for tag, patterns in TAG_RULES:
        if any(_contains(text, p) for p in patterns):
            tags.append(tag)
    return parent, best_sub, tags[:6]


def content_type(title: str, source_id: str) -> str:
    source = SOURCE_MAP.get(source_id, {})
    low = title.lower()
    if source.get("tier") == "official":
        return "official"
    if any(p in title for p in ("快讯", "突发", "刚刚", "breaking", "just in")):
        return "breaking"
    if any(p in low for p in ("深度", "分析", "复盘", "专访", "对话", "研究", "报告", "趋势",
                              "拆解", "为什么", "如何", "背后", "逻辑", "展望", "analysis",
                              "interview", "deep dive", "report", "outlook", "explained")):
        return "analysis"
    if any(p in title for p in ("评论", "观点", "专栏", "社论", "opinion", "editorial")):
        return "opinion"
    return "news"


def auto_categories(article: Dict[str, Any]) -> List[str]:
    title = article.get("title", "")
    summary = article.get("summary", "")
    content = article.get("content", "") or ""
    text = f"{title} {summary} {content[:1200]}"
    tags = article.get("tags") or []
    domain = article.get("domain", "")
    score = int(article.get("credibility_score") or 50)
    cluster_size = int(article.get("cluster_size") or 1)
    ctype = article.get("content_type", "news")
    selected: Set[str] = set()

    if score < 58:
        selected.add("verify")
    if score >= 78 and (len(content) >= 700 or ctype in ("analysis", "official")):
        selected.add("deep")
    if domain == "money" or _count_hits(text, INVESTMENT_PATTERNS) >= 2:
        if _count_hits(text, INVESTMENT_PATTERNS) >= 1:
            selected.add("investment")
    if domain == "tech" and _count_hits(text, PRODUCT_PATTERNS) >= 1:
        selected.add("product")
    if _count_hits(text, RISK_PATTERNS) >= 1:
        selected.add("risk")
    if _count_hits(text, DEEP_PATTERNS) >= 1 and score >= 58:
        selected.add("deep")
    if not selected:
        selected.add("watch")
    order = {c["id"]: i for i, c in enumerate(FAVORITE_CATEGORIES)}
    return sorted(selected, key=lambda c: order.get(c, 99))


def key_facts(title: str, summary: str, content: str, entities: Sequence[Dict[str, Any]], limit: int = 3) -> List[str]:
    """Pick short, source-grounded sentences that carry numbers or named actors."""
    text = clean_text(content or summary or "")
    if not text:
        return []
    sentences = re.split(r"(?<=[。！？.!?])\s+|\n+", text)
    scored: List[Tuple[float, str]] = []
    names = {e["name"] for e in entities}
    for sentence in sentences:
        s = sentence.strip()
        if len(s) < 16 or len(s) > 220:
            continue
        score = 0.0
        if extract_numbers(s):
            score += 3
        if any(n.lower() in s.lower() for n in names):
            score += 2
        if any(p in s for p in ("表示", "宣布", "公告", "数据显示", "according to", "said", "announced")):
            score += 1
        if score >= 2:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    out: List[str] = []
    for _, sentence in scored:
        if sentence not in out:
            out.append(sentence)
        if len(out) >= limit:
            break
    return out


def domain_label(domain: str, subdomain: str) -> str:
    parent = DOMAIN_MAP.get(domain, {})
    child = SUBDOMAIN_MAP.get(subdomain, {})
    if child:
        return f"{parent.get('name', domain)} · {child.get('name', subdomain)}"
    return parent.get("name", domain)
