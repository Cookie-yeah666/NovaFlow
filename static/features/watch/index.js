(function () {
  'use strict';

  const data = window.NovaWatchData;
  let hlsPlayer = null;
  let flvPlayer = null;
  let watchChannel = null;
  const state = {
    initialized: false,
    ready: false,
    config: null,
    sources: [],
    liveSources: [],
    tab: 'discover',
    query: '',
    searchHistory: [],
    recommendations: [],
    recommendationSource: 'douban',
    doubanCategories: [],
    activeCategory: -1,
    recommendationsError: '',
    results: [],
    failures: [],
    groups: [],
    expanded: new Set(),
    sourceModal: false,
    editSource: null,
    deletedSource: null,
    deletedLiveSource: null,
    subscriptionStats: null,
    configImportResult: null,
    subscriptionUrls: safeJson('novaflow.watch.subscriptions.v1', []),
    subscriptions: [],
    detailOpen: false,
    detailLoading: false,
    detailError: '',
    detail: null,
    detailItem: null,
    detailReversed: false,
    player: null,
    playerError: '',
    playerLoading: false,
    playerProxyFallback: false,
    autoplayNext: localStorage.getItem('novaflow.watch.autoplay') === '1',
    playbackRate: 1,
    volumeBoost: false,
    miniProgressBar: true,
    adFilter: true,
    skipMark: null,
    skipPanelOpen: false,
    skipPendingStart: null,
    downloadProgress: '',
    downloadPaused: false,
    downloadController: null,
    downloadProxy: false,
    downloadFormat: 'TS',
    switchOpen: false,
    switchLoading: false,
    switchItems: [],
    switchQuality: {},
    livePlayer: null,
    liveChannels: [],
    liveGroups: [],
    liveFilter: '',
    liveGroup: '',
    liveSourceIndex: 0,
    liveSort: 'availability',
    liveProbes: {},
    liveFavoritesOnly: false,
    liveEpg: null,
    liveLoading: false,
    liveError: '',
    historyItems: [],
    historyLoading: false,
    favorites: safeJson('novaflow.watch.favorites.v1', []),
    favoritesItems: [],
    theme: localStorage.getItem('novaflow.watch.theme') || 'light',
    imageMode: 'proxy',
    customImageProxy: '',
    aboutOpen: false,
    busy: false,
    error: '',
    searchController: null,
  };

  function $(selector, root = document) {
    return root.querySelector(selector);
  }

  function $$(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function imageUrl(value) {
    return (
      window.NovaWatchImage?.imageUrl(value, {
        mode: state.imageMode,
        customProxy: state.customImageProxy,
      }) || ''
    );
  }

  function icon(name) {
    const icons = {
      search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
      play: '<path d="m8 5 11 7-11 7V5Z"/>',
      tv: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="m8 3 4 3 4-3"/>',
      settings:
        '<circle cx="12" cy="12" r="3"/><path d="M12 3v3m0 12v3M3 12h3m12 0h3M5.6 5.6l2.1 2.1m8.6 8.6 2.1 2.1m0-12.8-2.1 2.1m-8.6 8.6-2.1 2.1"/>',
      close: '<path d="m6 6 12 12M18 6 6 18"/>',
      arrow: '<path d="M5 12h13m-5-5 5 5-5 5"/>',
      refresh:
        '<path d="M19 8V4l-2.2 2.2A8 8 0 1 0 20 12M19 8h-4"/>',
      spark:
        '<path d="m12 2 2.2 6.2L20 11l-5.8 2.8L12 20l-2.2-6.2L4 11l5.8-2.8L12 2Z"/>',
      trash:
        '<path d="M5 7h14m-9-3h4l1 3M7 7l1 13h8l1-13M10 11v5m4-5v5"/>',
      heart:
        '<path d="M20.8 5.8a5.2 5.2 0 0 0-7.4 0L12 7.2l-1.4-1.4a5.2 5.2 0 0 0-7.4 7.4L12 22l8.8-8.8a5.2 5.2 0 0 0 0-7.4Z"/>',
    };
    return `<svg aria-hidden="true" viewBox="0 0 24 24">${icons[name] || icons.tv}</svg>`;
  }

  function safeJson(key, fallback) {
    try {
      const value = JSON.parse(localStorage.getItem(key) || 'null');
      return value ?? fallback;
    } catch {
      return fallback;
    }
  }

  function toast(message) {
    window.StudyForge?.toast?.(message);
  }

  function notifyWatchChange() {
    watchChannel?.postMessage({ type: 'watch-state-changed', at: Date.now() });
  }

  function formatRemarks(value) {
    const text = String(value || '').trim();
    if (!text) return '暂无片源备注';
    return text
      .replace(/(?:更新至|更新到|全)\s*/g, '')
      .replace(/集完结/g, '集完结')
      .replace(/\s+/g, ' ')
      .slice(0, 80);
  }

  function formatClock(value) {
    const seconds = Math.max(0, Math.floor(Number(value) || 0));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = seconds % 60;
    return hours
      ? `${hours}:${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
      : `${minutes}:${String(rest).padStart(2, '0')}`;
  }

  function formatSpeed(bytesPerSecond) {
    const value = Number(bytesPerSecond || 0);
    if (value >= 1024 * 1024) {
      return `${(value / 1024 / 1024).toFixed(1)} MB/s`;
    }
    if (value >= 1024) return `${Math.round(value / 1024)} KB/s`;
    return `${Math.max(0, Math.round(value))} B/s`;
  }

  function formatDateTime(value) {
    const date = new Date(Number(value) || value);
    if (Number.isNaN(date.getTime())) return '';
    return date.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function formatProgramTime(value) {
    const date = new Date(Number(value) * 1000);
    if (Number.isNaN(date.getTime())) return '';
    return date.toLocaleTimeString('zh-CN', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function buildShareText(item) {
    const title = String(item?.title || item?.name || '这部作品').trim();
    const details = [item?.type_name || item?.typeName, item?.year, item?.region || item?.area]
      .filter(Boolean)
      .join(' · ');
    const note = String(item?.note || item?.remarks || '').trim();
    return [
      `我在 NovaFlow 追《${title}》`,
      details ? `标签：${details}` : '',
      note ? `短评：${note}` : '',
    ]
      .filter(Boolean)
      .join('\n');
  }

  async function copyShareText(item) {
    const text = buildShareText(item);
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const area = document.createElement('textarea');
      area.value = text;
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      document.execCommand('copy');
      area.remove();
    }
    toast('分享文案已复制');
  }

  function aggregate(items) {
    const byName = new Map();
    for (const item of Array.isArray(items) ? items : []) {
      const name = String(item?.name || '').trim();
      if (!name) continue;
      if (!byName.has(name)) byName.set(name, []);
      byName.get(name).push(item);
    }
    const groups = [];
    for (const [name, entries] of byName) {
      const years = [...new Set(entries.map((entry) => entry.year).filter(Boolean))];
      const buckets = years.length > 1
        ? [
            ...years.map((year) => [year, entries.filter((entry) => entry.year === year)]),
            [undefined, entries.filter((entry) => !entry.year)],
          ].filter(([, bucket]) => bucket.length)
        : [[years[0], entries]];
      for (const [year, bucket] of buckets) {
        groups.push({
          key: `${name}|${year || ''}|${bucket
            .map((entry) => `${entry.sourceKey}_${entry.vodId}`)
            .join(',')}`,
          name,
          year,
          typeName: bucket.find((entry) => entry.typeName)?.typeName || '',
          pic: bucket.find((entry) => entry.pic)?.pic || '',
          remarks: formatRemarks(bucket.find((entry) => entry.remarks)?.remarks),
          items: bucket,
        });
      }
    }
    return groups;
  }

  function itemKey(item) {
    return `${item.sourceKey}:${item.vodId}`;
  }

  function selectedSources() {
    return state.sources.filter((source) => source.enabled !== false);
  }

  function renderServiceState() {
    if (!state.config) {
      return `<div class="watch-state-card"><span class="watch-spinner"></span><strong>正在连接影视服务</strong><p>读取当前账号的追剧工作区。</p></div>`;
    }
    if (!state.config.enabled) {
      return `
        <div class="watch-state-card is-error">
          <strong>追剧板块尚未启用</strong>
          <p>请确认当前账号已登录且 NovaFlow 原生追剧路由可用。</p>
        </div>`;
    }
    if (!state.config.running) {
      return `
        <div class="watch-state-card is-error">
          <strong>影视服务暂不可用</strong>
          <p>${escapeHtml(state.config.error || '无法读取 NovaFlow 追剧状态。')}</p>
          <button type="button" class="watch-button secondary" data-watch-action="refresh-service">重新检查</button>
        </div>`;
    }
    return '';
  }

  function renderSearchBox() {
    return `
      <div class="watch-search-stack">
        <form class="watch-search-form" data-watch-search>
          <span class="watch-search-icon">${icon('search')}</span>
          <input
            name="query"
            value="${escapeHtml(state.query)}"
            maxlength="100"
            autocomplete="off"
            placeholder="搜索剧集、电影、动漫或综艺"
            aria-label="搜索影视"
          >
          <button type="submit">搜索</button>
        </form>
        ${
          state.searchHistory.length
            ? `<div class="watch-search-history" data-watch-search-history-list>
                <span>最近搜索</span>
                ${state.searchHistory
                  .map(
                    (query) =>
                      `<button type="button" data-watch-search-history="${escapeHtml(query)}">${escapeHtml(query)}</button>`,
                  )
                  .join('')}
                <button type="button" data-watch-search-history-clear>清空</button>
              </div>`
            : ''
        }
      </div>`;
  }

  function renderTabs() {
    const tabs = [
      ['discover', '发现'],
      ['favorites', '收藏'],
      ['live', '直播'],
      ['history', '观看记录'],
    ];
    return `
      <nav class="watch-tabs" aria-label="追剧功能">
        ${tabs
          .map(
            ([key, label]) => `
              <button
                type="button"
                class="${state.tab === key ? 'is-active' : ''}"
                data-watch-tab="${key}"
              >${label}</button>`,
          )
          .join('')}
        <button type="button" class="watch-source-button" data-watch-sources>
          ${icon('settings')}<span>数据源</span>
          <b>${selectedSources().length}</b>
        </button>
        <button type="button" data-watch-theme>${state.theme === 'dark' ? '浅色' : '深色'}</button>
        <button type="button" data-watch-about>关于</button>
      </nav>`;
  }

  function renderSourceOnboarding() {
    return `
      <section class="watch-onboarding">
        <div class="watch-onboarding-mark">${icon('spark')}</div>
        <div>
          <span>WATCH SOURCES</span>
          <h2>未配置点播源</h2>
          <p>搜索结果来自你启用的 Apple CMS 点播接口。添加数据源后，NovaFlow 会把结果整理成自己的卡片和播放页。</p>
        </div>
        <button type="button" class="watch-button primary" data-watch-sources>
          添加数据源
        </button>
      </section>`;
  }

  function renderRecommendations() {
    if (state.recommendationsError) {
      return `<div class="watch-inline-error">${escapeHtml(state.recommendationsError)}</div>`;
    }
    if (!state.recommendations.length) {
      return `<div class="watch-skeleton-row">${'<span></span>'.repeat(6)}</div>`;
    }
    return `
      <div class="watch-poster-row">
        ${state.recommendations
          .map(
            (item) => `
              <button
                type="button"
                class="watch-poster"
                data-watch-recommend="${escapeHtml(item.title)}"
                title="搜索《${escapeHtml(item.title)}》"
              >
                <span class="watch-poster-image">
                  ${
                    item.cover
                      ? `<img src="${escapeHtml(imageUrl(item.cover))}" alt="${escapeHtml(item.title)}" loading="lazy">`
                      : `<i>${icon('tv')}</i>`
                  }
                  ${item.rating ? `<b>${escapeHtml(item.rating)}</b>` : ''}
                </span>
                <strong>${escapeHtml(item.title)}</strong>
              </button>`,
          )
          .join('')}
      </div>`;
  }

  function renderResults() {
    if (state.error) {
      return `
        <div class="watch-inline-error">
          <span>${escapeHtml(state.error)}</span>
          <button type="button" data-watch-action="retry-search">重试</button>
        </div>`;
    }
    if (!state.query) return '';
    if (!state.groups.length && state.busy) {
      return `
        <div class="watch-state-card compact">
          <span class="watch-spinner"></span>
          <strong>正在从 ${selectedSources().length} 个来源查找《${escapeHtml(state.query)}》</strong>
          <p>各来源返回后会按同名影片聚合。</p>
        </div>`;
    }
    if (!state.groups.length) {
      return `
        <div class="watch-state-card compact">
          <strong>没有找到可播放结果</strong>
          <p>可以更换关键词、检查数据源，或稍后重试。</p>
        </div>`;
    }
    const failures = state.failures.length
      ? `<div class="watch-source-failures">${state.failures
          .map(
            (failure) =>
              `<span title="${escapeHtml(failure.error)}">${escapeHtml(
                state.sources.find((source) => source.key === failure.sourceKey)?.name ||
                  failure.sourceKey,
              )} · ${failure.timedOut ? '超时' : '不可用'}</span>`,
          )
          .join('')}</div>`
      : '';
    return `
      <div class="watch-result-head">
        <div><span>SEARCH RESULTS</span><h2>“${escapeHtml(state.query)}”</h2></div>
        <p>${state.groups.length} 部作品 · ${state.results.length} 条片源</p>
      </div>
      ${failures}
      <div class="watch-card-grid" data-watch-results>
        ${state.groups.map(renderCard).join('')}
      </div>`;
  }

  function renderCard(group) {
    const expanded = state.expanded.has(group.key);
    const multi = group.items.length > 1;
    return `
      <article class="watch-card ${expanded ? 'is-expanded' : ''}" data-watch-card="${escapeHtml(group.key)}">
        <button type="button" class="watch-card-main" data-watch-open-group="${escapeHtml(group.key)}">
          <span class="watch-card-cover">
            ${
              group.pic
                ? `<img src="${escapeHtml(imageUrl(group.pic))}" alt="" loading="lazy">`
                : `<i>${icon('tv')}</i>`
            }
            ${multi ? `<b>${group.items.length} 源</b>` : ''}
          </span>
          <span class="watch-card-copy">
            <span class="watch-card-kicker">${escapeHtml(group.typeName || '影视')}${group.year ? ` · ${escapeHtml(group.year)}` : ''}</span>
            <strong>${escapeHtml(group.name)}</strong>
            <small>${escapeHtml(group.remarks)}</small>
            <span class="watch-card-source">${multi ? '比较全部片源' : escapeHtml(group.items[0].sourceName)}</span>
          </span>
          <span class="watch-card-arrow">${icon(multi ? 'arrow' : 'play')}</span>
        </button>
        ${
          multi && expanded
            ? `<div class="watch-source-rows">${group.items
                .map(
                  (item) => `
                    <button type="button" data-watch-detail-open="${escapeHtml(itemKey(item))}">
                      <span>${escapeHtml(item.sourceName)}</span>
                      <small>${escapeHtml(formatRemarks(item.remarks))}</small>
                      ${icon('play')}
                    </button>`,
                )
                .join('')}</div>`
            : ''
        }
      </article>`;
  }

  function renderDiscover() {
    const service = renderServiceState();
    if (service) return service;
    return `
      ${state.sources.length ? '' : renderSourceOnboarding()}
      <section class="watch-section">
        <div class="watch-section-head">
          <div><span>TODAY'S PICKS</span><h2>今晚看什么</h2></div>
          <div class="watch-recommendation-switch">
            <select data-watch-recommendation-source>
              <option value="douban" ${state.recommendationSource === 'douban' ? 'selected' : ''}>豆瓣</option>
              <option value="bangumi" ${state.recommendationSource === 'bangumi' ? 'selected' : ''}>Bangumi</option>
              <option value="hot-list" ${state.recommendationSource === 'hot-list' ? 'selected' : ''}>影视热榜</option>
            </select>
            <p>公开榜单只负责发现，点开后由你的数据源搜索真实片源。</p>
          </div>
        </div>
        ${
          state.recommendationSource === 'douban' && state.doubanCategories.length
            ? `<div class="watch-category-row">
                ${state.doubanCategories
                  .map(
                    (category, index) =>
                      `<button type="button" class="${state.activeCategory === index ? 'is-active' : ''}" data-watch-category-index="${index}">${escapeHtml(category.tag)}</button>`,
                  )
                  .join('')}
              </div>`
            : ''
        }
        ${renderRecommendations()}
      </section>
      ${state.query || state.groups.length ? `<section class="watch-section watch-results-section">${renderResults()}</section>` : ''}`;
  }

  function renderHistory() {
    if (state.historyLoading) {
      return `<div class="watch-state-card"><span class="watch-spinner"></span><strong>正在读取观看记录</strong></div>`;
    }
    if (!state.historyItems.length) {
      return `
        <section class="watch-onboarding" data-watch-history>
          <div class="watch-onboarding-mark">${icon('play')}</div>
          <div><span>WATCH HISTORY</span><h2>还没有观看记录</h2><p>从搜索或发现里打开一部作品，播放进度会自动保存在本机。</p></div>
          <button type="button" class="watch-button primary" data-watch-tab="discover">去找一部</button>
        </section>`;
    }
    return `
      <section class="watch-section" data-watch-history>
        <div class="watch-section-head">
          <div><span>CONTINUE WATCHING</span><h2>接着看</h2></div>
          <button type="button" class="watch-button secondary" data-watch-action="clear-history">清空历史</button>
        </div>
        <div class="watch-card-grid">
          ${state.historyItems
            .map(
              (entry) => `
                <article class="watch-card">
                  <div class="watch-card-main">
                    <span class="watch-card-cover">
                      ${entry.pic ? `<img src="${escapeHtml(imageUrl(entry.pic))}" alt="" loading="lazy">` : `<i>${icon('tv')}</i>`}
                    </span>
                    <span class="watch-card-copy">
                      <span class="watch-card-kicker">${escapeHtml(entry.sourceName || '观看记录')}</span>
                      <strong>${escapeHtml(entry.title || '未知视频')}</strong>
                      <small>第 ${Number(entry.episodeIndex || 0) + 1} / ${Number(entry.totalEpisodes || 0) || '?'} 集 · ${escapeHtml(formatClock(entry.position || 0))}</small>
                      <span class="watch-card-source">${escapeHtml(formatDateTime(entry.updatedAt))}</span>
                    </span>
                    <button type="button" class="watch-card-arrow" data-watch-history-open="${escapeHtml(entry.id)}" aria-label="继续播放">${icon('play')}</button>
                  </div>
                  <div class="watch-history-actions">
                    <button type="button" data-watch-history-remove="${escapeHtml(entry.id)}">移除记录</button>
                  </div>
                </article>`,
            )
            .join('')}
        </div>
      </section>`;
  }

  function renderFavorites() {
    if (!state.favoritesItems.length) {
      return `
        <section class="watch-onboarding">
          <div class="watch-onboarding-mark">${icon('heart')}</div>
          <div><span>MY FAVORITES</span><h2>还没有影视收藏</h2><p>在详情页收藏影片，之后可以直接回到这里继续搜索或播放。</p></div>
          <button type="button" class="watch-button primary" data-watch-tab="discover">去发现</button>
        </section>`;
    }
    return `
      <section class="watch-section">
        <div class="watch-section-head"><div><span>MY FAVORITES</span><h2>影视收藏</h2></div><p>${state.favoritesItems.length} 部</p></div>
        <div class="watch-card-grid">
          ${state.favoritesItems.map((item) => `
            <article class="watch-card">
              <div class="watch-card-main">
                <span class="watch-card-cover">
                  ${item.cover ? `<img src="${escapeHtml(imageUrl(item.cover))}" alt="" loading="lazy">` : `<i>${icon('tv')}</i>`}
                </span>
                <span class="watch-card-copy">
                  <span class="watch-card-kicker">${escapeHtml(item.type_name || '收藏')}</span>
                  <strong>${escapeHtml(item.title)}</strong>
                  <small>${escapeHtml(item.remarks || item.note || '暂无备注')}</small>
                  <span class="watch-card-source">${escapeHtml(item.year || '')}</span>
                </span>
                <button type="button" class="watch-card-arrow" data-watch-favorite-search="${escapeHtml(item.title)}" aria-label="搜索">${icon('search')}</button>
              </div>
              <div class="watch-history-actions">
                <button type="button" data-watch-favorite-share="${escapeHtml(item.id)}">复制分享文案</button>
                <button type="button" data-watch-favorite-remove="${escapeHtml(item.id)}">取消收藏</button>
              </div>
            </article>`).join('')}
        </div>
      </section>`;
  }

  function renderAbout() {
    if (!state.aboutOpen) return '';
    return `
      <div class="watch-modal-backdrop">
        <section class="watch-source-modal" role="dialog" aria-modal="true" aria-label="关于追剧工作区">
          <header><div><span>ABOUT</span><h2>关于追剧工作区</h2></div><button type="button" data-watch-close="about">${icon('close')}</button></header>
          <div class="watch-source-modal-body">
            <p class="watch-source-note">NovaFlow 追剧界面独立实现，搜索与采集能力参考并兼容 LibreTV 2.24.1。</p>
            <p class="watch-source-note">版本：${escapeHtml(state.config?.source_revision || 'unknown')}。项目不内置影视资源，不绕过 DRM、付费墙或登录限制。</p>
            <p class="watch-source-note">LibreTV 采用 AGPL-3.0：<a href="https://github.com/LibreSpark/LibreTV" target="_blank" rel="noopener noreferrer">查看源码与许可证</a>。</p>
          </div>
        </section>
      </div>`;
  }

  function renderLive() {
    if (state.liveLoading) {
      return `<div class="watch-state-card" data-watch-live><span class="watch-spinner"></span><strong>正在读取直播频道</strong></div>`;
    }
    if (state.liveError) {
      return `
        <div class="watch-state-card is-error" data-watch-live>
          <strong>直播源读取失败</strong><p>${escapeHtml(state.liveError)}</p>
          <button type="button" class="watch-button secondary" data-watch-action="retry-live">重试</button>
        </div>`;
    }
    if (!state.liveSources.length) {
      return `
        <section class="watch-onboarding" data-watch-live>
          <div class="watch-onboarding-mark">${icon('tv')}</div>
          <div><span>LIVE CHANNELS</span><h2>添加第一个直播源</h2><p>填写 M3U 订阅地址后，NovaFlow 会解析频道分组并在这里播放。</p></div>
          <button type="button" class="watch-button primary" data-watch-live-add>添加直播源</button>
        </section>`;
    }
    const sources = state.liveSources;
    const activeSource = sources[state.liveSourceIndex || 0] || sources[0];
    const query = state.liveFilter.trim().toLowerCase();
    const filteredChannels = state.liveChannels.filter((channel) => {
      if (state.liveFavoritesOnly && !state.favorites.includes(channel.url)) return false;
      if (state.liveGroup && channel.group !== state.liveGroup) return false;
      if (!query) return true;
      return `${channel.name} ${channel.group || ''}`.toLowerCase().includes(query);
    });
    const channels = window.NovaWatchLiveTransport?.sortLiveChannels
      ? window.NovaWatchLiveTransport.sortLiveChannels(
          filteredChannels,
          state.liveProbes,
          state.liveSort,
        )
      : filteredChannels;
    return `
      <section class="watch-section live-section" data-watch-live>
        <div class="watch-live-toolbar">
          <div class="watch-live-source-switch">
            ${sources
              .map(
                (source, index) => `<button type="button" class="${index === (state.liveSourceIndex || 0) ? 'is-active' : ''}" data-watch-live-source="${index}">${escapeHtml(source.name)}</button>`,
              )
              .join('')}
          </div>
          <label class="watch-live-search"><span>${icon('search')}</span><input data-watch-live-filter value="${escapeHtml(state.liveFilter)}" placeholder="搜索频道"></label>
          <select data-watch-live-sort>
            <option value="availability" ${state.liveSort === 'availability' ? 'selected' : ''}>可用性</option>
            <option value="name" ${state.liveSort === 'name' ? 'selected' : ''}>名称</option>
            <option value="group" ${state.liveSort === 'group' ? 'selected' : ''}>分组</option>
          </select>
          <button type="button" class="watch-button secondary" data-watch-live-probe>测活</button>
          <button type="button" class="watch-button secondary" data-watch-action="toggle-live-favorites">${state.liveFavoritesOnly ? '全部频道' : '只看收藏'}</button>
          <button type="button" class="watch-button secondary" data-watch-action="export-live">导出 M3U</button>
          <button type="button" class="watch-button secondary" data-watch-live-add>添加直播源</button>
        </div>
        <div class="watch-live-groups">
          <button type="button" data-watch-live-group="" class="${state.liveGroup ? '' : 'is-active'}">全部</button>
          ${state.liveGroups.map((group) => `<button type="button" data-watch-live-group="${escapeHtml(group)}" class="${state.liveGroup === group ? 'is-active' : ''}">${escapeHtml(group)}</button>`).join('')}
        </div>
        <div class="watch-live-grid">
          ${
            channels.length
              ? channels
                  .map(
                    (channel) => `
                      <button type="button" class="watch-live-channel" data-watch-live-play="${escapeHtml(channel.url)}">
                        <span class="watch-live-logo">${channel.logo ? `<img src="${escapeHtml(imageUrl(channel.logo))}" alt="">` : icon('tv')}</span>
                        <span><strong>${escapeHtml(channel.name)}</strong><small>${escapeHtml(channel.group || '未分组')}</small></span>
                        <em class="${state.liveProbes[channel.url]?.ok ? 'is-ok' : state.liveProbes[channel.url] ? 'is-error' : ''}">${state.liveProbes[channel.url]?.ok ? '可播' : state.liveProbes[channel.url] ? '失败' : ''}</em>
                        <b data-watch-favorite="${escapeHtml(channel.url)}" class="${state.favorites.includes(channel.url) ? 'is-active' : ''}">★</b>
                      </button>`,
                  )
                  .join('')
              : `<div class="watch-state-card compact"><strong>没有匹配的频道</strong><p>尝试切换分组或清空搜索。</p></div>`
          }
        </div>
        <p class="watch-source-note">当前直播源：${escapeHtml(activeSource.name)} · 频道内容由第三方订阅提供。</p>
      </section>`;
  }

  function renderPlayer() {
    const player = state.player;
    if (!player) return '';
    const episodes = player.episodes || [];
    return `
      <section class="watch-player-view" data-watch-player>
        <header class="watch-player-head">
          <button type="button" data-watch-action="close-player" aria-label="退出播放">${icon('arrow')}</button>
          <div><span>${escapeHtml(player.sourceName)}</span><h1>${escapeHtml(player.title)}</h1></div>
          <button type="button" class="watch-button secondary" data-watch-switch-source>切换资源</button>
        </header>
        <div class="watch-player-layout">
          <div>
            <div class="watch-video-shell">
              <video data-watch-video controls playsinline preload="metadata" poster="${escapeHtml(imageUrl(player.pic || ''))}"></video>
              ${state.miniProgressBar ? '<span class="watch-mini-progress" data-watch-mini-progress></span>' : ''}
              ${state.playerLoading ? `<div class="watch-player-overlay"><span class="watch-spinner"></span><p>正在连接播放源</p></div>` : ''}
              ${state.playerError ? `<div class="watch-player-overlay is-error"><strong>播放失败</strong><p>${escapeHtml(state.playerError)}</p><button type="button" class="watch-button secondary" data-watch-switch-source>切换资源</button></div>` : ''}
            </div>
            <div class="watch-player-actions">
              <button type="button" data-watch-prev-episode ${player.index <= 0 ? 'disabled' : ''}>上一集</button>
              <button type="button" data-watch-next-episode ${player.index >= episodes.length - 1 ? 'disabled' : ''}>下一集</button>
              <button type="button" data-watch-action="toggle-skip-panel">跳过标记${state.skipMark?.segments?.length ? ` (${state.skipMark.segments.length})` : ''}</button>
              <label>下载 <select data-watch-download-format><option value="TS">TS</option><option value="MP4">MP4</option></select></label>
              <label><input type="checkbox" data-watch-download-proxy ${state.downloadProxy ? 'checked' : ''}> 经代理</label>
              <button type="button" data-watch-download-current>下载本集</button>
              <label>倍速 <select data-watch-rate>${[0.75, 1, 1.25, 1.5, 2].map((rate) => `<option value="${rate}" ${Number(state.playbackRate) === rate ? 'selected' : ''}>${rate}x</option>`).join('')}</select></label>
              <label>清晰度 <select data-watch-quality-level><option value="auto">自动</option></select></label>
              <label><input type="checkbox" data-watch-autoplay ${state.autoplayNext ? 'checked' : ''}> 自动连播</label>
              <label><input type="checkbox" data-watch-ad-filter ${state.adFilter ? 'checked' : ''}> 广告过滤</label>
              <label><input type="checkbox" data-watch-volume-boost ${state.volumeBoost ? 'checked' : ''}> 音量增强</label>
              <span>${escapeHtml(player.sourceName)} · 第 ${player.index + 1} / ${episodes.length || 1} 集</span>
              ${
                state.downloadProgress
                  ? `<div class="watch-download-status">
                      <span data-watch-download-label>${escapeHtml(state.downloadProgress)}</span>
                      <button type="button" data-watch-download-pause>${state.downloadPaused ? '继续' : '暂停'}</button>
                      <button type="button" data-watch-download-cancel>取消</button>
                    </div>`
                  : ''
              }
            </div>
            ${state.skipPanelOpen ? `
              <div class="watch-skip-panel">
                <header><strong>跳过标记</strong><label><input type="checkbox" data-watch-skip-enabled ${state.skipMark?.enabled !== false ? 'checked' : ''}> 自动跳过</label></header>
                <div>
                  <button type="button" data-watch-skip-set="opening">片头结束设为当前</button>
                  <button type="button" data-watch-skip-set="middle-start">中段起点</button>
                  <button type="button" data-watch-skip-set="middle-end">中段终点</button>
                  <button type="button" data-watch-skip-set="ending">片尾开始设为当前</button>
                </div>
                <ul>${(state.skipMark?.segments || []).map((segment, index) => `<li><span>${escapeHtml(segment.type)}</span><small>${formatClock(segment.start || 0)} - ${segment.endingTail ? `最后 ${formatClock(segment.endingTail)}` : formatClock(segment.end || 0)}</small><button type="button" data-watch-skip-remove="${index}">删除</button></li>`).join('')}</ul>
              </div>` : ''}
          </div>
          <aside class="watch-player-episodes">
            <div><strong>选集</strong><span>${episodes.length || 1} 集</span></div>
            <div class="watch-episode-grid">
              ${episodes
                .map((url, index) => `<button type="button" class="${index === player.index ? 'is-active' : ''}" data-watch-player-episode="${index}">${index + 1}</button>`)
                .join('')}
            </div>
          </aside>
        </div>
      </section>`;
  }

  function renderSwitchModal() {
    if (!state.switchOpen) return '';
    return `
      <div class="watch-modal-backdrop">
        <section class="watch-source-modal watch-switch-modal" role="dialog" aria-modal="true" aria-label="切换播放资源">
          <header><div><span>SWITCH SOURCE</span><h2>切换资源</h2></div><button type="button" data-watch-close="switch" aria-label="关闭">${icon('close')}</button></header>
          <div class="watch-source-modal-body">
            ${state.switchLoading ? `<div class="watch-state-card compact"><span class="watch-spinner"></span><strong>正在寻找同片名来源</strong></div>` : ''}
            ${state.switchItems.length ? `<div class="watch-source-list">${state.switchItems.map((item) => `
              <article>
                <div><strong>${escapeHtml(item.sourceName)}</strong><small>${escapeHtml(formatRemarks(item.remarks))} · ${escapeHtml(window.NovaWatchQuality?.qualityLabel(state.switchQuality[item.sourceKey]) || '待探测')}</small></div>
                <button type="button" data-watch-switch-item="${escapeHtml(itemKey(item))}">使用此源</button>
              </article>`).join('')}</div>` : !state.switchLoading ? `<div class="watch-empty-mini">没有找到其他来源。</div>` : ''}
          </div>
        </section>
      </div>`;
  }

  function renderLivePlayer() {
    const channel = state.livePlayer;
    if (!channel) return '';
    return `
      <section class="watch-player-view" data-watch-live-player>
        <header class="watch-player-head">
          <button type="button" data-watch-action="close-live-player" aria-label="退出直播">${icon('arrow')}</button>
          <div><span>LIVE · ${escapeHtml(channel.group || '直播频道')}</span><h1>${escapeHtml(channel.name)}</h1></div>
          <span class="watch-live-badge">直播中</span>
        </header>
        <div class="watch-live-video-shell">
          <video data-watch-live-video controls playsinline autoplay></video>
          <div class="watch-player-overlay"><span class="watch-spinner"></span><p>正在连接直播流</p></div>
        </div>
        ${
          state.liveEpg
            ? `<div class="watch-epg">
                <div class="watch-epg-head">
                  <strong>${state.liveEpg.current ? `正在播出：${escapeHtml(state.liveEpg.current.title)}` : '暂无当前节目'}</strong>
                  <span>${state.liveEpg.next ? `下一档：${escapeHtml(state.liveEpg.next.title)}` : ''}</span>
                </div>
                ${
                  state.liveEpg.programs?.length
                    ? `<div class="watch-epg-timeline" data-watch-epg-timeline>
                        ${state.liveEpg.programs
                          .slice(0, 16)
                          .map(
                            (program) => `
                              <article class="${program.isCurrent ? 'is-current' : ''}">
                                <time>${escapeHtml(formatProgramTime(program.start))}</time>
                                <strong>${escapeHtml(program.title)}</strong>
                                <span>${escapeHtml(formatProgramTime(program.stop))}</span>
                                <i style="--epg-progress:${Math.max(0, Math.min(100, Number(program.progress || 0) * 100))}%"></i>
                              </article>`,
                          )
                          .join('')}
                      </div>`
                    : ''
                }
              </div>`
            : ''
        }
      </section>`;
  }

  function renderDetailModal() {
    if (!state.detailOpen) return '';
    const item = state.detailItem;
    const detail = state.detail;
    const info = detail?.videoInfo || {};
    const episodes = Array.isArray(detail?.episodes)
      ? state.detailReversed
        ? [...detail.episodes].reverse()
        : detail.episodes
      : [];
    return `
      <div class="watch-modal-backdrop" data-watch-detail>
        <section class="watch-detail-modal" role="dialog" aria-modal="true" aria-label="${escapeHtml(item?.name || '影视详情')}">
          <header>
            <div><span>${escapeHtml(item?.sourceName || '')}</span><h2>${escapeHtml(item?.name || '影视详情')}</h2></div>
            <button type="button" data-watch-close="detail" aria-label="关闭">${icon('close')}</button>
          </header>
          ${
            state.detailLoading
              ? `<div class="watch-state-card compact"><span class="watch-spinner"></span><strong>正在解析剧集</strong><p>部分来源需要读取详情页。</p></div>`
              : state.detailError
                ? `<div class="watch-state-card compact is-error"><strong>获取详情失败</strong><p>${escapeHtml(state.detailError)}</p><button type="button" class="watch-button secondary" data-watch-action="retry-detail">重试</button></div>`
                : detail
                  ? `
                    <div class="watch-detail-content">
                      <div class="watch-detail-poster">
                        ${
                          item?.pic
                            ? `<img src="${escapeHtml(imageUrl(item.pic))}" alt="">`
                            : `<i>${icon('tv')}</i>`
                        }
                      </div>
                      <div class="watch-detail-info">
                        <div class="watch-detail-tags">
                          ${[info.typeName, info.year, info.area].filter(Boolean).map((value) => `<span>${escapeHtml(value)}</span>`).join('')}
                        </div>
                        <p>${escapeHtml(info.desc || item?.remarks || '暂无简介')}</p>
                        ${info.director ? `<small>导演 · ${escapeHtml(info.director)}</small>` : ''}
                        ${info.actor ? `<small>主演 · ${escapeHtml(info.actor)}</small>` : ''}
                      </div>
                    </div>
                    <div class="watch-episode-head">
                      <strong>选集 <span>${detail.episodes.length}</span></strong>
                      <div><button type="button" data-watch-detail-favorite>收藏</button><button type="button" data-watch-detail-share>复制分享</button><button type="button" data-watch-action="reverse-episodes">${state.detailReversed ? '正序' : '倒序'}</button></div>
                    </div>
                    <div class="watch-episode-grid">
                      ${episodes
                        .map((url) => {
                          const index = detail.episodes.indexOf(url);
                          return `<button type="button" data-watch-play="${index}">${index + 1}</button>`;
                        })
                        .join('')}
                    </div>`
                  : ''
          }
        </section>
      </div>`;
  }

  function renderSourceModal() {
    if (!state.sourceModal) return '';
    const editing = state.editSource;
    return `
      <div class="watch-modal-backdrop">
        <section class="watch-source-modal" role="dialog" aria-modal="true" aria-label="追剧数据源">
          <header>
            <div><span>WATCH SOURCES</span><h2>数据源</h2></div>
            <button type="button" data-watch-close="sources" aria-label="关闭">${icon('close')}</button>
          </header>
          <div class="watch-source-modal-body">
            <form class="watch-source-form" data-watch-source-form>
              <label><span>名称</span><input name="name" value="${escapeHtml(editing?.name || '')}" placeholder="例如：主片源"></label>
              <label class="wide"><span>Apple CMS 接口</span><input name="url" type="url" required value="${escapeHtml(editing?.url || '')}" placeholder="https://example.com/api.php/provide/vod"></label>
              <label class="wide"><span>详情页根地址（可选）</span><input name="detail" type="url" value="${escapeHtml(editing?.detail || '')}" placeholder="https://example.com"></label>
              <button type="submit" class="watch-button primary">${editing ? '保存修改' : '添加点播源'}</button>
              ${editing ? '<button type="button" class="watch-button secondary" data-watch-action="cancel-source-edit">取消</button>' : ''}
            </form>
            <form class="watch-import-form" data-watch-import-form>
              <label><span>导入订阅</span><input name="url" type="url" required placeholder="LibreTV SourceList / TVBOX 配置地址"></label>
              <button type="submit" class="watch-button secondary">导入</button>
            </form>
            <form class="watch-source-form" data-watch-live-form>
              <label><span>直播源名称</span><input name="name" placeholder="例如：常用直播"></label>
              <label><span>XMLTV 节目单（可选）</span><input name="epg" type="url" placeholder="https://example.com/epg.xml"></label>
              <label class="wide"><span>M3U 订阅地址</span><input name="url" type="url" required placeholder="https://example.com/live.m3u"></label>
              <button type="submit" class="watch-button secondary">添加直播源</button>
            </form>
            <div class="watch-source-bulk">
              <button type="button" data-watch-source-bulk="enable">全部启用</button>
              <button type="button" data-watch-source-bulk="disable">全部停用</button>
              <button type="button" data-watch-live-bulk="enable">直播全启用</button>
              <button type="button" data-watch-live-bulk="disable">直播全停用</button>
              ${state.deletedSource ? '<button type="button" data-watch-source-undo>撤销点播源删除</button>' : ''}
              ${state.deletedLiveSource ? '<button type="button" data-watch-live-undo>撤销直播源删除</button>' : ''}
              <button type="button" data-watch-config-export>导出配置</button>
              <label class="watch-button secondary">导入配置<input type="file" accept="application/json,.json" data-watch-config-import hidden></label>
              <button type="button" data-watch-migrate-legacy>导入旧片单</button>
            </div>
            ${
              state.configImportResult
                ? `<div class="subscription-stats">
                    <strong>配置导入完成</strong>
                    <span>点播 ${Number(state.configImportResult.applied_sources || 0)} · 直播 ${Number(state.configImportResult.applied_live_sources || 0)} · 跳过 ${Number(state.configImportResult.skipped_sources || 0) + Number(state.configImportResult.skipped_live_sources || 0)}</span>
                    ${(state.configImportResult.warnings || []).map((warning) => `<small>${escapeHtml(warning)}</small>`).join('')}
                  </div>`
                : ''
            }
            <div class="watch-source-form">
              <label><span>封面加载</span><select data-watch-image-mode>
                <option value="proxy" ${state.imageMode === 'proxy' ? 'selected' : ''}>服务端代理</option>
                <option value="direct" ${state.imageMode === 'direct' ? 'selected' : ''}>直连</option>
                <option value="custom" ${state.imageMode === 'custom' ? 'selected' : ''}>自定义代理</option>
              </select></label>
              <label class="wide"><span>自定义图片代理</span><input data-watch-custom-image-proxy value="${escapeHtml(state.customImageProxy)}" placeholder="https://proxy.example/?url="></label>
            </div>
            <form class="watch-source-form" data-watch-category-form>
              <label><span>自定义豆瓣栏目</span><select name="type"><option value="tv">剧集</option><option value="movie">电影</option></select></label>
              <label class="wide"><span>标签</span><input name="tag" maxlength="40" required placeholder="例如：悬疑、科幻、国产剧"></label>
              <button type="submit" class="watch-button secondary">添加栏目</button>
            </form>
            ${
              state.doubanCategories.length
                ? `<div class="watch-category-manager">${state.doubanCategories
                    .map(
                      (category, index) =>
                        `<span>${escapeHtml(category.tag)} · ${category.type === 'movie' ? '电影' : '剧集'}<button type="button" data-watch-category-delete="${index}">${icon('close')}</button></span>`,
                    )
                    .join('')}</div>`
                : ''
            }
            ${
              state.subscriptionStats
                ? `<div class="subscription-stats">
                    <strong>订阅解析：${escapeHtml(state.subscriptionStats.format || 'unknown')}</strong>
                    <span>跳过 ${Number(state.subscriptionStats.skipped || 0)} 条 · 截断 ${Number(state.subscriptionStats.truncated || 0)} 条</span>
                    ${Object.entries(state.subscriptionStats.skippedByReason || {}).map(([reason, count]) => `<small>${escapeHtml(reason)}: ${Number(count)}</small>`).join('')}
                  </div>`
                : ''
            }
            ${
              state.subscriptionUrls.length
                ? `<div class="watch-subscription-list">${state.subscriptionUrls.map((url) => `
                    <article>
                      <span>${escapeHtml(url)}</span>
                      <button type="button" data-watch-action="refresh-subscription" data-url="${escapeHtml(url)}">刷新</button>
                      <button type="button" data-watch-action="delete-subscription" data-url="${escapeHtml(url)}">移除</button>
                    </article>`).join('')}</div>`
                : ''
            }
            <div class="watch-source-list">
              ${
                state.sources.length
                  ? state.sources
                      .map(
                        (source) => `
                          <article>
                            <div><strong>${escapeHtml(source.name)}</strong><small>${escapeHtml(source.url)}</small></div>
                            <label class="watch-toggle" title="启用数据源">
                              <input type="checkbox" data-watch-source-toggle="${escapeHtml(source.key)}" ${source.enabled !== false ? 'checked' : ''}>
                              <span></span>
                            </label>
                            <button type="button" data-watch-source-edit="${escapeHtml(source.key)}">编辑</button>
                            <button type="button" data-watch-source-test="${escapeHtml(source.key)}">测活</button>
                            <button type="button" class="danger" data-watch-source-remove="${escapeHtml(source.key)}">${icon('trash')}</button>
                          </article>`,
                      )
                      .join('')
                  : `<div class="watch-empty-mini">还没有点播源。</div>`
              }
            </div>
            ${
              state.liveSources.length
                ? `<div class="watch-live-source-list">${state.liveSources
                    .map(
                      (source, index) => `
                        <article>
                          <div><strong>${escapeHtml(source.name)}</strong><small>${escapeHtml(source.url)}</small></div>
                          <label class="watch-toggle" title="启用直播源">
                            <input type="checkbox" data-watch-live-toggle="${index}" ${source.enabled !== false ? 'checked' : ''}>
                            <span></span>
                          </label>
                          <button type="button" data-watch-live-edit="${index}">编辑</button>
                          <button type="button" data-watch-live-remove="${index}">${icon('trash')}</button>
                        </article>`,
                    )
                    .join('')}</div>`
                : ''
            }
            <p class="watch-source-note">数据源、订阅、收藏和进度保存在当前 NovaFlow 账号。NovaFlow 不内置影视资源，也不对第三方内容来源负责。功能基线来自 <a href="https://github.com/LibreSpark/LibreTV" target="_blank" rel="noopener noreferrer">LibreTV</a> · AGPL-3.0。</p>
          </div>
        </section>
      </div>`;
  }

  function render() {
    if (!state.ready) {
      return `
        <section class="watch-shell" data-watch-shell>
          <div class="watch-loading-screen">
            <span class="watch-loading-orbit"></span>
            <strong>正在准备追剧空间</strong>
            <p>连接本地内容与播放能力。</p>
          </div>
        </section>`;
    }
    if (state.player || state.livePlayer) {
      return `
        <section class="watch-shell" data-watch-shell>
          ${state.player ? renderPlayer() : renderLivePlayer()}
          ${renderSwitchModal()}
        </section>`;
    }
    const body =
      state.tab === 'live'
        ? renderLive()
        : state.tab === 'favorites'
          ? renderFavorites()
        : state.tab === 'history'
          ? renderHistory()
          : renderDiscover();
    return `
      <section class="watch-shell" data-watch-shell data-watch-theme="${escapeHtml(state.theme)}">
        <header class="watch-hero">
          <div class="watch-hero-copy">
            <span>WATCH · NOVAFLOW</span>
            <h1>想看的，<em>现在就看。</em></h1>
            <p>搜索多个片源，比较清晰度与集数，在 NovaFlow 里继续下一次播放。</p>
          </div>
          <div class="watch-hero-orbit" aria-hidden="true"><i></i><i></i><b></b></div>
        </header>
        <div class="watch-controls">
          ${renderSearchBox()}
          ${renderTabs()}
        </div>
        <main class="watch-main">${body}</main>
        ${renderDetailModal()}
        ${renderSourceModal()}
        ${renderSwitchModal()}
        ${renderAbout()}
      </section>`;
  }

  function paint() {
    const root = $('#view-root');
    if (!root || !root.closest('[data-office-route="life"]') && !location.hash.startsWith('#/life')) {
      return;
    }
    root.innerHTML = `<section class="view-page view-page-life">${render()}</section>`;
  }

  function groupFor(key) {
    return state.groups.find((group) => group.key === key);
  }

  function findResult(key) {
    return state.results.find((item) => itemKey(item) === key);
  }

  async function refreshService() {
    state.ready = false;
    paint();
    await loadInitial(true);
  }

  async function loadInitial(force = false) {
    if (state.ready && !force) return;
    state.error = '';
    try {
      state.config = await data.config();
      await data.migrateLocalState().catch(() => null);
      const accountState = await data.state();
      state.sources = accountState.sources;
      state.liveSources = accountState.liveSources || data.readLiveSources();
      state.historyItems = accountState.history;
      state.favorites = (accountState.liveFavorites || []).map(
        (item) => item.channel_url,
      );
      state.subscriptionUrls =
        accountState.preferences?.subscription_urls || [];
      state.subscriptions = await data.subscriptions().catch(() => []);
      state.autoplayNext =
        accountState.preferences?.autoplay_next !== false;
      state.volumeBoost =
        accountState.preferences?.volume_boost === true;
      state.miniProgressBar =
        accountState.preferences?.mini_progress_bar !== false;
      state.adFilter = accountState.preferences?.ad_filter !== false;
      state.recommendationSource =
        accountState.preferences?.recommendation_source || 'douban';
      state.doubanCategories = Array.isArray(
        accountState.preferences?.douban_categories,
      )
        ? accountState.preferences.douban_categories.slice(0, 20)
        : [];
      state.imageMode =
        accountState.preferences?.image_proxy_mode || 'proxy';
      state.customImageProxy =
        accountState.preferences?.custom_image_proxy || '';
      state.searchHistory = await data.searchHistory().catch(() => []);
      state.favoritesItems = await data.favorites().catch(() => []);
      if (state.config.running) {
        try {
          const payload = await data.recommendations(
            'tv',
            state.recommendationSource,
          );
          state.recommendations = Array.isArray(payload.items) ? payload.items : [];
          state.recommendationsError = '';
        } catch (error) {
          state.recommendationsError = error?.message || '推荐内容暂不可用';
        }
      }
    } catch (error) {
      state.error = error?.message || '影视服务连接失败';
    } finally {
      state.ready = true;
      paint();
    }
  }

  async function refreshDueSubscriptions() {
    if (document.visibilityState === 'hidden') return;
    const now = Date.now();
    let changed = false;
    for (const subscription of state.subscriptions) {
      const enabled =
        subscription.enabled !== 0 && subscription.enabled !== false;
      const paused = Number(subscription.fail_streak || 0) >= 3;
      if (!enabled || paused) continue;
      const refreshDays = Math.max(
        1,
        Math.min(365, Number(subscription.refresh_days || 1)),
      );
      const lastSync = Date.parse(subscription.last_sync_at || '');
      const due =
        !Number.isFinite(lastSync) ||
        now - lastSync >= refreshDays * 24 * 60 * 60 * 1000;
      if (!due) continue;
      try {
        await data.syncSubscription(subscription.id);
        changed = true;
      } catch {
        // Failed refreshes are recorded by the backend; later mounts retry.
      }
    }
    if (!changed) return;
    const accountState = await data.state();
    state.sources = accountState.sources;
    state.liveSources = accountState.liveSources;
    state.subscriptions = await data.subscriptions().catch(
      () => state.subscriptions,
    );
    paint();
    notifyWatchChange();
  }

  async function runSearch(query) {
    const text = String(query || '').trim().slice(0, 100);
    if (!text) {
      toast('请输入影视名称');
      return;
    }
    if (!state.config?.running) {
      toast('影视服务暂不可用');
      return;
    }
    if (!selectedSources().length) {
      state.sourceModal = true;
      paint();
      toast('请先添加并启用点播源');
      return;
    }
    state.searchController?.abort();
    const controller = new AbortController();
    state.searchController = controller;
    state.query = text;
    state.error = '';
    state.busy = true;
    state.results = [];
    state.failures = [];
    state.groups = [];
    state.expanded.clear();
    state.tab = 'discover';
    paint();
    try {
      const payload = await data.searchStream(
        text,
        selectedSources(),
        (outcome) => {
          if (controller.signal.aborted) return;
          if (outcome.list?.length) {
            const seen = new Set(state.results.map(itemKey));
            for (const item of outcome.list) {
              if (!seen.has(itemKey(item))) {
                seen.add(itemKey(item));
                state.results.push(item);
              }
            }
            state.groups = aggregate(state.results);
          }
          if (!outcome.ok && outcome.error) {
            state.failures.push({
              sourceKey: outcome.sourceKey,
              error: outcome.error,
              timedOut: outcome.timedOut,
            });
          }
          paint();
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      state.results = Array.isArray(payload.list) ? payload.list : [];
      state.failures = Array.isArray(payload.failures) ? payload.failures : [];
      state.groups = aggregate(state.results);
      state.searchHistory = await data.searchHistory().catch(
        () => state.searchHistory,
      );
    } catch (error) {
      if (error?.name !== 'AbortError') {
        state.error = error?.message || '搜索失败';
      }
    } finally {
      if (state.searchController === controller) {
        state.busy = false;
        paint();
      }
    }
  }

  async function openDetail(item) {
    if (!item) return;
    state.detailOpen = true;
    state.detailItem = item;
    state.detail = null;
    state.detailError = '';
    state.detailLoading = true;
    state.detailReversed = false;
    paint();
    const source = state.sources.find((entry) => entry.key === item.sourceKey);
    if (!source) {
      state.detailLoading = false;
      state.detailError = '该结果所属的数据源已被删除';
      paint();
      return;
    }
    try {
      state.detail = await data.detail(item.vodId, source);
    } catch (error) {
      state.detailError = error?.message || '获取详情失败';
    } finally {
      state.detailLoading = false;
      paint();
    }
  }

  async function upsertSources(entries) {
    for (const entry of entries) {
      try {
        await data.saveSource(entry);
      } catch {
        // One malformed subscription item must not block the rest.
      }
    }
    const accountState = await data.state();
    state.sources = accountState.sources;
  }

  async function addLiveSources(entries) {
    const byUrl = new Map(state.liveSources.map((source) => [source.url, source]));
    for (const entry of entries) {
      if (entry?.url && !byUrl.has(entry.url)) {
        const saved = await data.saveLiveSource(entry);
        byUrl.set(saved.m3u_url || entry.url, {
          id: saved.id,
          name: saved.name,
          url: saved.m3u_url,
          epg: saved.epg_url,
        });
      }
    }
    state.liveSources = [...byUrl.values()];
  }

  function destroyPlayer() {
    if (hlsPlayer) {
      hlsPlayer.destroy();
      hlsPlayer = null;
    }
    if (flvPlayer) {
      try {
        flvPlayer.pause();
        flvPlayer.unload();
        flvPlayer.detachMediaElement();
        flvPlayer.destroy();
      } catch {
        // The media element may already have been replaced.
      }
      flvPlayer = null;
    }
    const video = $('[data-watch-video], [data-watch-live-video]');
    if (video) {
      video.pause();
      video.removeAttribute('src');
      video.load();
    }
    if (playlistBlobUrl) {
      URL.revokeObjectURL(playlistBlobUrl);
      playlistBlobUrl = '';
    }
  }

  async function playItem(item, index = 0, detailOverride = null) {
    if (!item) return;
    const source = state.sources.find((entry) => entry.key === item.sourceKey);
    if (!source) {
      toast('该结果所属的数据源已被删除');
      return;
    }
    destroyPlayer();
    state.detailLoading = true;
    state.detailOpen = true;
    paint();
    try {
      const detail = detailOverride || (await data.detail(item.vodId, source));
      const episodes = Array.isArray(detail.episodes) ? detail.episodes : [];
      if (!episodes.length) {
        throw new Error('这个来源没有可用播放地址');
      }
      const requestedIndex = Math.max(Number(index) || 0, 0);
      const nextIndex =
        requestedIndex >= episodes.length ? 0 : requestedIndex;
      state.player = {
        item,
        source,
        sourceName: source.name,
        title: item.name || detail.videoInfo?.title || '未知视频',
        pic: item.pic || detail.videoInfo?.cover || '',
        detail,
        episodes,
        index: nextIndex,
      };
      state.detailOpen = false;
      state.detailLoading = false;
      state.playerLoading = true;
      state.playerError = '';
      state.playerProxyFallback = false;
      state.switchOpen = false;
      state.skipMark = await data
        .skipMark(item.name || detail.videoInfo?.title || '')
        .catch(() => null);
      state.skipPanelOpen = false;
      state.skipPendingStart = null;
      paint();
      await data.saveHistory({
        id: `${item.sourceKey}_${item.vodId}`,
        sourceKey: item.sourceKey,
        sourceName: source.name,
        sourceUrl: source.url,
        vodId: item.vodId,
        title: state.player.title,
        pic: state.player.pic,
        episodeIndex: nextIndex,
        totalEpisodes: episodes.length,
        position: 0,
        duration: 0,
      });
      mountPlayerMedia();
    } catch (error) {
      state.detailLoading = false;
      state.player = null;
      paint();
      toast(error?.message || '打开播放失败');
    }
  }

  function mountPlayerMedia() {
    const player = state.player;
    if (!player) return;
    const video = $('[data-watch-video]');
    if (!video) return;
    const url = player.episodes[player.index] || '';
    const progressKey = `${player.item.sourceKey}_${player.item.vodId}_${player.index}`;
    const recovery =
      window.NovaWatchRecovery?.createRecoveryState?.() || null;
    state.playerLoading = false;
    state.playerError = '';
    state.playerProxyFallback = false;

    const saveCurrent = () => {
      if (!video.duration || video.currentTime < 1) return;
      data
        .saveProgress({
          key: progressKey,
          position: video.currentTime,
          duration: video.duration,
        })
        .catch(() => {});
      data
        .saveHistory({
          id: `${player.item.sourceKey}_${player.item.vodId}`,
          sourceKey: player.item.sourceKey,
          sourceName: player.source.name,
          sourceUrl: player.source.url,
          vodId: player.item.vodId,
          title: player.title,
          pic: player.pic,
          episodeIndex: player.index,
          totalEpisodes: player.episodes.length,
          position: video.currentTime,
          duration: video.duration,
        })
        .catch(() => {});
    };

    data
      .progress(progressKey)
      .then((entry) => {
        if (entry?.position > 0) video.currentTime = entry.position;
      })
      .catch(() => {});

    const play = async (candidate, proxied) => {
      state.playerProxyFallback = proxied;
      if (!candidate) {
        state.playerError = '没有可用的播放地址';
        paint();
        return;
      }
      if (
        state.adFilter &&
        window.NovaWatchPlaylist &&
        /\.m3u8(?:$|\?)/i.test(candidate)
      ) {
        try {
          const manifestResponse = await fetch(candidate, {
            credentials: 'same-origin',
          });
          if (manifestResponse.ok) {
            const filtered =
              window.NovaWatchPlaylist.filterAndRewritePlaylist(
                await manifestResponse.text(),
                candidate,
                { proxy: true, adFilter: true },
              );
            if (playlistBlobUrl) URL.revokeObjectURL(playlistBlobUrl);
            playlistBlobUrl = URL.createObjectURL(
              new Blob([filtered], {
                type: 'application/vnd.apple.mpegurl',
              }),
            );
            candidate = playlistBlobUrl;
            proxied = true;
          }
        } catch {
          // A filtering failure falls back to the original stream.
        }
      }
      if (!/\.m3u8(?:$|\?)/i.test(candidate) && !proxied) {
        video.src = candidate;
        video.play().catch(() => {});
        return;
      }
      if (window.Hls?.isSupported()) {
        hlsPlayer = new window.Hls({
          enableWorker: true,
          lowLatencyMode: false,
        });
        hlsPlayer.loadSource(candidate);
        hlsPlayer.attachMedia(video);
        hlsPlayer.on(window.Hls.Events.MANIFEST_PARSED, () => {
          const select = $('[data-watch-quality-level]');
          if (select && hlsPlayer?.levels?.length) {
            select.innerHTML =
              '<option value="auto">自动</option>' +
              hlsPlayer.levels
                .map(
                  (level, index) =>
                    `<option value="${index}">${level.height ? `${level.height}P` : `${Math.round((level.bitrate || 0) / 1000)}K`}</option>`,
                )
                .join('');
          }
          video.play().catch(() => {});
        });
        hlsPlayer.on(window.Hls.Events.ERROR, (_event, payload) => {
          if (!payload?.fatal) return;
          const kind =
            payload.type === window.Hls.ErrorTypes.MEDIA_ERROR
              ? 'media'
              : payload.type === window.Hls.ErrorTypes.NETWORK_ERROR
                ? 'network'
                : 'format';
          recovery?.markFailure(kind);
          const decision = window.NovaWatchRecovery?.decidePlaybackAction(
            kind,
            {
              networkAttempts: recovery?.networkAttempts || 0,
              mediaAttempts: recovery?.mediaAttempts || 0,
              proxied,
            },
          ) || { action: 'switchSource', delayMs: 0 };
          if (decision.action === 'retry') {
            hlsPlayer?.destroy();
            hlsPlayer = null;
            window.setTimeout(() => {
              play(candidate, proxied).catch(() => {});
            }, decision.delayMs);
            return;
          }
          if (decision.action === 'proxy' && !proxied) {
            hlsPlayer?.destroy();
            hlsPlayer = null;
            play(`/api/v1/life/watch/proxy?url=${encodeURIComponent(url)}`, true).catch(
              () => {},
            );
            return;
          }
          if (decision.action === 'recoverMedia' && hlsPlayer) {
            hlsPlayer.recoverMediaError();
            return;
          }
          if (decision.action === 'swapAudio' && hlsPlayer) {
            hlsPlayer.swapAudioCodec();
            hlsPlayer.recoverMediaError();
            return;
          }
          state.playerError =
            kind === 'format'
              ? '播放格式不受支持，请切换资源'
              : '播放链路多次恢复失败，请切换资源';
          paint();
        });
      } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
        video.src = candidate;
        video.play().catch(() => {});
      } else {
        state.playerError = '当前浏览器不支持 HLS 播放';
        paint();
      }
    };

    play(url, false).catch(() => {
      state.playerError = '播放列表加载失败，请切换资源';
      paint();
    });
    video.playbackRate = Number(state.playbackRate || 1);
    window.NovaWatchVolume?.attachVolumeBoost(video, state.volumeBoost);
    const detachTouch = window.NovaWatchTouch?.attachLongPress(video, {
      holdMs: 800,
      rate: 3,
    });
    video.addEventListener('loadedmetadata', () => {
      data
        .progress(progressKey)
        .then((entry) => {
          if (entry?.position > 0 && entry.position < video.duration - 3) {
            video.currentTime = entry.position;
          }
        })
        .catch(() => {});
    });
    video.addEventListener('timeupdate', () => {
      recovery?.markHealthy(Date.now());
      const skip = window.NovaWatchSkipMarks?.activeSkipSegment(
        state.skipMark,
        video.currentTime,
        video.duration || 0,
      );
      if (skip && state.adFilter !== false) {
        const skipAt = Number(video.dataset.watchSkipAt || -1);
        if (Math.abs(skipAt - video.currentTime) > 1) {
          video.dataset.watchSkipAt = String(video.currentTime);
          if (skip.type === 'ending') {
            video.currentTime = Math.max(0, (video.duration || 0) - 0.2);
          } else {
            const [, end] =
              window.NovaWatchSkipMarks.segmentBounds(
                skip,
                video.duration || 0,
              ) || [];
            if (Number.isFinite(end)) video.currentTime = end;
          }
        }
      }
      const now = Date.now();
      const last = Number(video.dataset.watchSavedAt || 0);
      if (now - last < 5000) return;
      video.dataset.watchSavedAt = String(now);
      const bar = $('[data-watch-mini-progress]');
      if (bar && video.duration) {
        bar.style.width = `${Math.min(100, (video.currentTime / video.duration) * 100)}%`;
      }
      saveCurrent();
    });
    video.addEventListener('pause', saveCurrent);
    video.addEventListener('ended', () => {
      saveCurrent();
      if (!state.autoplayNext || !state.player) return;
      if (state.player.index < state.player.episodes.length - 1) {
        const nextIndex = state.player.index + 1;
        const entry = state.player.item;
        const detail = state.player.detail;
        playItem(entry, nextIndex, detail).catch(() => {});
      }
    });
    paint();
  }

  async function changeEpisode(index) {
    const player = state.player;
    if (!player || index < 0 || index >= player.episodes.length) return;
    const item = player.item;
    const detail = player.detail;
    await playItem(item, index, detail);
  }

  async function openSwitchSources() {
    const player = state.player;
    if (!player) return;
    state.switchOpen = true;
    state.switchLoading = true;
    state.switchItems = [];
    state.switchQuality = {};
    paint();
    try {
      const payload = await data.search(player.title, selectedSources());
      const items = Array.isArray(payload.list) ? payload.list : [];
      const quality = await data.quality(items).catch(() => []);
      state.switchQuality = Object.fromEntries(
        quality.map((item) => [item.source_id, item]),
      );
      state.switchItems = window.NovaWatchQuality
        ? window.NovaWatchQuality.sortQualitySources(items, quality)
        : items;
    } catch (error) {
      toast(error?.message || '换源搜索失败');
    } finally {
      state.switchLoading = false;
      paint();
    }
  }

  async function switchToSource(key) {
    const item = state.switchItems.find((entry) => itemKey(entry) === key);
    const player = state.player;
    if (!item || !player) return;
    const index = player.index;
    state.switchOpen = false;
    await playItem(item, index);
  }

  async function loadHistory() {
    state.historyLoading = true;
    paint();
    try {
      state.historyItems = await data.history();
    } catch (error) {
      toast(error?.message || '读取观看记录失败');
      state.historyItems = [];
    } finally {
      state.historyLoading = false;
      paint();
    }
  }

  async function openHistoryEntry(id) {
    const entry = state.historyItems.find((item) => item.id === id);
    if (!entry) return;
    const source = state.sources.find((item) => item.key === entry.sourceKey);
    if (!source) {
      toast('这条记录的数据源已不存在');
      return;
    }
    const item = {
      sourceKey: entry.sourceKey,
      sourceName: entry.sourceName || source.name,
      sourceUrl: entry.sourceUrl || source.url,
      vodId: entry.vodId,
      name: entry.title,
      pic: entry.pic || '',
    };
    await playItem(item, entry.episodeIndex || 0);
  }

  async function removeHistoryEntry(id) {
    await data.removeHistory(id);
    state.historyItems = state.historyItems.filter((item) => item.id !== id);
    paint();
  }

  async function loadLive(index = 0) {
    const source = state.liveSources[index];
    if (!source) {
      state.liveChannels = [];
      state.liveGroups = [];
      return;
    }
    state.liveSourceIndex = index;
    state.liveLoading = true;
    state.liveError = '';
    paint();
    try {
      const payload = await data.livePlaylist(source.url);
      state.liveChannels = Array.isArray(payload.channels) ? payload.channels : [];
      state.liveGroups = Array.isArray(payload.groups) ? payload.groups : [];
      state.liveGroup = '';
      state.liveFilter = '';
    } catch (error) {
      state.liveError = error?.message || '直播源读取失败';
      state.liveChannels = [];
      state.liveGroups = [];
    } finally {
      state.liveLoading = false;
      paint();
    }
  }

  function startLive(url) {
    const channel = state.liveChannels.find((entry) => entry.url === url);
    if (!channel) return;
    destroyPlayer();
    state.livePlayer = channel;
    state.liveEpg = null;
    const epgUrl = state.liveSources[state.liveSourceIndex]?.epg;
    if (epgUrl && (channel.tvgId || channel.id)) {
      data
        .liveEpg(epgUrl, channel.tvgId || channel.id)
        .then((payload) => {
          state.liveEpg = payload;
          paint();
        })
        .catch(() => {});
    }
    data
      .recordLiveRecent({
        url: channel.url,
        id: channel.id,
        name: channel.name,
        logo: channel.logo || '',
        group: channel.group || '',
        tvgId: channel.tvgId || '',
        source_url: state.liveSources[state.liveSourceIndex]?.url || '',
      })
      .catch(() => {});
    paint();
    mountLiveMedia(channel.url);
  }

  function mountLiveMedia(url) {
    const video = $('[data-watch-live-video]');
    if (!video) return;
    const overlay = video.parentElement?.querySelector('.watch-player-overlay');
    const transport = window.NovaWatchLiveTransport;
    if (transport?.isFlvUrl(url)) {
      if (!window.mpegts?.isSupported()) {
        if (overlay) {
          overlay.classList.add('is-error');
          overlay.innerHTML = '<strong>当前浏览器不支持 HTTP-FLV</strong>';
        }
        return;
      }
      const playFlv = (candidate, proxied) => {
        flvPlayer = window.mpegts.createPlayer(
          {
            type: 'flv',
            url: candidate,
            isLive: true,
            cors: true,
          },
          {
            enableStashBuffer: false,
            stashInitialSize: 128,
            lazyLoad: false,
          },
        );
        flvPlayer.attachMediaElement(video);
        flvPlayer.on(window.mpegts.Events.ERROR, (type, detail) => {
          if (!proxied) {
            try {
              flvPlayer.pause();
              flvPlayer.unload();
              flvPlayer.detachMediaElement();
              flvPlayer.destroy();
            } catch {
              // Continue with the single proxy retry.
            }
            flvPlayer = null;
            playFlv(transport.liveProxyUrl(url), true);
            return;
          }
          if (overlay) {
            overlay.classList.add('is-error');
            overlay.innerHTML = `<strong>直播中断</strong><p>${String(detail || type || 'FLV 流不可用')}</p>`;
          }
        });
        flvPlayer.load();
        video.play().catch(() => {});
        overlay?.remove();
      };
      playFlv(url, false);
      return;
    }
    const play = (candidate, proxied) => {
      if (window.Hls?.isSupported()) {
        hlsPlayer = new window.Hls({ lowLatencyMode: true });
        hlsPlayer.loadSource(candidate);
        hlsPlayer.attachMedia(video);
        hlsPlayer.on(window.Hls.Events.MANIFEST_PARSED, () => {
          overlay?.remove();
          video.play().catch(() => {});
        });
        hlsPlayer.on(window.Hls.Events.ERROR, (_event, payload) => {
          if (!payload?.fatal) return;
          if (!proxied) {
            hlsPlayer?.destroy();
            hlsPlayer = null;
            play(
              `/api/v1/life/watch/live/stream?url=${encodeURIComponent(url)}`,
              true,
            );
          } else {
            overlay?.classList.add('is-error');
            if (overlay) overlay.innerHTML = '<strong>直播中断</strong><p>切换其他频道后重试。</p>';
          }
        });
      } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
        video.src = candidate;
        video.play().catch(() => {});
        overlay?.remove();
      } else {
        if (overlay) overlay.innerHTML = '<strong>当前浏览器不支持 HLS</strong>';
      }
    };
    play(url, false);
  }

  async function handleClick(event) {
    const root = event.target.closest('[data-watch-shell]');
    if (!root) return;
    const category = event.target.closest('[data-watch-category-index]');
    if (category) {
      const index = Number(category.dataset.watchCategoryIndex);
      const selected = state.doubanCategories[index];
      if (!selected) return;
      state.activeCategory = index;
      state.recommendationSource = 'douban';
      state.recommendations = [];
      state.recommendationsError = '';
      paint();
      try {
        const payload = await data.recommendations(
          selected.type === 'movie' ? 'movie' : 'tv',
          'douban',
          { tag: selected.tag },
        );
        state.recommendations = payload.items || [];
      } catch (error) {
        state.recommendationsError =
          error?.message || '自定义栏目加载失败';
      }
      paint();
      return;
    }
    const categoryDelete = event.target.closest('[data-watch-category-delete]');
    if (categoryDelete) {
      state.doubanCategories.splice(
        Number(categoryDelete.dataset.watchCategoryDelete),
        1,
      );
      state.activeCategory = -1;
      await data.savePreferences({
        douban_categories: state.doubanCategories,
      });
      paint();
      return;
    }
    const searchHistory = event.target.closest(
      'button[data-watch-search-history]',
    );
    if (searchHistory) {
      await runSearch(searchHistory.dataset.watchSearchHistory);
      return;
    }
    if (event.target.closest('[data-watch-search-history-clear]')) {
      await data.clearSearchHistory();
      state.searchHistory = [];
      paint();
      return;
    }
    const tab = event.target.closest('[data-watch-tab]');
    if (tab) {
      state.tab = tab.dataset.watchTab;
      paint();
      if (state.tab === 'live' && state.liveSources.length) {
        loadLive(state.liveSourceIndex || 0).catch(() => {});
      } else if (state.tab === 'history') {
        loadHistory().catch(() => {});
      }
      return;
    }
    if (event.target.closest('[data-watch-sources]')) {
      state.sourceModal = true;
      paint();
      return;
    }
    if (event.target.closest('button[data-watch-theme]')) {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      localStorage.setItem('novaflow.watch.theme', state.theme);
      paint();
      return;
    }
    if (event.target.closest('[data-watch-about]')) {
      state.aboutOpen = true;
      paint();
      return;
    }
    const migrateLegacy = event.target.closest('[data-watch-migrate-legacy]');
    if (migrateLegacy) {
      migrateLegacy.disabled = true;
      try {
        const result = await data.migrateLegacyShows();
        state.favoritesItems = await data.favorites();
        toast(
          result.migrated
            ? `已导入 ${result.migrated} 部旧片单`
            : '旧片单已经导入，无需重复迁移',
        );
        paint();
      } catch (error) {
        migrateLegacy.disabled = false;
        toast(error?.message || '旧片单导入失败');
      }
      return;
    }
    if (event.target.closest('[data-watch-config-export]')) {
      const payload = await data.exportConfig();
      payload.exported_at = new Date().toISOString();
      payload.subscriptionUrls = state.subscriptionUrls;
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: 'application/json',
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `novaflow-watch-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      return;
    }
    const close = event.target.closest('[data-watch-close]');
    if (close) {
      if (close.dataset.watchClose === 'detail') state.detailOpen = false;
      if (close.dataset.watchClose === 'sources') state.sourceModal = false;
      if (close.dataset.watchClose === 'switch') state.switchOpen = false;
      if (close.dataset.watchClose === 'about') state.aboutOpen = false;
      paint();
      return;
    }
    if (event.target.closest('[data-watch-live-add]')) {
      state.sourceModal = true;
      paint();
      return;
    }
    const favorite = event.target.closest('[data-watch-favorite]');
    if (favorite) {
      event.stopPropagation();
      const url = favorite.dataset.watchFavorite;
      const selected = !state.favorites.includes(url);
      state.favorites = selected
        ? [...state.favorites, url]
        : state.favorites.filter((item) => item !== url);
      const channel = state.liveChannels.find((item) => item.url === url);
      if (channel) {
        await data.saveLiveFavorite(channel, selected);
        notifyWatchChange();
      }
      paint();
      return;
    }
    const favoriteSearch = event.target.closest('[data-watch-favorite-search]');
    if (favoriteSearch) {
      state.tab = 'discover';
      await runSearch(favoriteSearch.dataset.watchFavoriteSearch);
      return;
    }
    const favoriteShare = event.target.closest('[data-watch-favorite-share]');
    if (favoriteShare) {
      const item = state.favoritesItems.find(
        (entry) => entry.id === favoriteShare.dataset.watchFavoriteShare,
      );
      if (item) await copyShareText(item);
      return;
    }
    const favoriteRemove = event.target.closest('[data-watch-favorite-remove]');
    if (favoriteRemove) {
      await data.deleteFavorite(favoriteRemove.dataset.watchFavoriteRemove);
      state.favoritesItems = state.favoritesItems.filter(
        (item) => item.id !== favoriteRemove.dataset.watchFavoriteRemove,
      );
      paint();
      return;
    }
    if (event.target.closest('[data-watch-detail-favorite]')) {
      const item = state.detailItem;
      if (!item) return;
      const info = state.detail?.videoInfo || {};
      await data.saveFavorite({
        title: item.name,
        cover: item.pic || info.cover || '',
        description: info.desc || '',
        type_name: item.typeName || info.typeName || '',
        year: item.year || info.year || '',
        region: item.area || info.area || '',
        remarks: item.remarks || info.remarks || '',
        source_id: item.sourceKey || '',
        vod_id: item.vodId || '',
      });
      state.favoritesItems = await data.favorites();
      toast('已收藏');
      paint();
      return;
    }
    if (event.target.closest('[data-watch-detail-share]')) {
      const item = state.detailItem;
      const info = state.detail?.videoInfo || {};
      await copyShareText({
        name: item?.name,
        typeName: item?.typeName || info.typeName,
        year: item?.year || info.year,
        area: item?.area || info.area,
        remarks: item?.remarks || info.remarks,
      });
      return;
    }
    const liveSource = event.target.closest('[data-watch-live-source]');
    if (liveSource) {
      await loadLive(Number(liveSource.dataset.watchLiveSource));
      return;
    }
    const liveProbeButton = event.target.closest('[data-watch-live-probe]');
    if (liveProbeButton) {
      liveProbeButton.disabled = true;
      liveProbeButton.textContent = '测活中';
      try {
        const payload = await data.liveProbe(state.liveChannels);
        state.liveProbes = Object.fromEntries(
          (payload.items || []).map((item) => {
            const channel = state.liveChannels.find(
              (entry) => entry.id === item.id,
            );
            return [channel?.url || item.id, item];
          }),
        );
        paint();
      } catch (error) {
        toast(error?.message || '直播测活失败');
      }
      return;
    }
    const liveGroup = event.target.closest('[data-watch-live-group]');
    if (liveGroup) {
      state.liveGroup = liveGroup.dataset.watchLiveGroup || '';
      paint();
      return;
    }
    const livePlay = event.target.closest('[data-watch-live-play]');
    if (livePlay) {
      startLive(livePlay.dataset.watchLivePlay);
      return;
    }
    const liveEdit = event.target.closest('[data-watch-live-edit]');
    if (liveEdit) {
      const source = state.liveSources[Number(liveEdit.dataset.watchLiveEdit)];
      if (!source?.id) return;
      const name = window.prompt('直播源名称', source.name || '');
      if (name === null) return;
      const epg = window.prompt('XMLTV 节目单地址（留空表示不使用）', source.epg || '');
      if (epg === null) return;
      const updated = await data.updateLiveSource(source.id, {
        name: name.trim() || source.name,
        epg: epg.trim(),
      });
      source.name = updated.name || source.name;
      source.epg = updated.epg_url || '';
      paint();
      toast('直播源已更新');
      return;
    }
    const liveRemove = event.target.closest('[data-watch-live-remove]');
    if (liveRemove) {
      const index = Number(liveRemove.dataset.watchLiveRemove);
      const source = state.liveSources[index];
      state.deletedLiveSource = source || null;
      if (source?.id) await data.deleteLiveSource(source.id);
      state.liveSources = state.liveSources.filter((_, itemIndex) => itemIndex !== index);
      state.liveChannels = [];
      state.liveGroups = [];
      paint();
      toast('直播源已移除');
      return;
    }
    if (event.target.closest('[data-watch-live-undo]')) {
      if (!state.deletedLiveSource) return;
      await data.saveLiveSource(state.deletedLiveSource);
      state.deletedLiveSource = null;
      state.liveSources = (await data.state()).liveSources;
      paint();
      toast('直播源已恢复');
      return;
    }
    const historyOpen = event.target.closest('[data-watch-history-open]');
    if (historyOpen) {
      await openHistoryEntry(historyOpen.dataset.watchHistoryOpen);
      return;
    }
    const historyRemove = event.target.closest('[data-watch-history-remove]');
    if (historyRemove) {
      await removeHistoryEntry(historyRemove.dataset.watchHistoryRemove);
      return;
    }
    const skipSet = event.target.closest('[data-watch-skip-set]');
    if (skipSet) {
      const video = $('[data-watch-video]');
      const current = Number(video?.currentTime || 0);
      const duration = Number(video?.duration || 0);
      const mark = state.skipMark || { enabled: true, segments: [] };
      mark.segments ||= [];
      const type = skipSet.dataset.watchSkipSet;
      if (type === 'middle-start') {
        state.skipPendingStart = current;
        toast(`中段起点 ${formatClock(current)}`);
      } else if (type === 'middle-end' && state.skipPendingStart != null) {
        mark.segments.push({
          type: 'middle',
          start: state.skipPendingStart,
          end: current,
        });
        state.skipPendingStart = null;
      } else if (type === 'opening') {
        mark.segments = mark.segments.filter((item) => item.type !== 'opening');
        mark.segments.push({ type: 'opening', start: 0, end: current });
      } else if (type === 'ending') {
        mark.segments = mark.segments.filter((item) => item.type !== 'ending');
        mark.segments.push({
          type: 'ending',
          endingTail: Math.max(0, duration - current),
        });
      }
      state.skipMark = await data.saveSkipMark(state.player.title, mark);
      paint();
      notifyWatchChange();
      return;
    }
    const skipRemove = event.target.closest('[data-watch-skip-remove]');
    if (skipRemove) {
      const mark = state.skipMark || { enabled: true, segments: [] };
      mark.segments.splice(Number(skipRemove.dataset.watchSkipRemove), 1);
      state.skipMark = await data.saveSkipMark(state.player.title, mark);
      paint();
      notifyWatchChange();
      return;
    }
    const switchItem = event.target.closest('[data-watch-switch-item]');
    if (switchItem) {
      await switchToSource(switchItem.dataset.watchSwitchItem);
      return;
    }
    if (event.target.closest('[data-watch-switch-source]')) {
      await openSwitchSources();
      return;
    }
    const playButton = event.target.closest('[data-watch-play]');
    if (playButton) {
      await playItem(state.detailItem, Number(playButton.dataset.watchPlay), state.detail);
      return;
    }
    const playerEpisode = event.target.closest('[data-watch-player-episode]');
    if (playerEpisode) {
      await changeEpisode(Number(playerEpisode.dataset.watchPlayerEpisode));
      return;
    }
    if (event.target.closest('[data-watch-prev-episode]')) {
      await changeEpisode((state.player?.index || 0) - 1);
      return;
    }
    const downloadPause = event.target.closest('[data-watch-download-pause]');
    if (downloadPause) {
      const controller = state.downloadController;
      if (!controller) return;
      state.downloadPaused = !state.downloadPaused;
      if (state.downloadPaused) controller.pause();
      else controller.resume();
      downloadPause.textContent = state.downloadPaused ? '继续' : '暂停';
      return;
    }
    if (event.target.closest('[data-watch-download-cancel]')) {
      state.downloadController?.cancel();
      state.downloadProgress = '正在取消下载...';
      const label = $('[data-watch-download-label]');
      if (label) label.textContent = state.downloadProgress;
      return;
    }
    if (event.target.closest('[data-watch-download-current]')) {
      const player = state.player;
      if (!player) return;
      let mediaUrl = player.episodes[player.index] || '';
      if (!mediaUrl) return;
      if (
        state.downloadProxy &&
        !mediaUrl.startsWith('/api/v1/life/watch/proxy')
      ) {
              mediaUrl = `/api/v1/life/watch/proxy?url=${encodeURIComponent(mediaUrl)}`;
      }
      state.downloadProgress = '准备下载...';
      state.downloadPaused = false;
      const controller =
        window.NovaWatchDownload?.createDownloadController?.() || null;
      state.downloadController = controller;
      paint();
      try {
        const result = await window.NovaWatchDownload.downloadHls({
          manifestUrl: mediaUrl,
          title: `${player.title} 第${player.index + 1}集`,
          format: state.downloadFormat,
          controller,
          adFilter: state.adFilter,
          skipSegments: state.skipMark?.segments || [],
          onProgress: ({ percent, bytesPerSecond }) => {
            state.downloadProgress =
              `下载中 ${percent}% · ${formatSpeed(bytesPerSecond)}`;
            const label = $('[data-watch-download-label]');
            if (label) label.textContent = state.downloadProgress;
          },
        });
        state.downloadProgress = `已保存 ${result.name || ''}`;
        toast('下载完成');
      } catch (error) {
        if (error?.name === 'AbortError') {
          state.downloadProgress = '下载已取消';
          toast('下载已取消');
        } else {
          state.downloadProgress = `下载失败：${error?.message || '未知错误'}`;
          toast(error?.message || '下载失败');
        }
      } finally {
        state.downloadController = null;
        state.downloadPaused = false;
        paint();
      }
      return;
    }
    if (event.target.closest('[data-watch-next-episode]')) {
      await changeEpisode((state.player?.index || 0) + 1);
      return;
    }
    const recommend = event.target.closest('[data-watch-recommend]');
    if (recommend) {
      await runSearch(recommend.dataset.watchRecommend);
      return;
    }
    const sourceRow = event.target.closest('[data-watch-detail-open]');
    if (sourceRow) {
      await openDetail(findResult(sourceRow.dataset.watchDetailOpen));
      return;
    }
    const groupButton = event.target.closest('[data-watch-open-group]');
    if (groupButton) {
      const group = groupFor(groupButton.dataset.watchOpenGroup);
      if (!group) return;
      if (group.items.length > 1) {
        if (state.expanded.has(group.key)) state.expanded.delete(group.key);
        else state.expanded.add(group.key);
        paint();
      } else {
        await openDetail(group.items[0]);
      }
      return;
    }
    const sourceToggle = event.target.closest('[data-watch-source-toggle]');
    if (sourceToggle) {
      await data.updateSource(sourceToggle.dataset.watchSourceToggle, {
        enabled: sourceToggle.checked,
        selected: sourceToggle.checked,
      });
      state.sources = (await data.state()).sources;
      notifyWatchChange();
      paint();
      return;
    }
    const sourceEdit = event.target.closest('[data-watch-source-edit]');
    if (sourceEdit) {
      state.editSource = state.sources.find(
        (source) => source.key === sourceEdit.dataset.watchSourceEdit,
      ) || null;
      paint();
      return;
    }
    const bulk = event.target.closest('[data-watch-source-bulk]');
    if (bulk) {
      const enabled = bulk.dataset.watchSourceBulk === 'enable';
      for (const source of state.sources) {
        await data.updateSource(source.key, { enabled, selected: enabled });
      }
      state.sources = (await data.state()).sources;
      notifyWatchChange();
      paint();
      return;
    }
    const liveBulk = event.target.closest('[data-watch-live-bulk]');
    if (liveBulk) {
      const enabled = liveBulk.dataset.watchLiveBulk === 'enable';
      for (const source of state.liveSources) {
        if (!source.id) continue;
        await data.updateLiveSource(source.id, {
          enabled,
          selected: enabled,
        });
        source.enabled = enabled;
        source.selected = enabled;
      }
      paint();
      toast(enabled ? '直播源已全部启用' : '直播源已全部停用');
      return;
    }
    const sourceRemove = event.target.closest('[data-watch-source-remove]');
    if (sourceRemove) {
      const deleted = await data.deleteSource(
        sourceRemove.dataset.watchSourceRemove,
      );
      state.deletedSource = deleted.source || null;
      state.sources = (await data.state()).sources;
      notifyWatchChange();
      paint();
      toast('数据源已移除');
      return;
    }
    if (event.target.closest('[data-watch-source-undo]')) {
      if (!state.deletedSource) return;
      await data.restoreSource(state.deletedSource);
      state.deletedSource = null;
      state.sources = (await data.state()).sources;
      paint();
      toast('点播源已恢复');
      return;
    }
    const sourceTest = event.target.closest('[data-watch-source-test]');
    if (sourceTest) {
      const source = state.sources.find(
        (entry) => entry.key === sourceTest.dataset.watchSourceTest,
      );
      if (!source) return;
      sourceTest.disabled = true;
      sourceTest.textContent = '检测中';
      try {
        const result = await data.testSource(source.url);
        toast(
          result.ok
            ? `${source.name} 可用 · ${result.latency_ms || 0}ms`
            : `${source.name} 不可用 · ${result.error || '请求失败'}`,
        );
      } catch (error) {
        toast(error?.message || '数据源检测失败');
      } finally {
        sourceTest.disabled = false;
        sourceTest.textContent = '测活';
      }
      return;
    }
    const action = event.target.closest('[data-watch-action]')?.dataset.watchAction;
    if (action === 'refresh-service') {
      await refreshService();
    } else if (action === 'retry-search') {
      await runSearch(state.query);
    } else if (action === 'retry-detail') {
      await openDetail(state.detailItem);
    } else if (action === 'reverse-episodes') {
      state.detailReversed = !state.detailReversed;
      paint();
    } else if (action === 'close-player') {
      destroyPlayer();
      state.player = null;
      state.playerError = '';
      paint();
    } else if (action === 'close-live-player') {
      destroyPlayer();
      state.livePlayer = null;
      paint();
    } else if (action === 'retry-live') {
      await loadLive(state.liveSourceIndex || 0);
    } else if (action === 'clear-history') {
      if (!window.confirm('清空全部观看记录？播放进度保留。')) return;
      await data.clearHistory();
      state.historyItems = [];
      notifyWatchChange();
      paint();
      toast('观看历史已清空');
    } else if (action === 'toggle-skip-panel') {
      state.skipPanelOpen = !state.skipPanelOpen;
      paint();
    } else if (action === 'cancel-source-edit') {
      state.editSource = null;
      paint();
    } else if (action === 'refresh-subscription') {
      const url = event.target.closest('[data-watch-action]')?.dataset.url;
      if (!url) return;
      const payload = await data.importSourceList(url);
      await upsertSources(payload.sources || []);
      await addLiveSources(payload.liveSources || []);
      state.subscriptionStats = payload.stats || null;
      paint();
      toast('订阅已刷新');
      notifyWatchChange();
    } else if (action === 'delete-subscription') {
      const url = event.target.closest('[data-watch-action]')?.dataset.url;
      state.subscriptionUrls = state.subscriptionUrls.filter((item) => item !== url);
      await data.savePreferences({ subscription_urls: state.subscriptionUrls });
      paint();
    } else if (action === 'toggle-live-favorites') {
      state.liveFavoritesOnly = !state.liveFavoritesOnly;
      paint();
    } else if (action === 'export-live') {
      const blob = await data.exportLive(state.liveChannels);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'novaflow-live.m3u';
      anchor.click();
      URL.revokeObjectURL(url);
    }
  }

  async function handleSubmit(event) {
    const root = event.target.closest('[data-watch-shell]');
    if (!root) return;
    if (event.target.matches('[data-watch-search]')) {
      event.preventDefault();
      await runSearch(new FormData(event.target).get('query'));
      return;
    }
    if (event.target.matches('[data-watch-source-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target).entries());
      if (!/^https?:\/\//i.test(String(values.url || '').trim())) {
        toast('请输入有效的点播接口地址');
        return;
      }
      if (state.editSource) {
        await data.updateSource(state.editSource.key, {
          name: values.name,
          api_url: String(values.url || '').trim(),
          detail_url: String(values.detail || '').trim(),
        });
      } else {
        await data.saveSource({
          name: values.name,
          url: values.url,
          detail: values.detail,
          enabled: true,
        });
      }
      state.sources = (await data.state()).sources;
      state.editSource = null;
      notifyWatchChange();
      event.target.reset();
      paint();
      toast('点播源已添加');
      return;
    }
    if (event.target.matches('[data-watch-import-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target).entries());
      const button = event.target.querySelector('button[type="submit"]');
      button.disabled = true;
      button.textContent = '导入中';
      try {
        const payload = await data.importSourceList(String(values.url || '').trim());
        const sources = Array.isArray(payload.sources) ? payload.sources : [];
        const lives = Array.isArray(payload.liveSources) ? payload.liveSources : [];
        const subscriptionUrl = String(values.url || '').trim();
        if (
          subscriptionUrl &&
          !state.subscriptionUrls.includes(subscriptionUrl)
        ) {
          state.subscriptionUrls.push(subscriptionUrl);
          await data.savePreferences({
            subscription_urls: state.subscriptionUrls,
          });
        }
        state.subscriptionStats = payload.stats || null;
        await upsertSources(sources);
        await addLiveSources(lives);
        notifyWatchChange();
        event.target.reset();
        paint();
        toast(`已导入 ${sources.length} 个点播源、${lives.length} 个直播源`);
      } catch (error) {
        toast(error?.message || '订阅导入失败');
      } finally {
        button.disabled = false;
        button.textContent = '导入';
      }
      return;
    }
    if (event.target.matches('[data-watch-live-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target).entries());
      const url = String(values.url || '').trim();
      if (!/^https?:\/\//i.test(url)) {
        toast('请输入有效的 M3U 地址');
        return;
      }
      await addLiveSources([
        {
          name: String(values.name || new URL(url).hostname),
          url,
          epg: String(values.epg || ''),
        },
      ]);
      event.target.reset();
      paint();
      toast('直播源已添加');
      return;
    }
    if (event.target.matches('[data-watch-category-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target).entries());
      const tag = String(values.tag || '').trim().slice(0, 40);
      if (!tag) return;
      const category = {
        type: values.type === 'movie' ? 'movie' : 'tv',
        tag,
      };
      if (
        !state.doubanCategories.some(
          (item) => item.type === category.type && item.tag === category.tag,
        )
      ) {
        state.doubanCategories.push(category);
        state.doubanCategories = state.doubanCategories.slice(0, 20);
        await data.savePreferences({
          douban_categories: state.doubanCategories,
        });
      }
      event.target.reset();
      paint();
      toast('自定义栏目已保存');
    }
  }

  function handleChange(event) {
    const liveToggle = event.target.closest('[data-watch-live-toggle]');
    if (liveToggle) {
      const source =
        state.liveSources[Number(liveToggle.dataset.watchLiveToggle)];
      if (!source?.id) return;
      const enabled = liveToggle.checked;
      data
        .updateLiveSource(source.id, { enabled, selected: enabled })
        .then(() => {
          source.enabled = enabled;
          source.selected = enabled;
          toast(enabled ? '直播源已启用' : '直播源已停用');
        })
        .catch(() => {
          liveToggle.checked = !enabled;
          toast('直播源状态更新失败');
        });
      return;
    }
    const recommendation = event.target.closest(
      '[data-watch-recommendation-source]',
    );
    if (recommendation) {
      state.recommendationSource = recommendation.value;
      state.activeCategory = -1;
      data
        .savePreferences({
          recommendation_source: state.recommendationSource,
          recommendation_source_touched: true,
        })
        .then(() =>
          data.recommendations('tv', state.recommendationSource),
        )
        .then((payload) => {
          state.recommendations = payload.items || [];
          paint();
        })
        .catch(() => toast('推荐内容加载失败'));
      return;
    }
    const imageMode = event.target.closest('[data-watch-image-mode]');
    if (imageMode) {
      state.imageMode = imageMode.value;
      data
        .savePreferences({
          image_proxy_mode: state.imageMode,
          image_proxy_mode_touched: true,
        })
        .catch(() => {});
      return;
    }
    const customImageProxy = event.target.closest(
      '[data-watch-custom-image-proxy]',
    );
    if (customImageProxy) {
      state.customImageProxy = customImageProxy.value.trim();
      data
        .savePreferences({ custom_image_proxy: state.customImageProxy })
        .catch(() => {});
      return;
    }
    const liveSort = event.target.closest('[data-watch-live-sort]');
    if (liveSort) {
      state.liveSort = liveSort.value;
      paint();
      return;
    }
    const skipEnabled = event.target.closest('[data-watch-skip-enabled]');
    if (skipEnabled) {
      const mark = state.skipMark || { enabled: true, segments: [] };
      mark.enabled = skipEnabled.checked;
      state.skipMark = mark;
      data
        .saveSkipMark(state.player.title, mark)
        .catch(() => toast('跳过设置保存失败'));
      return;
    }
    const adFilter = event.target.closest('[data-watch-ad-filter]');
    if (adFilter) {
      state.adFilter = adFilter.checked;
      data.savePreferences({ ad_filter: adFilter.checked }).catch(() => {});
      return;
    }
    const rate = event.target.closest('[data-watch-rate]');
    if (rate) {
      state.playbackRate = Number(rate.value || 1);
      const video = $('[data-watch-video]');
      if (video) video.playbackRate = state.playbackRate;
      return;
    }
    const downloadFormat = event.target.closest('[data-watch-download-format]');
    if (downloadFormat) {
      state.downloadFormat = downloadFormat.value;
      return;
    }
    const downloadProxy = event.target.closest('[data-watch-download-proxy]');
    if (downloadProxy) {
      state.downloadProxy = downloadProxy.checked;
      return;
    }
    const quality = event.target.closest('[data-watch-quality-level]');
    if (quality) {
      if (hlsPlayer) {
        hlsPlayer.currentLevel =
          quality.value === 'auto' ? -1 : Number(quality.value);
      }
      return;
    }
    const volume = event.target.closest('[data-watch-volume-boost]');
    if (volume) {
      state.volumeBoost = volume.checked;
      data
        .savePreferences({ volume_boost: volume.checked })
        .catch(() => {});
      if (volume.checked) {
        const video = $('[data-watch-video]');
        if (video) window.NovaWatchVolume?.attachVolumeBoost(video, true);
      } else {
        toast('关闭音量增强需重新进入播放页');
      }
      return;
    }
    const autoplay = event.target.closest('[data-watch-autoplay]');
    if (autoplay) {
      state.autoplayNext = autoplay.checked;
      data.savePreferences({ autoplay_next: autoplay.checked }).catch(() => {});
      notifyWatchChange();
      return;
    }
    const toggle = event.target.closest('[data-watch-source-toggle]');
    if (!toggle) return;
    const key = toggle.dataset.watchSourceToggle;
    state.sources = data.writeSources(
      state.sources.map((source) =>
        source.key === key ? { ...source, enabled: toggle.checked } : source,
      ),
    );
  }

  function handleInput(event) {
    const filter = event.target.closest('[data-watch-live-filter]');
    if (!filter) return;
    state.liveFilter = filter.value;
    const shell = filter.closest('[data-watch-shell]');
    if (!shell) return;
    const query = state.liveFilter.trim().toLowerCase();
    $$('[data-watch-live-play]', shell).forEach((button) => {
      const text = button.textContent.toLowerCase();
      button.hidden = Boolean(query) && !text.includes(query);
    });
  }

  async function handleFileChange(event) {
    const input = event.target.closest('[data-watch-config-import]');
    if (!input || !input.files?.length) return;
    try {
      const payload = JSON.parse(await input.files[0].text());
      const result = await data.importConfig(payload);
      state.configImportResult = result;
      if (Array.isArray(payload.subscriptionUrls)) {
        state.subscriptionUrls = payload.subscriptionUrls;
        await data.savePreferences({
          subscription_urls: state.subscriptionUrls,
        });
      }
      const accountState = await data.state();
      state.sources = accountState.sources;
      state.liveSources = accountState.liveSources;
      paint();
      toast(`已导入 ${result.applied_sources || 0} 个点播源、${result.applied_live_sources || 0} 个直播源`);
      notifyWatchChange();
    } catch (error) {
      toast(error?.message || '配置导入失败');
    } finally {
      input.value = '';
    }
  }

  function handleKeydown(event) {
    if (
      state.player &&
      !['INPUT', 'SELECT', 'TEXTAREA'].includes(event.target?.tagName)
    ) {
      const action = window.NovaWatchControls?.keyboardAction(event);
      const video = $('[data-watch-video]');
      if (action && video) {
        if (action === 'toggle') {
          video.paused ? video.play().catch(() => {}) : video.pause();
        } else if (action === 'seekBack') {
          video.currentTime = Math.max(0, video.currentTime - 5);
        } else if (action === 'seekForward') {
          video.currentTime = Math.min(video.duration || Infinity, video.currentTime + 5);
        } else if (action === 'volumeUp') {
          video.volume = Math.min(1, video.volume + 0.1);
        } else if (action === 'volumeDown') {
          video.volume = Math.max(0, video.volume - 0.1);
        } else if (action === 'fullscreen') {
          video.requestFullscreen?.().catch(() => {});
        } else if (action === 'prevEpisode') {
          changeEpisode((state.player?.index || 0) - 1).catch(() => {});
        } else if (action === 'nextEpisode') {
          changeEpisode((state.player?.index || 0) + 1).catch(() => {});
        }
        event.preventDefault();
        return;
      }
    }
    if (event.key !== 'Escape') return;
    if (state.detailOpen) {
      state.detailOpen = false;
      paint();
    } else if (state.sourceModal) {
      state.sourceModal = false;
      paint();
    } else if (state.switchOpen) {
      state.switchOpen = false;
      paint();
    }
  }

  function initialize() {
    if (state.initialized) return;
    state.initialized = true;
    document.addEventListener('click', (event) => {
      handleClick(event).catch((error) => toast(error?.message || '操作失败'));
    });
    document.addEventListener('submit', (event) => {
      handleSubmit(event).catch((error) => toast(error?.message || '操作失败'));
    });
    document.addEventListener('change', handleChange);
    document.addEventListener('input', handleInput);
    document.addEventListener('change', (event) => {
      handleFileChange(event).catch((error) =>
        toast(error?.message || '配置导入失败'),
      );
    });
    document.addEventListener('keydown', handleKeydown);
    if ('BroadcastChannel' in window) {
      watchChannel = new BroadcastChannel('novaflow-watch-state');
      watchChannel.addEventListener('message', (event) => {
        if (event.data?.type !== 'watch-state-changed') return;
        if (String(location.hash).startsWith('#/life')) {
          loadInitial(true).catch(() => {});
        }
      });
    }
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker
        .register('/watch-sw.js', { scope: '/' })
        .catch(() => {});
    }
  }

  function mount() {
    initialize();
    paint();
    loadInitial()
      .then(() => refreshDueSubscriptions())
      .catch((error) => toast(error?.message || '追剧服务加载失败'));
  }

  function setSection(section) {
    if (section !== 'shows') return;
    mount();
  }

  window.StudyForgeWatch = {
    mount,
    render,
    setSection,
  };
})();
