/* ==========================================================================
   明镜 NewsLens — front-end controller (vanilla JS, no build step)
   ========================================================================== */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const API_BASE = "";
  const DAY = 86400000;

  const state = {
    boot: null,
    status: null,
    digest: null,
    view: { type: "all", domain: "", subdomain: "", category: "" },
    region: { scope: "", country: "" },
    filter: "all",
    sort: "latest",
    q: "",
    page: 1,
    total: 0,
    items: [],
    hasMore: false,
    loading: false,
    selectedId: null,
    detail: null,
    detailLoading: false,
    commentsExpanded: false,
    openDomains: new Set(["tech", "money"]),
    sidebarOpen: false,
    modalOpen: false,
    pollTimer: null,
    discussionTimer: null,
    autoDiscussionTried: new Set(),
    wasRefreshing: false,
    feedReloadedForRun: false,
    bootTimer: null,
    bilingual: localStorage.getItem("newslens.bilingual") !== "0",
    theme: "dark",
    translationPending: new Set(),
    translationTried: new Set(),
    translationChain: Promise.resolve(),
  };

  // ---------------------------------------------------------------------
  // tiny helpers
  // ---------------------------------------------------------------------
  const esc = (value) => String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  const icon = (name, cls = "") =>
    `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;

  const safeUrl = (url) => {
    const value = String(url || "");
    return /^https?:\/\//i.test(value) ? value : "";
  };

  const parseDate = (value) => {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  };

  const pad = (n) => String(n).padStart(2, "0");

  const formatClock = (value) => {
    const date = parseDate(value);
    if (!date) return "—";
    return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  };

  const formatDate = (value) => {
    const date = parseDate(value);
    if (!date) return "—";
    return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日`;
  };

  const formatShort = (value) => {
    const date = parseDate(value);
    if (!date) return "—";
    return `${date.getMonth() + 1}月${date.getDate()}日 ${formatClock(value)}`;
  };

  const relativeTime = (value) => {
    const date = parseDate(value);
    if (!date) return "时间未知";
    const diff = Date.now() - date.getTime();
    if (diff < 0) {
      const ahead = Math.abs(diff);
      if (ahead < 3600000) return `${Math.max(1, Math.round(ahead / 60000))} 分钟后`;
      return formatShort(value);
    }
    if (diff < 60_000) return "刚刚";
    if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
    if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
    if (diff < 7 * 86_400_000) return `${Math.floor(diff / 86_400_000)} 天前`;
    return formatShort(value);
  };

  const dayKey = (value) => {
    const date = parseDate(value);
    if (!date) return "unknown";
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  };

  const dayLabel = (value) => {
    const date = parseDate(value);
    if (!date) return "更早";
    const today = new Date();
    const todayKey = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;
    const yesterday = new Date(today.getTime() - DAY);
    const yKey = `${yesterday.getFullYear()}-${pad(yesterday.getMonth() + 1)}-${pad(yesterday.getDate())}`;
    const key = dayKey(value);
    if (key === todayKey) return "今天";
    if (key === yKey) return "昨天";
    return `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
  };

  const typeLabel = (type) => ({
    breaking: "快讯", analysis: "深度", opinion: "观点",
    official: "官方", community: "社区", news: "",
  }[type] || "");

  const scoreColor = (item) => {
    const cred = item.credibility || {};
    if (cred.color) return cred.color;
    const score = Number(cred.score ?? item.credibility_score ?? 50);
    if (score >= 80) return "#6ee7b7";
    if (score >= 58) return "#7dd3c7";
    if (score >= 40) return "#f0b35b";
    return "#ff7a7a";
  };

  const scoreLabel = (item) => (item.credibility && item.credibility.label)
    || item.credibility_label || "待核实";

  const sourceMark = (item) => {
    const short = item.source_short || (item.source_name || "?").slice(0, 2);
    return `<span class="source-mark" style="--c:${esc(item.source_color || "#8b96a5")}">${esc(short)}</span>`;
  };

  const regionBadge = (item) => {
    const country = item.country || "全球";
    const scope = item.scope || "international";
    const label = item.scope_label || (scope === "domestic" ? "国内" : "国外");
    return `<span class="region-badge ${scope === "domestic" ? "domestic" : "international"}"><i></i>${esc(country)} · ${esc(label)}</span>`;
  };

  const isForeign = (item) => item && item.scope === "international" && item.lang !== "zh";
  const translationOf = (item) => (item && item.translation && item.translation.title_zh ? item.translation : null);
  const translationError = (item) => (item && item.translation && item.translation.error ? item.translation.error : "");

  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(API_BASE + path, {
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options,
      });
    } catch (error) {
      throw new Error("无法连接本地服务。请确认右下角托盘里的「明镜」还在；如果不在，重新双击桌面「明镜」图标。");
    }
    let data = null;
    try { data = await response.json(); } catch (_) { data = null; }
    if (!response.ok) {
      const message = data && data.error ? data.error : `请求失败 (${response.status})`;
      throw new Error(message);
    }
    return data;
  }

  function toast(message, type = "success") {
    const stack = $("#toastStack");
    const node = document.createElement("div");
    node.className = `toast ${type === "error" ? "is-error" : ""}`;
    node.innerHTML = `${icon(type === "error" ? "alert" : "check")}<span>${esc(message)}</span>`;
    stack.appendChild(node);
    setTimeout(() => {
      node.classList.add("is-out");
      setTimeout(() => node.remove(), 260);
    }, 3200);
  }

  // ---------------------------------------------------------------------
  // boot
  // ---------------------------------------------------------------------
  function applyTheme(theme, persist = true) {
    const next = theme === "light" ? "light" : "dark";
    state.theme = next;
    document.documentElement.dataset.theme = next;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "light" ? "#f5f6f8" : "#0a0c0f");
    const button = $("#themeBtn");
    if (button) {
      button.innerHTML = icon(next === "light" ? "sun" : "moon");
      button.title = next === "light" ? "切换到黑夜模式" : "切换到白天模式";
      button.setAttribute("aria-label", button.title);
    }
    if (persist) {
      try { localStorage.setItem("newslens.theme", next); } catch (_) {}
    }
  }

  async function init() {
    renderToday();
    bindGlobalEvents();
    const initialTheme = document.documentElement.dataset.theme
      || (() => { try { return localStorage.getItem("newslens.theme"); } catch (_) { return null; } })()
      || "dark";
    applyTheme(initialTheme, false);
    $("#bilingualToggle").classList.toggle("is-on", state.bilingual);
    try {
      const boot = await api("/api/bootstrap");
      state.boot = boot;
      state.status = boot.status;
      state.openDomains = new Set(["tech", "money"]);
      if (boot.domains.length) {
        const active = boot.domains.find((d) => d.id === "tech");
        if (active) state.openDomains.add(active.id);
      }
      renderSidebar();
      renderStats();
      renderPageHead();
      await loadFeed(true);
      loadDigest();
      startPolling();
      const hash = location.hash || "";
      if (hash.startsWith("#article=")) {
        openDetail(hash.slice("#article=".length));
      }
    } catch (error) {
      renderFatal(error);
    }
  }

  function renderToday() {
    const now = new Date();
    const weekdays = ["星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六"];
    $("#todayDate").textContent = `${now.getFullYear()}.${pad(now.getMonth() + 1)}.${pad(now.getDate())}`;
    $("#todayWeekday").textContent = weekdays[now.getDay()];
  }

  function renderFatal(error) {
    $("#feed").innerHTML = `
      <div class="feed-empty">
        <div class="empty-icon">${icon("alert")}</div>
        <h3>无法连接到本地服务</h3>
        <p>${esc(error.message || "请确认服务仍在运行，然后刷新页面。")}</p>
      </div>`;
    $("#resultCount").textContent = "离线";
    toast("本地服务连接失败", "error");
  }

  // ---------------------------------------------------------------------
  // sidebar
  // ---------------------------------------------------------------------
  function renderSidebar() {
    if (!state.boot) return;
    const counts = state.boot.counts || { total: 0, domains: {}, subdomains: {} };
    $("#countAll").textContent = counts.total || 0;
    $$("#primaryNav .nav-item").forEach((node) => {
      node.classList.toggle("is-active", state.view.type === node.dataset.view);
    });

    const tree = $("#domainTree");
    tree.innerHTML = state.boot.domains.map((domain) => {
      const open = state.openDomains.has(domain.id);
      const active = state.view.domain === domain.id && !state.view.subdomain;
      const children = domain.children.map((child) => {
        const childActive = state.view.subdomain === child.id;
        return `<button class="domain-child ${childActive ? "is-active" : ""}" data-subdomain="${esc(child.id)}">
          <span>${esc(child.name)}</span>
          <span class="child-count">${child.count || 0}</span>
        </button>`;
      }).join("");
      return `<div class="domain-group ${open ? "is-open" : ""}" data-domain-group="${esc(domain.id)}">
        <button class="domain-parent ${active ? "is-active" : ""}" data-domain="${esc(domain.id)}">
          <span class="domain-chevron">${icon("chevron")}</span>
          <span class="domain-icon" style="--domain-color:${esc(domain.color)}">${icon(domain.icon)}</span>
          <span class="domain-name">${esc(domain.name)}</span>
          <span class="domain-count">${domain.count || 0}</span>
        </button>
        <div class="domain-children"><div class="domain-children-inner">${children}</div></div>
      </div>`;
    }).join("");

    const favorites = $("#favoriteNav");
    const favCounts = state.boot.favorite_categories || [];
    favorites.innerHTML = `
      <button class="favorite-item ${state.view.type === "favorites" && !state.view.category ? "is-active" : ""}" data-favorite-cat="">
        <span class="favorite-icon" style="--cat-color:#f0b35b">${icon("star-fill")}</span>
        <span class="favorite-name">全部收藏</span>
        <span class="favorite-count">${(state.boot.stats && state.boot.stats.favorites) || 0}</span>
      </button>` + favCounts.map((cat) => `
        <button class="favorite-item ${state.view.type === "favorites" && state.view.category === cat.id ? "is-active" : ""}" data-favorite-cat="${esc(cat.id)}">
          <span class="favorite-icon" style="--cat-color:${esc(cat.color)}">${icon(cat.icon)}</span>
          <span class="favorite-name">${esc(cat.name)}</span>
          <span class="favorite-count">${cat.count || 0}</span>
        </button>`).join("");

    renderRegionNav();
    renderScheduler();
  }

  function renderRegionNav() {
    const mount = $("#regionNav");
    if (!mount) return;
    const regions = state.boot?.regions || { scopes: {}, countries: [] };
    const scopes = regions.scopes || {};
    const domestic = Number(scopes.domestic || 0);
    const international = Number(scopes.international || 0);
    const total = domestic + international;
    const countries = (regions.countries || []).filter((c) => c.name && c.name !== "未知");
    const activeScope = state.region.scope;
    const activeCountry = state.region.country;
    const scopeButton = (scope, label, count, cls) => `
      <button class="region-item ${activeScope === scope && !activeCountry ? "is-active" : ""}" data-scope="${scope}">
        <span class="region-mark ${cls}"></span>
        <span class="region-name">${label}</span>
        <span class="region-count">${count}</span>
      </button>`;
    mount.innerHTML = `
      <button class="region-item ${!activeScope && !activeCountry ? "is-active" : ""}" data-scope="">
        <span class="region-mark"></span><span class="region-name">全部地域</span><span class="region-count">${total}</span>
      </button>
      ${scopeButton("domestic", "国内", domestic, "domestic")}
      ${scopeButton("international", "国外", international, "international")}
      <div class="country-chips">${countries.slice(0, 10).map((c) => `
        <button class="country-chip ${activeCountry === c.name ? "is-active" : ""}" data-country="${esc(c.name)}">${esc(c.name)}<b>${c.count}</b></button>
      `).join("")}</div>`;
  }

  function renderStats() {
    if (!state.boot) return;
    const stats = state.boot.stats || {};
    const cards = [
      { value: stats.today || 0, label: "今日新增", icon: "bolt", color: "#f0b35b" },
      { value: stats.high || 0, label: "高可信", icon: "shield", color: "#6ee7b7" },
      { value: stats.verify || 0, label: "待核实", icon: "alert", color: "#ff7a7a" },
      { value: stats.discussed || 0, label: "有公开讨论", icon: "comment", color: "#9db7ff" },
    ];
    $("#statsGrid").innerHTML = cards.map((card) => `
      <div class="stat-card" style="--stat-color:${card.color}">
        <div class="stat-icon">${icon(card.icon)}</div>
        <div class="stat-copy">
          <div class="stat-value">${card.value}<small>条</small></div>
          <div class="stat-label">${card.label}</div>
        </div>
      </div>`).join("");
  }

  function renderScheduler() {
    if (!state.status) return;
    const status = state.status;
    const refreshing = status.refreshing;
    const dot = $("#liveDot");
    const label = $("#schedulerLabel");
    const time = $("#schedulerTime");
    dot.classList.toggle("is-live", !refreshing);
    dot.classList.toggle("is-busy", refreshing);
    if (refreshing) {
      const phase = (status.progress && status.progress.phase) || "fetching";
      const text = { fetching: "正在抓取信源", clustering: "正在交叉核验", enriching: "正在分析讨论", idle: "正在收尾" }[phase] || "正在更新";
      label.textContent = text;
      time.textContent = (status.progress && status.progress.message) || "请稍候…";
    } else {
      label.textContent = "下次自动更新";
      time.textContent = nextRunLabel(status.next_run);
    }
    const refreshButtons = [$("#refreshBtn"), $("#refreshPrimary"), $("#sidebarRefresh")];
    refreshButtons.forEach((button) => {
      if (!button) return;
      button.disabled = !!refreshing;
      button.classList.toggle("is-spinning", !!refreshing);
    });
    $("#topProgress").classList.toggle("is-active", !!refreshing);
    $("#refreshPrimary span").textContent = refreshing ? "更新中…" : "更新情报";
  }

  function nextRunLabel(value) {
    const date = parseDate(value);
    if (!date) return "—";
    const now = new Date();
    const sameDay = date.toDateString() === now.toDateString();
    const tomorrow = new Date(now.getTime() + DAY);
    const isTomorrow = date.toDateString() === tomorrow.toDateString();
    const day = sameDay ? "今天" : isTomorrow ? "明天" : `${date.getMonth() + 1}月${date.getDate()}日`;
    return `${day} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  // ---------------------------------------------------------------------
  // page head / digest
  // ---------------------------------------------------------------------
  function currentMeta() {
    const regionSuffix = state.region.country
      ? ` · ${state.region.country}`
      : state.region.scope === "domestic"
        ? " · 国内"
        : state.region.scope === "international"
          ? " · 国外"
          : "";
    if (state.q) {
      return { eyebrow: "SEARCH / 全库检索", title: `“${state.q}”${regionSuffix}`, desc: "在当前范围中检索标题、摘要、正文与标签。" };
    }
    if (state.view.type === "digest") {
      return { eyebrow: "DAILY BRIEF / 今日精选", title: `今日精选${regionSuffix}`, desc: "从今天的全部信号中，按可信度、交叉印证与讨论热度挑出的优先阅读项。" };
    }
    if (state.view.type === "favorites") {
      const cat = (state.boot?.favorite_categories || []).find((c) => c.id === state.view.category);
      return {
        eyebrow: "LIBRARY / AUTO-SORTED",
        title: `${cat ? cat.name : "全部收藏"}${regionSuffix}`,
        desc: cat ? cat.desc : "收藏后自动归入行动分类。只保留最近 30 天，过期自动清理。",
      };
    }
    if (state.view.subdomain) {
      const domain = (state.boot?.domains || []).find((d) => d.id === state.view.domain);
      const child = domain?.children.find((c) => c.id === state.view.subdomain);
      return {
        eyebrow: `${(domain?.en || "SIGNAL")} / ${(child?.name || "").toUpperCase()}`,
        title: `${child?.name || "领域"}${regionSuffix}`,
        desc: child?.desc || domain?.desc || "",
      };
    }
    if (state.view.domain) {
      const domain = (state.boot?.domains || []).find((d) => d.id === state.view.domain);
      return {
        eyebrow: `DOMAIN / ${(domain?.en || "").toUpperCase()}`,
        title: `${domain?.name || "领域"}${regionSuffix}`,
        desc: domain?.desc || "",
      };
    }
    return { eyebrow: "ALL SIGNALS / 全局情报", title: `全部资讯${regionSuffix}`, desc: "把噪音留在外面。每天从主流媒体中筛出值得看的科技、商业与全球政治信号。" };
  }

  function renderPageHead() {
    const meta = currentMeta();
    $("#pageEyebrow").textContent = meta.eyebrow;
    $("#pageTitle").textContent = meta.title;
    $("#pageDesc").textContent = meta.desc;
    $("#crumbCurrent").textContent = meta.title;
    document.title = `${meta.title} · 明镜 NewsLens`;
  }

  async function loadDigest() {
    try {
      state.digest = await api("/api/digest");
      renderHero();
    } catch (_) {
      state.digest = null;
      renderHero();
    }
  }

  function renderHero() {
    const mount = $("#heroMount");
    const show = state.view.type === "all" || state.view.type === "digest";
    if (!show || state.q) { mount.innerHTML = ""; return; }
    const digest = state.digest;
    if (!digest || !digest.items || !digest.items.length) {
      mount.innerHTML = "";
      return;
    }
    const top = digest.items[0];
    const topTr = translationOf(top);
    const topSummary = state.bilingual && topTr?.summary_zh ? topTr.summary_zh : (top.excerpt || top.summary || "");
    const themes = (digest.themes || []).slice(0, 5).map((t) =>
      `<span class="hero-theme">${esc(t.name)}<b>${t.count}</b></span>`).join("");
    const score = Number(top.credibility?.score ?? top.credibility_score ?? 0);
    const color = scoreColor(top);
    mount.innerHTML = `
      <section class="hero">
        <div class="hero-main">
          <div class="hero-kicker"><span class="pulse"></span> TODAY'S SIGNAL · 今日头条</div>
          <h2><a href="#" data-open-id="${esc(top.id)}">${esc(top.title)}</a></h2>
          ${state.bilingual && topTr ? `<p class="story-title-zh" style="margin-top:6px">${esc(topTr.title_zh)}</p>` : ""}
          <p class="hero-summary">${esc(topSummary)}</p>
          <div class="hero-meta">
            <span class="source-pill">${sourceMark(top)}<span>${esc(top.source_name)}</span></span>
            ${regionBadge(top)}
            <span>·</span><span>${esc(relativeTime(top.published_at))}</span>
            <span>·</span><span style="color:${color}">${score} · ${esc(scoreLabel(top))}</span>
            ${Number(top.cluster_size || 1) > 1 ? `<span>·</span><span>${Number(top.cluster_size)} 家信源交叉</span>` : ""}
            <a href="#" class="hero-cta" data-open-id="${esc(top.id)}">进入研判 ${icon("arrow")}</a>
          </div>
        </div>
        <div class="hero-side">
          <div>
            <div class="hero-side-label">DAILY BRIEF · 今日简报</div>
            <div class="hero-themes">${themes}</div>
            <p class="hero-brief">${esc(digest.summary || "")}</p>
          </div>
          <div class="hero-numbers">
            <div class="hero-number"><b>${digest.count || 0}</b><span>24H 收录</span></div>
            <div class="hero-number"><b>${digest.high || 0}</b><span>高可信</span></div>
            <div class="hero-number"><b>${state.boot?.stats?.favorites || 0}</b><span>已收藏</span></div>
          </div>
        </div>
      </section>`;
  }

  // ---------------------------------------------------------------------
  // feed
  // ---------------------------------------------------------------------
  function feedParams(page = state.page) {
    const params = new URLSearchParams();
    if (state.view.type === "favorites") {
      params.set("filter", "saved");
      if (state.view.category) params.set("category", state.view.category);
    } else {
      if (state.view.domain) params.set("domain", state.view.domain);
      if (state.view.subdomain) params.set("subdomain", state.view.subdomain);
      if (state.filter && state.filter !== "all") params.set("filter", state.filter);
    }
    if (state.q) params.set("q", state.q);
    if (state.region.scope) params.set("scope", state.region.scope);
    if (state.region.country) params.set("country", state.region.country);
    params.set("sort", state.view.type === "digest" ? "credible" : state.sort);
    params.set("page", String(page));
    params.set("limit", "30");
    return params.toString();
  }

  async function loadFeed(reset = true) {
    if (state.loading) return;
    state.loading = true;
    const requestPage = reset ? 1 : state.page + 1;
    if (reset) {
      state.page = 1;
      state.items = [];
      state.total = 0;
      renderFeed(true);
    }
    try {
      const data = await api(`/api/articles?${feedParams(requestPage)}`);
      if (reset) state.items = data.items || [];
      else state.items = state.items.concat(data.items || []);
      state.total = data.total || 0;
      state.hasMore = !!data.has_more;
      state.page = requestPage;
      renderFeed(false);
      renderPageHead();
    } catch (error) {
      if (reset) {
        $("#feed").innerHTML = `<div class="feed-empty"><div class="empty-icon">${icon("alert")}</div><h3>读取失败</h3><p>${esc(error.message)}</p></div>`;
      }
      toast(error.message, "error");
    } finally {
      state.loading = false;
    }
  }

  function renderFeed(skeleton = false) {
    const feed = $("#feed");
    if (skeleton) {
      feed.innerHTML = Array.from({ length: 6 }).map(() => `<div class="story-skeleton"></div>`).join("");
      $("#resultCount").textContent = "加载中";
      return;
    }
    $("#resultCount").textContent = state.total ? `${state.total} 条信号` : "0 条";
    if (!state.items.length) {
      const isFav = state.view.type === "favorites";
      feed.innerHTML = `<div class="feed-empty">
        <div class="empty-icon">${icon(isFav ? "star" : "inbox")}</div>
        <h3>${isFav ? "这里还没有收藏" : "这个范围暂时没有信号"}</h3>
        <p>${isFav ? "点击资讯右上角的星标，系统会自动归入投资线索、产品灵感、风险预警等分类。" : "试试切换领域、清除筛选，或点击右上角「更新情报」抓取最新内容。"}</p>
      </div>`;
      return;
    }
    let lastDay = "";
    const rows = [];
    state.items.forEach((item, index) => {
      const key = dayKey(item.published_at);
      if (key !== lastDay) {
        lastDay = key;
        rows.push(`<div class="feed-day"><span>${esc(dayLabel(item.published_at))}</span><i></i><small>${esc(formatDate(item.published_at))}</small></div>`);
      }
      rows.push(storyCard(item, index));
    });
    if (state.hasMore) {
      rows.push(`<button class="load-more" id="loadMoreBtn">加载更多 · 剩余 ${Math.max(0, state.total - state.items.length)} 条</button>`);
    }
    feed.innerHTML = rows.join("");
    const more = $("#loadMoreBtn");
    if (more) more.addEventListener("click", () => loadFeed(false));
    setTimeout(queueTranslations, 300);
  }

  function queueTranslations() {
    if (!state.bilingual) return;
    if (state.boot?.settings?.translation_enabled === false) return;
    const limit = Number(state.boot?.settings?.auto_translate_limit || 6);
    if (limit <= 0) return;
    const candidates = state.items
      .filter((item) => isForeign(item) && !translationOf(item) && !state.translationPending.has(item.id))
      .slice(0, limit);
    candidates.forEach((item) => translateArticle(item.id, true));
  }

  function translateArticle(id, quiet = false, force = false, priority = false) {
    if (priority) {
      return translateNow(id, quiet, force).catch(() => {});
    }
    state.translationChain = state.translationChain
      .then(() => translateNow(id, quiet, force))
      .catch(() => {});
    return state.translationChain;
  }

  async function translateNow(id, quiet = false, force = false) {
    const item = state.items.find((x) => x.id === id)
      || (state.detail?.article?.id === id ? state.detail.article : null);
    if (!item || !isForeign(item)) return;
    if (translationOf(item) && !force) return;
    if (state.translationPending.has(id)) return;
    state.translationPending.add(id);
    updateTranslationButton(id, true);
    if (state.detail?.article?.id === id) renderDetail(state.detail);
    try {
      const data = await api(`/api/articles/${encodeURIComponent(id)}/translate`, {
        method: "POST",
        body: JSON.stringify({ force }),
      });
      if (data.translation && data.translation.title_zh) {
        item.translation = data.translation;
        state.translationTried.add(id);
        updateCardTranslation(id);
        if (state.digest?.items) {
          const digestItem = state.digest.items.find((x) => x.id === id);
          if (digestItem) {
            digestItem.translation = data.translation;
            renderHero();
          }
        }
        if (state.detail?.article?.id === id) {
          state.detail.article.translation = data.translation;
          renderDetail(state.detail);
        }
        if (!quiet) toast("已生成中文对照");
      }
    } catch (error) {
      item.translation = { ...(item.translation || {}), error: error.message };
      updateCardTranslation(id);
      if (state.detail?.article?.id === id) {
        state.detail.article.translation = item.translation;
        renderDetail(state.detail);
      }
      if (!quiet) toast(`翻译暂不可用：${error.message}`, "error");
    } finally {
      state.translationPending.delete(id);
      updateTranslationButton(id, false);
    }
  }

  function updateTranslationButton(id, loading) {
    const card = $(`.story[data-id="${CSS.escape(id)}"]`);
    if (!card) return;
    const button = card.querySelector("[data-translate]");
    if (!button) return;
    button.disabled = loading;
    button.innerHTML = `${icon("spark")}${loading ? "翻译中…" : "翻译"}`;
  }

  function updateCardTranslation(id) {
    const item = state.items.find((x) => x.id === id);
    const card = $(`.story[data-id="${CSS.escape(id)}"]`);
    if (!item || !card) return;
    const translation = translationOf(item);
    const showZh = state.bilingual && isForeign(item);
    let zh = card.querySelector("[data-zh-title]");
    const summary = card.querySelector("[data-summary]");
    if (showZh && translation) {
      if (!zh) {
        zh = document.createElement("p");
        zh.className = "story-title-zh";
        zh.dataset.zhTitle = "";
        const title = card.querySelector("h3");
        if (title) title.insertAdjacentElement("afterend", zh);
      }
      zh.textContent = translation.title_zh;
      if (summary) summary.textContent = translation.summary_zh || item.excerpt || item.summary || "";
      if (!card.querySelector(".translated-mark")) {
        const meta = card.querySelector(".story-meta");
        const mark = document.createElement("span");
        mark.className = "translated-mark";
        mark.textContent = "中文";
        if (meta) meta.appendChild(mark);
      }
      card.querySelector("[data-translate]")?.remove();
    } else {
      if (zh) zh.remove();
      if (summary) summary.textContent = item.excerpt || item.summary || "";
    }
  }

  function storyCard(item, index) {
    const score = Number(item.credibility?.score ?? item.credibility_score ?? 50);
    const color = scoreColor(item);
    const label = scoreLabel(item);
    const tags = (item.tags || []).slice(0, 4).map((tag, i) =>
      `<span class="tag ${i === 0 ? "is-accent" : ""}">${esc(tag)}</span>`).join("");
    const type = typeLabel(item.content_type);
    const selected = state.selectedId === item.id ? "is-selected" : "";
    const foreign = isForeign(item);
    const translation = translationOf(item);
    const showZh = state.bilingual && foreign;
    const titleZh = showZh && translation ? `<p class="story-title-zh" data-zh-title>${esc(translation.title_zh)}</p>` : "";
    const summaryText = showZh && translation?.summary_zh ? translation.summary_zh : (item.excerpt || item.summary || "");
    const needsTranslation = showZh && !translation;
    const translateButton = needsTranslation
      ? `<button class="translate-btn" data-translate="${esc(item.id)}">${icon("spark")}${state.translationPending.has(item.id) ? "翻译中…" : "翻译"}</button>`
      : "";
    const metrics = [];
    if (Number(item.cluster_size || 1) > 1) metrics.push(`<span>${icon("link")}${Number(item.cluster_size)} 家信源</span>`);
    if (Number(item.discussion_count || 0) > 0) metrics.push(`<span class="has-discussion">${icon("comment")}${Number(item.discussion_count)} 讨论</span>`);
    metrics.push(`<span class="metric-reading">${icon("clock")}${Number(item.reading_time || 1)} 分钟</span>`);
    return `<article class="story ${selected}" data-id="${esc(item.id)}" style="animation-delay:${Math.min(index, 10) * 18}ms">
      <div class="story-main">
        <div class="story-meta">
          ${sourceMark(item)}
          <span class="source-name">${esc(item.source_name)}</span>
          ${regionBadge(item)}
          ${showZh && translation ? `<span class="translated-mark">中文</span>` : ""}
          <span class="meta-dot"></span>
          <span>${esc(relativeTime(item.published_at))}</span>
          <span class="meta-dot"></span>
          <span class="domain-chip">${esc(item.domain_label || "")}</span>
          ${type ? `<span class="type-chip ${esc(item.content_type)}">${type}</span>` : ""}
        </div>
        <h3>${esc(item.title)}</h3>
        ${titleZh}
        <p class="story-summary" data-summary>${esc(summaryText)}</p>
        <div class="story-foot">
          <div class="story-tags">${tags}${translateButton}</div>
          <div class="story-metrics">${metrics.join("")}</div>
        </div>
      </div>
      <div class="story-side">
        <button class="star-btn ${item.is_favorite ? "is-active" : ""}" data-star="${esc(item.id)}" aria-label="${item.is_favorite ? "取消收藏" : "收藏"}">
          ${icon(item.is_favorite ? "star-fill" : "star")}
        </button>
        <div class="score-wrap">
          <div class="score-orb" style="--pct:${Math.max(4, Math.min(97, score))};--score-color:${color}"><b>${score}</b></div>
          <span class="score-label" style="color:${color}">${esc(label)}</span>
        </div>
      </div>
    </article>`;
  }

  // ---------------------------------------------------------------------
  // detail
  // ---------------------------------------------------------------------
  async function openDetail(id) {
    if (!id) return;
    state.selectedId = id;
    state.commentsExpanded = false;
    $$(".story").forEach((node) => node.classList.toggle("is-selected", node.dataset.id === id));
    showDetailPanel();
    const body = $("#detailBody");
    const empty = $("#detailEmpty");
    empty.hidden = true;
    body.hidden = false;
    body.innerHTML = detailSkeleton();
    state.detailLoading = true;
    try {
      const detail = await api(`/api/articles/${encodeURIComponent(id)}`);
      if (state.selectedId !== id) return;
      state.detail = detail;
      state.detailLoading = false;
      renderDetail(detail);
      api(`/api/articles/${encodeURIComponent(id)}/read`, { method: "POST", body: "{}" }).catch(() => {});
      const article = detail.article || {};
      if (state.bilingual && isForeign(article) && !translationOf(article)
          && !state.translationPending.has(id)
          && state.boot?.settings?.translation_enabled !== false
          && !state.translationTried.has(id)) {
        state.translationTried.add(id);
        translateArticle(id, true, false, true);
      }
      const analysis = detail.discussion?.analysis || {};
      if (!analysis.has_data && !detail.discussion_pending) {
        if (article.lang === "en" && state.boot?.settings?.discussion_enabled && !state.autoDiscussionTried.has(id)) {
          state.autoDiscussionTried.add(id);
          startDiscussion(id, false, true);
        }
      } else if (detail.discussion_pending) {
        pollDiscussion(id);
      }
    } catch (error) {
      state.detailLoading = false;
      body.innerHTML = `<div class="detail-scroll"><div class="feed-empty"><div class="empty-icon">${icon("alert")}</div><h3>无法读取这条资讯</h3><p>${esc(error.message)}</p></div></div>`;
    }
  }

  function showDetailPanel() {
    const panel = $("#detailPanel");
    if (window.innerWidth <= 1380) {
      panel.classList.add("is-open");
      $("#overlay").classList.add("is-visible");
    }
    panel.scrollTop = 0;
  }

  function closeDetail() {
    state.selectedId = null;
    state.detail = null;
    clearInterval(state.discussionTimer);
    $$(".story").forEach((node) => node.classList.remove("is-selected"));
    const panel = $("#detailPanel");
    panel.classList.remove("is-open");
    if (window.innerWidth > 1380) {
      $("#detailBody").hidden = true;
      $("#detailEmpty").hidden = false;
      $("#detailBody").innerHTML = "";
    } else {
      $("#overlay").classList.remove("is-visible");
    }
  }

  function detailSkeleton() {
    return `<div class="detail-skeleton">
      <div class="sk-line w40"></div><div class="sk-line w90" style="height:20px"></div>
      <div class="sk-line w70"></div><div class="sk-block"></div>
      <div class="sk-line w40"></div><div class="sk-line w90"></div><div class="sk-line w70"></div>
    </div>`;
  }

  function renderBilingualCard(article) {
    if (!state.bilingual || !isForeign(article)) return "";
    const translation = translationOf(article);
    const pending = state.translationPending.has(article.id);
    const error = translationError(article);
    const originalSummary = article.summary || truncateText(article.content || "", 520);
    const translatedBody = translation
      ? `<h3>${esc(translation.title_zh)}</h3><p>${esc(translation.summary_zh || "译文摘要暂缺，可对照左侧原文阅读。")}</p>`
      : pending
        ? `<div class="translation-state"><span class="spinner"></span><span>正在翻译标题与摘要…</span></div>`
        : `<div class="translation-state">
            <span>${error ? `翻译暂不可用：${esc(error)}` : "尚未生成中文译文。"}</span>
            <button class="action-btn" data-translate-detail="${esc(article.id)}">${icon("spark")}${error ? "重试翻译" : "生成译文"}</button>
          </div>`;
    return `<div class="detail-card bilingual-card">
      <div class="card-head">
        <div class="card-title">${icon("globe")}原文 / 中文对照</div>
        <span class="card-badge ${translation ? "is-good" : ""}">${translation ? "机器翻译" : pending ? "翻译中" : "待翻译"}</span>
      </div>
      <div class="bilingual-grid">
        <div class="bilingual-col">
          <div class="bilingual-label">ORIGINAL · ${esc(article.country || "国外")}</div>
          <h3>${esc(article.title)}</h3>
          <p>${esc(originalSummary)}</p>
        </div>
        <div class="bilingual-col is-zh">
          <div class="bilingual-label">中文译文 · MACHINE TRANSLATION</div>
          ${translatedBody}
        </div>
      </div>
      <div class="translation-note">机器翻译由 MyMemory 提供，仅辅助阅读；数字、专有名词、引语请对照左侧原文。${translation ? " 译文已缓存，不会重复请求。" : ""}</div>
      ${translation ? `<div class="discussion-actions" style="margin-top:8px"><button class="action-btn" data-translate-detail="${esc(article.id)}">${icon("refresh")}重新翻译</button></div>` : ""}
    </div>`;
  }

  function truncateText(value, limit) {
    const text = String(value || "").replace(/\s+/g, " ").trim();
    return text.length > limit ? text.slice(0, limit) + "…" : text;
  }

  function renderDetail(detail) {
    const article = detail.article || {};
    const cred = article.credibility || {};
    const score = Number(cred.score ?? article.credibility_score ?? 50);
    const color = cred.color || scoreColor(article);
    const label = cred.label || article.credibility_label || "待核实";
    const cluster = detail.cluster || [];
    const discussion = detail.discussion || {};
    const analysis = discussion.analysis || {};
    const facts = detail.facts || [];
    const categories = state.boot?.favorite_categories || [];
    const selectedCats = new Set(article.favorite_categories || []);
    const sourceCount = Number(cred.source_count || cluster.length || 1);
    const signals = (cred.signals || []).map((signal) => {
      const kind = signal.kind === "warning" ? "warning" : signal.kind === "info" ? "info" : "";
      const delta = Number(signal.delta || 0);
      return `<div class="signal">
        <span class="signal-icon ${kind}">${icon(kind === "warning" ? "alert" : kind === "info" ? "info" : "check")}</span>
        <div class="signal-main">
          <div class="signal-label">${esc(signal.label || "")}</div>
          <div class="signal-detail">${esc(signal.detail || "")}</div>
        </div>
        <span class="signal-delta ${delta < 0 ? "negative" : ""}">${delta > 0 ? "+" : ""}${delta || ""}</span>
      </div>`;
    }).join("");
    const sources = (cred.sources || []).map((source) => `
      <div class="source-row">
        ${sourceMark({ source_short: (source.name || "?").slice(0, 2), source_color: sourceColor(source.id) })}
        <span class="source-row-title">${esc(source.name || "")}</span>
        ${safeUrl(source.url) ? `<a href="${esc(safeUrl(source.url))}" target="_blank" rel="noopener noreferrer" aria-label="打开原文">${icon("external")}</a>` : ""}
      </div>`).join("");
    const factsHtml = facts.length ? `<div class="detail-card">
      <div class="card-head"><div class="card-title">${icon("bolt")}关键信息</div><span class="card-sub">EXTRACTED</span></div>
      <div class="facts-list">${facts.map((fact, i) => `<div class="fact"><span class="fact-num">0${i + 1}</span><span>${esc(fact)}</span></div>`).join("")}</div>
    </div>` : "";
    const clusterHtml = cluster.length ? `<div class="detail-card">
      <div class="card-head"><div class="card-title">${icon("link")}交叉印证</div><span class="card-badge ${cluster.length > 1 ? "is-good" : "is-warn"}">${cluster.length > 1 ? `${cluster.length} 家信源` : "单一信源"}</span></div>
      <div class="source-list">${cluster.map((member) => `
        <div class="source-row">
          ${sourceMark({ source_short: member.source_short, source_color: member.source_color })}
          <span class="source-row-title">${esc(member.source_name)} · ${esc(member.title)}</span>
          <a href="${esc(safeUrl(member.url))}" target="_blank" rel="noopener noreferrer" aria-label="打开信源">${icon("external")}</a>
        </div>`).join("")}</div>
    </div>` : "";
    const relatedHtml = (detail.related || []).length ? `<div class="detail-card">
      <div class="card-head"><div class="card-title">${icon("spark")}继续阅读</div><span class="card-sub">RELATED</span></div>
      <div class="related-list">${(detail.related || []).map((item) => `
        <div class="related-row" data-related="${esc(item.id)}">
          ${sourceMark({ source_short: (item.source_name || "?").slice(0, 2), source_color: item.source_color })}
          <div><div class="related-title">${esc(item.title)}</div><div class="related-meta">${esc(item.source_name)} · ${esc(relativeTime(item.published_at))} · ${Number(item.credibility_score || 50)} 分</div></div>
        </div>`).join("")}</div>
    </div>` : "";
    const categoryHtml = `<div class="detail-card">
      <div class="card-head"><div class="card-title">${icon("star")}自动归类</div><span class="card-sub">${article.is_favorite ? "已收藏" : "收藏后生效"}</span></div>
      <div class="category-chips">${categories.map((cat) => `
        <button class="category-chip ${selectedCats.has(cat.id) ? "is-on" : ""}" style="--cat-color:${esc(cat.color)}" data-category="${esc(cat.id)}">
          ${icon(cat.icon)}${esc(cat.name)}
        </button>`).join("")}</div>
      <p class="auto-note">${article.is_favorite ? "点击可调整分类；系统会根据标题、正文、信源与可信度自动给出初始归类。" : "点击任意分类即可收藏，并直接归入该分类。"}</p>
    </div>`;
    const discussionHtml = renderDiscussionCard(article, discussion, analysis);
    const bilingualHtml = renderBilingualCard(article);
    const original = safeUrl(article.url);
    const starLabel = article.is_favorite ? "已收藏" : "收藏";

    $("#detailBody").innerHTML = `
      <div class="detail-head">
        <div class="detail-head-label"><span class="live-dot"></span>研判台 / INTELLIGENCE</div>
        <div class="detail-head-actions">
          <button class="icon-btn" data-detail-star="${esc(article.id)}" title="${starLabel}" aria-label="${starLabel}">${icon(article.is_favorite ? "star-fill" : "star")}</button>
          ${original ? `<a class="icon-btn" href="${esc(original)}" target="_blank" rel="noopener noreferrer" title="打开原文" aria-label="打开原文">${icon("external")}</a>` : ""}
          <button class="icon-btn" id="detailClose" title="关闭" aria-label="关闭">${icon("close")}</button>
        </div>
      </div>
      <div class="detail-scroll">
        <div class="detail-source">
          ${sourceMark(article)}
          <span class="source-name">${esc(article.source_name)}</span>
          ${regionBadge(article)}
          <span class="meta-sep">·</span>
          <span>${esc(article.domain_label || "")}</span>
          <span class="meta-sep">·</span>
          <span>${esc(relativeTime(article.published_at))}</span>
          ${article.author ? `<span class="meta-sep">·</span><span>${esc(article.author)}</span>` : ""}
        </div>
        <h2 class="detail-title">${esc(article.title)}</h2>
        <p class="detail-summary">${esc(article.summary || "")}</p>
        <div class="detail-meta-row">
          <span>${esc(formatShort(article.published_at))}</span>
          <span class="meta-sep">/</span>
          <span>${Number(article.reading_time || 1)} 分钟阅读</span>
          <span class="meta-sep">/</span>
          <span>${esc(typeLabel(article.content_type) || "资讯")}</span>
        </div>
        <div class="detail-actions">
          <button class="action-btn ${article.is_favorite ? "is-saved" : ""}" data-detail-star="${esc(article.id)}">${icon(article.is_favorite ? "star-fill" : "star")}${starLabel}</button>
          ${original ? `<a class="action-btn is-primary" href="${esc(original)}" target="_blank" rel="noopener noreferrer">${icon("external")}跳转源媒体</a>` : ""}
          <button class="action-btn" id="copyLinkBtn">${icon("link")}复制链接</button>
        </div>

        ${bilingualHtml}

        <div class="detail-card">
          <div class="card-head"><div class="card-title">${icon("shield")}真实性甄别</div><span class="card-badge">算法初筛</span></div>
          <div class="cred-hero">
            <div class="cred-ring" style="--pct:${Math.max(5, Math.min(97, score))};--cred-color:${color}">
              <div class="cred-ring-inner"><b>${score}</b><span>/ 100</span></div>
            </div>
            <div class="cred-copy">
              <div class="cred-label-row"><span class="cred-label" style="color:${color}">${esc(label)}</span><span class="cred-cross">${sourceCount > 1 ? `${sourceCount} 家信源交叉` : "单一信源"}</span></div>
              <p class="cred-summary">${esc(cred.summary || "等待更多信源与材料。")}</p>
            </div>
          </div>
          <div class="signal-list">${signals}</div>
          ${sources ? `<div class="source-list">${sources}</div>` : ""}
          <div class="cred-note">${esc(cred.disclaimer || "算法初筛不替代人工事实核查；请以原始报道和官方材料为准。")}</div>
        </div>

        ${factsHtml}
        ${discussionHtml}
        ${categoryHtml}
        ${clusterHtml}
        ${relatedHtml}
      </div>`;

    bindDetailEvents(article);
  }

  function renderDiscussionCard(article, discussion, analysis) {
    const hasData = !!analysis.has_data;
    const pending = !!state.detail?.discussion_pending;
    const providers = (analysis.providers || []).map((p) => p.label || p.id).join(" / ");
    const sample = Number(analysis.sample_size || 0);
    const themes = (analysis.themes || []).slice(0, 5);
    const sentiment = analysis.sentiment || {};
    const quotes = (analysis.quotes || []).slice(0, 3);
    const comments = discussion.comments || [];
    const sourceNote = providers ? `来自 ${providers}` : "公开讨论";
    let body = "";
    if (pending) {
      body = `<div class="discussion-loading"><span class="spinner"></span><span>正在检索 Hacker News / Reddit 的公开讨论…</span></div>`;
    } else if (!hasData) {
      body = `<div class="discussion-empty">
        <p>暂未捕获可接入的公开讨论。英文科技资讯通常能在 Hacker News 找到高质量评论；中文媒体评论可手动粘贴分析。</p>
        <div class="discussion-actions">
          <button class="action-btn" data-discussion-refresh="${esc(article.id)}">${icon("refresh")}重新检索</button>
          <button class="action-btn" data-import-comments="${esc(article.id)}">${icon("quote")}导入评论</button>
        </div>
      </div>`;
    } else {
      const pos = Number(sentiment.positive_pct || 0);
      const neg = Number(sentiment.negative_pct || 0);
      const neu = Math.max(0, 100 - pos - neg);
      const themeRows = themes.map((theme) => `
        <div class="theme-row">
          <div>
            <div class="theme-top"><span class="theme-name"><i style="background:${esc(theme.color || "#8b96a5")}"></i>${esc(theme.name)}</span><span class="theme-count">${theme.count} 条</span></div>
            <div class="theme-track"><div class="theme-fill" style="width:${Math.min(100, theme.percent || 0)}%;background:${esc(theme.color || "#8b96a5")}"></div></div>
          </div>
          <span class="theme-pct">${theme.percent || 0}%</span>
        </div>`).join("");
      const quoteHtml = quotes.map((quote) => `
        <div class="quote-card">
          <p>“${esc(quote.text)}”</p>
          <div class="quote-meta"><span class="provider">${esc(quote.provider === "hn" ? "Hacker News" : quote.provider === "reddit" ? "Reddit" : quote.provider || "")}</span><span>·</span><span>${esc(quote.author || "anonymous")}</span>${Number(quote.score || 0) ? `<span>·</span><span>${Number(quote.score)} 赞</span>` : ""}${safeUrl(quote.url) ? `<a href="${esc(safeUrl(quote.url))}" target="_blank" rel="noopener noreferrer" aria-label="查看原评论">${icon("external")}</a>` : ""}</div>
        </div>`).join("");
      const controversy = analysis.controversy ? `<div class="controversy"><b>争议焦点</b> · ${esc(analysis.controversy.detail || "")}</div>` : "";
      const visible = state.commentsExpanded ? comments : comments.slice(0, 4);
      const commentHtml = visible.map((comment) => `
        <div class="comment">
          <div class="comment-head"><b>${esc(comment.author || "anonymous")}</b><span class="comment-provider">${esc(comment.provider_label || comment.provider || "")}</span>${Number(comment.score || 0) ? `<span class="comment-score">${Number(comment.score)} 赞</span>` : ""}</div>
          <p>${esc(comment.body)}</p>
        </div>`).join("");
      body = `
        <p class="discussion-summary">${esc(analysis.summary || "")}</p>
        <div class="sentiment"><span class="pos" style="width:${pos}%"></span><span class="neu" style="width:${neu}%"></span><span class="neg" style="width:${neg}%"></span></div>
        <div class="sentiment-legend"><span><i class="pos"></i>积极 ${pos}%</span><span><i class="neu"></i>中性 ${neu}%</span><span><i class="neg"></i>负面 ${neg}%</span></div>
        <div class="theme-list">${themeRows}</div>
        ${controversy}
        ${quoteHtml}
        ${comments.length ? `<button class="comment-toggle" data-toggle-comments="1">${state.commentsExpanded ? "收起评论" : `展开 ${comments.length} 条原始评论`}</button><div class="comment-list">${commentHtml}</div>` : ""}
      `;
    }
    return `<div class="detail-card">
      <div class="card-head"><div class="card-title">${icon("comment")}评论区主流思想</div><span class="card-badge ${hasData ? "is-good" : ""}">${hasData ? `${sample} 条样本` : pending ? "检索中" : "暂无样本"}</span></div>
      ${body}
      <div class="cred-note">${esc(analysis.method_note || "基于公开评论的本地抽取式摘要，样本不代表全部读者。")} ${sourceNote ? `· ${esc(sourceNote)}` : ""}</div>
      ${hasData ? `<div class="discussion-actions" style="margin-top:8px"><button class="action-btn" data-discussion-refresh="${esc(article.id)}">${icon("refresh")}重新检索</button><button class="action-btn" data-import-comments="${esc(article.id)}">${icon("quote")}导入评论</button></div>` : ""}
    </div>`;
  }

  function sourceColor(sourceId) {
    const source = (state.boot?.sources || []).find((s) => s.id === sourceId);
    return source?.color || "#8b96a5";
  }

  function bindDetailEvents(article) {
    const close = $("#detailClose");
    if (close) close.addEventListener("click", closeDetail);
    $$("[data-detail-star]").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleFavorite(article.id, !article.is_favorite);
      });
    });
    const copy = $("#copyLinkBtn");
    if (copy) {
      copy.addEventListener("click", async () => {
        const url = safeUrl(article.url);
        if (!url) return;
        try {
          await navigator.clipboard.writeText(url);
          toast("原文链接已复制");
        } catch (_) {
          toast("复制失败，请手动打开原文", "error");
        }
      });
    }
    $$("[data-discussion-refresh]").forEach((button) => {
      button.addEventListener("click", () => startDiscussion(button.dataset.discussionRefresh, true));
    });
    $$("[data-import-comments]").forEach((button) => {
      button.addEventListener("click", () => openImportModal(button.dataset.importComments));
    });
    $$("[data-translate-detail]").forEach((button) => {
      button.addEventListener("click", () => {
        state.translationTried.add(article.id);
        translateArticle(article.id, false, true, true);
      });
    });
    const toggleComments = $("[data-toggle-comments]");
    if (toggleComments) {
      toggleComments.addEventListener("click", () => {
        state.commentsExpanded = !state.commentsExpanded;
        if (state.detail) renderDetail(state.detail);
      });
    }
    $$("[data-category]").forEach((button) => {
      button.addEventListener("click", () => toggleCategory(article.id, button.dataset.category));
    });
    $$("[data-related]").forEach((row) => {
      row.addEventListener("click", () => openDetail(row.dataset.related));
    });
  }

  async function toggleFavorite(id, value) {
    try {
      const result = await api(`/api/articles/${encodeURIComponent(id)}/favorite`, {
        method: "POST",
        body: JSON.stringify({ value }),
      });
      updateArticleLocal(result.article);
      if (state.detail && state.detail.article?.id === id) {
        state.detail.article = {
          ...state.detail.article,
          is_favorite: result.article.is_favorite,
          favorite_categories: result.article.favorite_categories || [],
          favorited_at: result.article.favorited_at || null,
        };
        renderDetail(state.detail);
      }
      await refreshBootstrapCounts();
      if (value) {
        const cats = (result.article.favorite_categories || [])
          .map((c) => state.boot?.favorite_categories?.find((x) => x.id === c)?.name)
          .filter(Boolean);
        toast(cats.length ? `已收藏 · 自动归入 ${cats.join(" / ")}` : "已收藏");
      } else {
        toast("已取消收藏");
      }
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function toggleCategory(id, category) {
    const article = state.detail?.article;
    if (!article) return;
    const current = new Set(article.favorite_categories || []);
    if (!article.is_favorite) {
      try {
        const result = await api(`/api/articles/${encodeURIComponent(id)}/favorite`, {
          method: "POST",
          body: JSON.stringify({ value: true, categories: [category] }),
        });
        updateArticleLocal(result.article);
        state.detail.article = {
          ...article,
          is_favorite: result.article.is_favorite,
          favorite_categories: result.article.favorite_categories || [],
          favorited_at: result.article.favorited_at || null,
        };
        renderDetail(state.detail);
        await refreshBootstrapCounts();
        toast("已收藏并归入该分类");
      } catch (error) { toast(error.message, "error"); }
      return;
    }
    if (current.has(category)) current.delete(category);
    else current.add(category);
    if (!current.size) current.add("watch");
    try {
      const result = await api(`/api/articles/${encodeURIComponent(id)}/categories`, {
        method: "POST",
        body: JSON.stringify({ categories: Array.from(current) }),
      });
      updateArticleLocal(result.article);
      state.detail.article = {
        ...article,
        is_favorite: result.article.is_favorite,
        favorite_categories: result.article.favorite_categories || [],
        favorited_at: result.article.favorited_at || null,
      };
      renderDetail(state.detail);
      await refreshBootstrapCounts();
    } catch (error) { toast(error.message, "error"); }
  }

  function updateArticleLocal(updated) {
    if (!updated) return;
    state.items = state.items.map((item) => item.id === updated.id ? { ...item, ...updated } : item);
    $$(`.story[data-id="${CSS.escape(updated.id)}"]`).forEach((node) => {
      const star = $("[data-star]", node);
      if (star) {
        star.classList.toggle("is-active", !!updated.is_favorite);
        star.innerHTML = icon(updated.is_favorite ? "star-fill" : "star");
      }
    });
  }

  async function refreshBootstrapCounts() {
    try {
      const boot = await api("/api/bootstrap");
      state.boot = boot;
      state.status = boot.status;
      renderSidebar();
      renderStats();
      renderHero();
    } catch (_) { /* non-critical */ }
  }

  // ---------------------------------------------------------------------
  // discussion
  // ---------------------------------------------------------------------
  async function startDiscussion(id, force = false, quiet = false) {
    try {
      const result = await api(`/api/articles/${encodeURIComponent(id)}/discussion`, {
        method: "POST",
        body: JSON.stringify({ force }),
      });
      if (!result.started && !result.pending) {
        if (!quiet) toast("讨论检索已经在进行中");
        return;
      }
      if (state.detail && state.detail.article?.id === id) {
        state.detail.discussion_pending = true;
        renderDetail(state.detail);
      }
      pollDiscussion(id);
    } catch (error) {
      if (!quiet) toast(error.message, "error");
    }
  }

  function pollDiscussion(id) {
    clearInterval(state.discussionTimer);
    let attempts = 0;
    state.discussionTimer = setInterval(async () => {
      attempts += 1;
      if (attempts > 40) {
        clearInterval(state.discussionTimer);
        return;
      }
      try {
        const data = await api(`/api/articles/${encodeURIComponent(id)}/discussion`);
        if (!data.pending) {
          clearInterval(state.discussionTimer);
          if (state.detail && state.detail.article?.id === id) {
            state.detail.discussion = data;
            state.detail.discussion_pending = false;
            renderDetail(state.detail);
            if (data.analysis?.has_data) {
              await refreshBootstrapCounts();
              toast(`已补充 ${data.analysis.sample_size} 条公开讨论`);
            }
          }
        }
      } catch (_) { /* keep polling */ }
    }, 2200);
  }

  function openImportModal(id) {
    openModal(`
      <div class="modal-head">
        <div><div class="modal-eyebrow">COMMENT IMPORT</div><h2>导入评论区样本</h2><p class="modal-sub">把任意平台的代表性评论粘贴进来。每行一条，可写成「作者：评论」。本地分析，不会上传。</p></div>
        <button class="modal-close" data-close-modal>${icon("close")}</button>
      </div>
      <div class="form-grid">
        <textarea class="form-control" id="commentInput" placeholder="例如：&#10;张三：这个价格还是太贵了，等下一代。&#10;李四：性能提升明显，但隐私条款值得警惕。&#10;[Alex] The benchmark looks impressive, but the sample size is tiny."></textarea>
        <div class="form-help">建议 5–80 条。系统会做主题聚类、情绪分布与代表性引文抽取；样本越接近真实评论区，结论越有意义。</div>
      </div>
      <div class="modal-actions">
        <button class="btn-secondary" data-close-modal>取消</button>
        <button class="primary-btn" id="importSubmit">分析评论</button>
      </div>`);
    $("#importSubmit").addEventListener("click", async () => {
      const text = $("#commentInput").value.trim();
      if (!text) { toast("请先粘贴评论内容", "error"); return; }
      const button = $("#importSubmit");
      button.disabled = true;
      button.textContent = "分析中…";
      try {
        await api(`/api/articles/${encodeURIComponent(id)}/comments`, {
          method: "POST",
          body: JSON.stringify({ text }),
        });
        closeModal();
        const detail = await api(`/api/articles/${encodeURIComponent(id)}`);
        state.detail = detail;
        renderDetail(detail);
        await refreshBootstrapCounts();
        toast("评论已分析");
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
        button.textContent = "分析评论";
      }
    });
  }

  // ---------------------------------------------------------------------
  // refresh / polling
  // ---------------------------------------------------------------------
  async function triggerRefresh() {
    try {
      const result = await api("/api/refresh", { method: "POST", body: "{}" });
      if (!result.started) {
        toast("更新已经在进行中");
      } else {
        toast("已开始更新，稍等片刻");
      }
      state.status = result.status;
      state.wasRefreshing = true;
      state.feedReloadedForRun = false;
      renderScheduler();
      startPolling();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function startPolling() {
    if (state.pollTimer) return;
    state.pollTimer = setInterval(pollStatus, 4200);
    pollStatus();
  }

  async function pollStatus() {
    try {
      const status = await api("/api/status");
      state.status = status;
      const refreshing = !!status.refreshing;
      if (refreshing) {
        state.wasRefreshing = true;
        if (status.progress?.phase === "enriching" && !state.feedReloadedForRun) {
          state.feedReloadedForRun = true;
          await refreshBootstrapCounts();
          await loadFeed(true);
          loadDigest();
        }
      } else if (state.wasRefreshing) {
        state.wasRefreshing = false;
        state.feedReloadedForRun = false;
        await refreshBootstrapCounts();
        await loadFeed(true);
        loadDigest();
        toast("情报更新完成");
      }
      renderScheduler();
    } catch (_) {
      // offline; keep the UI usable
    }
  }

  // ---------------------------------------------------------------------
  // modals
  // ---------------------------------------------------------------------
  function openModal(html) {
    $("#modalRoot").innerHTML = `<div class="modal-backdrop" data-modal-backdrop><div class="modal">${html}</div></div>`;
    state.modalOpen = true;
    document.body.classList.add("modal-open");
    $$("[data-close-modal]").forEach((button) => button.addEventListener("click", closeModal));
    const backdrop = $("[data-modal-backdrop]");
    if (backdrop) {
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) closeModal();
      });
    }
  }

  function closeModal() {
    $("#modalRoot").innerHTML = "";
    state.modalOpen = false;
    document.body.classList.remove("modal-open");
  }

  function openSettings() {
    const settings = state.boot?.settings || {};
    const switchRow = (key, label, help, on) => `
      <div class="form-row">
        <div><div class="form-label">${label}</div><div class="form-help">${help}</div></div>
        <button class="switch ${on ? "is-on" : ""}" data-switch="${key}" type="button" aria-label="${label}"></button>
      </div>`;
    openModal(`
      <div class="modal-head">
        <div><div class="modal-eyebrow">SETTINGS / LOCAL</div><h2>设置</h2><p class="modal-sub">所有配置与数据都留在本机。修改后立即生效。</p></div>
        <button class="modal-close" data-close-modal>${icon("close")}</button>
      </div>
      <div class="form-grid">
        ${switchRow("auto_refresh", "每日自动更新", "应用运行时，按设定时间自动抓取。", settings.auto_refresh)}
        <div class="form-row">
          <div><div class="form-label">更新时间</div><div class="form-help">24 小时制，用逗号分隔，例如 07:30,19:30</div></div>
          <input class="form-control" id="settingTimes" value="${esc(settings.refresh_times || "07:30,19:30")}">
        </div>
        <div class="form-row">
          <div><div class="form-label">资讯保留天数</div><div class="form-help">默认 30 天；过期资讯与对应收藏会一起清理。</div></div>
          <input class="form-control" id="settingRetention" type="number" min="7" max="90" value="${Number(settings.retention_days || 30)}">
        </div>
        <div class="form-row">
          <div><div class="form-label">每个信源最多抓取</div><div class="form-help">控制单次更新的数据量，默认 80 条。</div></div>
          <input class="form-control" id="settingMaxItems" type="number" min="10" max="200" value="${Number(settings.max_items_per_source || 80)}">
        </div>
        ${switchRow("auto_enrich", "自动补充讨论", "更新后自动为高价值资讯检索 Hacker News / Reddit。", settings.auto_enrich)}
        <div class="form-row">
          <div><div class="form-label">自动补充数量</div><div class="form-help">每次更新最多分析多少篇；可在详情页手动触发更多。</div></div>
          <input class="form-control" id="settingEnrichLimit" type="number" min="0" max="60" value="${Number(settings.auto_enrich_limit || 12)}">
        </div>
        ${switchRow("hn_enabled", "Hacker News", "英文科技讨论质量较高，建议开启。", settings.hn_enabled)}
        ${switchRow("reddit_enabled", "Reddit", "通过 PullPush 公开档案检索，速度较慢，命中率不稳定。", settings.reddit_enabled)}
        ${switchRow("translation_enabled", "国外资讯中文对照", "用 MyMemory 公开机器翻译生成标题/摘要译文，结果只缓存在本机。", settings.translation_enabled)}
        <div class="form-row">
          <div><div class="form-label">自动翻译数量</div><div class="form-help">每次加载最多自动翻译几条国外资讯；0 表示不自动翻译。</div></div>
          <input class="form-control" id="settingAutoTranslate" type="number" min="0" max="30" value="${Number(settings.auto_translate_limit || 6)}">
        </div>
      </div>
      <div class="disclaimer">明镜只保存最近一个月的资讯。收藏、设置和机器翻译缓存都在本机；翻译请求会发送到 MyMemory 公开翻译服务。</div>
      <div class="modal-actions">
        <button class="btn-secondary" data-close-modal>取消</button>
        <button class="primary-btn" id="settingsSave">保存设置</button>
      </div>`);
    $$("[data-switch]").forEach((button) => {
      button.addEventListener("click", () => button.classList.toggle("is-on"));
    });
    $("#settingsSave").addEventListener("click", saveSettings);
  }

  async function saveSettings() {
    const payload = {};
    $$("[data-switch]").forEach((button) => {
      payload[button.dataset.switch] = button.classList.contains("is-on");
    });
    payload.refresh_times = $("#settingTimes").value.trim() || "07:30,19:30";
    payload.retention_days = Number($("#settingRetention").value || 30);
    payload.max_items_per_source = Number($("#settingMaxItems").value || 80);
    payload.auto_enrich_limit = Number($("#settingEnrichLimit").value || 12);
    payload.auto_translate_limit = Number($("#settingAutoTranslate").value || 6);
    try {
      const result = await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
      state.boot.settings = result.settings;
      closeModal();
      toast("设置已保存");
      await refreshBootstrapCounts();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function openMethod() {
    openModal(`
      <div class="modal-head">
        <div><div class="modal-eyebrow">METHOD / TRANSPARENT BY DESIGN</div><h2>真实性甄别怎么做的</h2><p class="modal-sub">不黑箱、不装作万能。每一个分数都能看到加减项。</p></div>
        <button class="modal-close" data-close-modal>${icon("close")}</button>
      </div>
      <div class="method-block"><h3>01 · 信源分层</h3><p>官方机构、主流媒体、行业媒体、社区信源分别有不同基础分。信源等级只代表编辑标准，不等于每条内容都正确。</p></div>
      <div class="method-block"><h3>02 · 跨信源交叉</h3><p>系统会把标题、实体和时间窗口放在一起聚类。同一事件被越多独立信源报道，可信度加分越高；只有一家报道时会明确标注「单一信源」。</p></div>
      <div class="method-block"><h3>03 · 透明度与风险词</h3><ul><li>有署名、正文完整、引用公告/财报/官方材料：加分</li><li>「知情人士」「网传」「或将」等匿名或推测性表述：减分</li><li>煽动性标题、夸张标点、信息过薄：减分</li></ul></div>
      <div class="method-block"><h3>04 · 评论区摘要</h3><p>从 Hacker News、Reddit 公开档案或你手动导入的评论中，做主题词命中、情绪词统计与代表性引文抽取。它总结的是「样本里反复出现的观点」，不是「所有人都同意」。</p></div>
      <div class="disclaimer">重要提醒：这是信息筛选工具，不是事实核查机构。涉及投资、法律、健康等决策，请打开原文并寻找一手材料。</div>
      <div class="modal-actions"><button class="primary-btn" data-close-modal>知道了</button></div>`);
  }

  // ---------------------------------------------------------------------
  // navigation
  // ---------------------------------------------------------------------
  function setView(view) {
    state.view = { ...state.view, ...view };
    state.q = "";
    $("#searchInput").value = "";
    state.filter = "all";
    state.sort = "latest";
    $$(".filter-tab").forEach((tab) => tab.classList.toggle("is-active", tab.dataset.filter === "all"));
    $("#sortSelect").value = "latest";
    renderSidebar();
    renderPageHead();
    renderHero();
    closeSidebar();
    $("#main").scrollTo({ top: 0, behavior: "smooth" });
    loadFeed(true);
    if (state.view.type === "digest") loadDigest();
  }

  function openSidebar() {
    $("#sidebar").classList.add("is-open");
    state.sidebarOpen = true;
    $("#overlay").classList.add("is-visible");
  }

  function closeSidebar() {
    $("#sidebar").classList.remove("is-open");
    state.sidebarOpen = false;
    if (!state.selectedId || window.innerWidth > 1380) {
      if (!$("#detailPanel").classList.contains("is-open")) {
        $("#overlay").classList.remove("is-visible");
      }
    }
  }

  // ---------------------------------------------------------------------
  // events
  // ---------------------------------------------------------------------
  function bindGlobalEvents() {
    $("#primaryNav").addEventListener("click", (event) => {
      const button = event.target.closest("[data-view]");
      if (!button) return;
      setView({ type: button.dataset.view, domain: "", subdomain: "", category: "" });
    });

    $("#domainTree").addEventListener("click", (event) => {
      const child = event.target.closest("[data-subdomain]");
      if (child) {
        const domain = state.boot.domains.find((d) => d.children.some((c) => c.id === child.dataset.subdomain));
        if (domain) state.openDomains.add(domain.id);
        setView({ type: "domain", domain: domain?.id || "", subdomain: child.dataset.subdomain, category: "" });
        return;
      }
      const parent = event.target.closest("[data-domain]");
      if (parent) {
        const id = parent.dataset.domain;
        if (state.openDomains.has(id)) state.openDomains.delete(id);
        else state.openDomains.add(id);
        setView({ type: "domain", domain: id, subdomain: "", category: "" });
      }
    });

    $("#favoriteNav").addEventListener("click", (event) => {
      const button = event.target.closest("[data-favorite-cat]");
      if (!button) return;
      setView({ type: "favorites", domain: "", subdomain: "", category: button.dataset.favoriteCat || "" });
    });

    $("#regionNav").addEventListener("click", (event) => {
      const country = event.target.closest("[data-country]");
      if (country) {
        state.region = { scope: "", country: country.dataset.country };
        renderSidebar();
        renderPageHead();
        $("#main").scrollTo({ top: 0, behavior: "smooth" });
        loadFeed(true);
        return;
      }
      const scope = event.target.closest("[data-scope]");
      if (scope) {
        state.region = { scope: scope.dataset.scope, country: "" };
        renderSidebar();
        renderPageHead();
        $("#main").scrollTo({ top: 0, behavior: "smooth" });
        loadFeed(true);
      }
    });

    $("#feed").addEventListener("click", (event) => {
      const translate = event.target.closest("[data-translate]");
      if (translate) {
        event.stopPropagation();
        translateArticle(translate.dataset.translate, false);
        return;
      }
      const star = event.target.closest("[data-star]");
      if (star) {
        event.stopPropagation();
        const id = star.dataset.star;
        const item = state.items.find((x) => x.id === id);
        if (item) toggleFavorite(id, !item.is_favorite);
        return;
      }
      const story = event.target.closest(".story");
      if (story) openDetail(story.dataset.id);
    });

    $("#heroMount").addEventListener("click", (event) => {
      const link = event.target.closest("[data-open-id]");
      if (!link) return;
      event.preventDefault();
      openDetail(link.dataset.openId);
    });

    $("#filterTabs").addEventListener("click", (event) => {
      const tab = event.target.closest("[data-filter]");
      if (!tab) return;
      state.filter = tab.dataset.filter;
      $$(".filter-tab").forEach((node) => node.classList.toggle("is-active", node === tab));
      loadFeed(true);
    });

    $("#sortSelect").addEventListener("change", (event) => {
      state.sort = event.target.value;
      loadFeed(true);
    });

    $("#bilingualToggle").addEventListener("click", () => {
      state.bilingual = !state.bilingual;
      localStorage.setItem("newslens.bilingual", state.bilingual ? "1" : "0");
      $("#bilingualToggle").classList.toggle("is-on", state.bilingual);
      renderFeed(false);
      if (state.detail) renderDetail(state.detail);
      if (state.bilingual) setTimeout(queueTranslations, 300);
      toast(state.bilingual ? "已开启中英对照" : "已隐藏中文译文");
    });

    let searchTimer = null;
    $("#searchInput").addEventListener("input", (event) => {
      clearTimeout(searchTimer);
      const value = event.target.value.trim();
      searchTimer = setTimeout(() => {
        state.q = value;
        renderPageHead();
        loadFeed(true);
        if (!value) renderHero();
        else $("#heroMount").innerHTML = "";
      }, 280);
    });

    $("#refreshBtn").addEventListener("click", triggerRefresh);
    $("#refreshPrimary").addEventListener("click", triggerRefresh);
    $("#sidebarRefresh").addEventListener("click", triggerRefresh);
    $("#settingsBtn").addEventListener("click", openSettings);
    $("#settingsBtnTop").addEventListener("click", openSettings);
    $("#themeBtn").addEventListener("click", () => {
      applyTheme(state.theme === "light" ? "dark" : "light");
      toast(state.theme === "light" ? "已切换到白天模式" : "已切换到黑夜模式");
    });
    $("#methodBtn").addEventListener("click", openMethod);
    $("#menuBtn").addEventListener("click", openSidebar);
    $("#sidebarClose").addEventListener("click", closeSidebar);
    $("#overlay").addEventListener("click", () => {
      if (state.sidebarOpen) closeSidebar();
      if (state.selectedId && window.innerWidth <= 1380) closeDetail();
    });

    $("#loadMoreBtn")?.addEventListener("click", () => loadFeed(false));

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (state.modalOpen) { closeModal(); return; }
        if (state.sidebarOpen) { closeSidebar(); return; }
        if (state.selectedId) { closeDetail(); return; }
        if ($("#searchInput") === document.activeElement) {
          $("#searchInput").value = "";
          state.q = "";
          renderPageHead();
          loadFeed(true);
          renderHero();
        }
      }
      if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        event.preventDefault();
        $("#searchInput").focus();
      }
    });

    const sentinel = $("#feedSentinel");
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver((entries) => {
        if (entries[0].isIntersecting && state.hasMore && !state.loading) loadFeed(false);
      }, { rootMargin: "300px" });
      observer.observe(sentinel);
    }

    window.addEventListener("resize", () => {
      if (window.innerWidth > 1380) {
        $("#overlay").classList.remove("is-visible");
        $("#detailPanel").classList.remove("is-open");
      }
    });
  }

  // ---------------------------------------------------------------------
  init();
})();
