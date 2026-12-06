(function () {
  'use strict';

  const NATIVE_BASE = '/api/v1/life/watch';
  const SOURCE_KEY = 'novaflow.watch.sources.v1';
  const LIVE_KEY = 'novaflow.watch.live-sources.v1';
  const DB_NAME = 'novaflow-watch';
  const DB_VERSION = 1;
  let dbPromise = null;

  function sourceKey(url) {
    let hash = 5381;
    for (let index = 0; index < url.length; index += 1) {
      hash = ((hash << 5) + hash + url.charCodeAt(index)) >>> 0;
    }
    return `watch_${hash.toString(36)}`;
  }

  function normalizeSource(value, index = 0) {
    const url = String(value?.url || '').trim().replace(/\/+$/, '');
    if (!/^https?:\/\//i.test(url)) return null;
    return {
      key: String(value?.key || sourceKey(url) || `watch_${index}`),
      name: String(value?.name || new URL(url).hostname).trim().slice(0, 80),
      url,
      detail: String(value?.detail || '').trim(),
      enabled: value?.enabled !== false,
      isAdult: value?.isAdult === true,
    };
  }

  function normalizeLiveSource(value) {
    const url = String(value?.m3u_url || value?.url || '').trim();
    if (!/^https?:\/\//i.test(url)) return null;
    return {
      id: String(value?.id || ''),
      name: String(value?.name || new URL(url).hostname).trim().slice(0, 120),
      url,
      epg: String(value?.epg_url || value?.epg || '').trim(),
      enabled: value?.enabled !== 0 && value?.enabled !== false,
      selected: value?.selected !== 0 && value?.selected !== false,
    };
  }

  function readSources() {
    try {
      const raw = JSON.parse(localStorage.getItem(SOURCE_KEY) || '[]');
      return Array.isArray(raw)
        ? raw.map(normalizeSource).filter(Boolean)
        : [];
    } catch {
      return [];
    }
  }

  function writeSources(sources) {
    const clean = sources.map(normalizeSource).filter(Boolean);
    localStorage.setItem(SOURCE_KEY, JSON.stringify(clean));
    return clean;
  }

  function readLiveSources() {
    try {
      const raw = JSON.parse(localStorage.getItem(LIVE_KEY) || '[]');
      if (!Array.isArray(raw)) return [];
      return raw
        .map((item) => {
          const url = String(item?.url || '').trim();
          if (!/^https?:\/\//i.test(url)) return null;
          return {
            name: String(item?.name || new URL(url).hostname).trim().slice(0, 80),
            url,
            epg: String(item?.epg || '').trim(),
          };
        })
        .filter(Boolean);
    } catch {
      return [];
    }
  }

  function writeLiveSources(sources) {
    const clean = Array.isArray(sources) ? sources : [];
    localStorage.setItem(LIVE_KEY, JSON.stringify(clean));
    return clean;
  }

  async function request(path, options = {}) {
    const response = await fetch(path, {
      credentials: 'same-origin',
      ...options,
      headers: {
        Accept: 'application/json',
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(options.headers || {}),
      },
    });
    if (!response.ok) {
      let message = `请求失败 (${response.status})`;
      try {
        const payload = await response.json();
        message = payload?.error || payload?.message || message;
      } catch {
        // Keep the HTTP status message for non-JSON upstream failures.
      }
      const error = new Error(message);
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  async function nativeRequest(path, options = {}) {
    return request(`${NATIVE_BASE}${path}`, options);
  }

  function normalizeServerSource(source) {
    return normalizeSource({
      key: source.id,
      name: source.name,
      url: source.api_url,
      detail: source.detail_url,
      enabled: source.enabled,
      isAdult: source.adult,
      selected: source.selected,
    });
  }

  async function state() {
    const payload = await nativeRequest('/state');
    return {
      preferences: payload.preferences || {},
      sources: (payload.sources || []).map(normalizeServerSource).filter(Boolean),
      liveSources: (payload.live_sources || [])
        .map(normalizeLiveSource)
        .filter(Boolean),
      history: (payload.history || []).map(mapHistory),
      liveFavorites: payload.live_favorites || [],
      liveRecent: payload.live_recent || [],
    };
  }

  async function saveSource(source) {
    return nativeRequest('/sources', {
      method: 'POST',
      body: JSON.stringify({
        name: source.name || new URL(source.url).hostname,
        api_url: source.url,
        detail_url: source.detail || '',
        adult: source.isAdult === true,
        selected: source.enabled !== false,
        enabled: source.enabled !== false,
      }),
    });
  }

  async function updateSource(sourceId, patch) {
    const payload = { ...patch };
    if (patch.url !== undefined) payload.api_url = patch.url;
    if (patch.detail !== undefined) payload.detail_url = patch.detail;
    if (patch.isAdult !== undefined) payload.adult = patch.isAdult;
    delete payload.url;
    delete payload.detail;
    delete payload.isAdult;
    delete payload.key;
    return nativeRequest(`/sources/${encodeURIComponent(sourceId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  }

  async function deleteSource(sourceId) {
    return nativeRequest(`/sources/${encodeURIComponent(sourceId)}`, {
      method: 'DELETE',
    });
  }

  async function restoreSource(snapshot) {
    return nativeRequest('/sources/restore', {
      method: 'POST',
      body: JSON.stringify({ source: snapshot }),
    });
  }

  async function savePreferences(patch) {
    return nativeRequest('/preferences', {
      method: 'PUT',
      body: JSON.stringify(patch),
    });
  }

  async function saveLiveSource(source) {
    return nativeRequest('/live/sources', {
      method: 'POST',
      body: JSON.stringify({
        name: source.name || new URL(source.url).hostname,
        url: source.url,
        epg: source.epg || '',
      }),
    });
  }

  async function updateLiveSource(sourceId, patch) {
    return nativeRequest(`/live/sources/${encodeURIComponent(sourceId)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    });
  }

  async function deleteLiveSource(sourceId) {
    return nativeRequest(`/live/sources/${encodeURIComponent(sourceId)}`, {
      method: 'DELETE',
    });
  }

  async function exportConfig() {
    return nativeRequest('/config/export');
  }

  async function importConfig(payload) {
    return nativeRequest('/config/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async function importLocal(payload) {
    return nativeRequest('/import-local', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async function migrateLegacyShows() {
    return nativeRequest('/migrate-legacy-shows', { method: 'POST' });
  }

  async function collectLocalState() {
    let historyRows = [];
    let progressRows = [];
    try {
      historyRows = await historyFromIndexedDb();
      progressRows = await progressFromIndexedDb();
    } catch {
      historyRows = [];
      progressRows = [];
    }
    let preferences = {};
    try {
      preferences = JSON.parse(
        localStorage.getItem('novaflow.watch.preferences.v1') || '{}',
      );
    } catch {
      preferences = {};
    }
    return {
      sources: readSources(),
      history: historyRows,
      progress: progressRows,
      preferences,
    };
  }

  async function migrateLocalState() {
    const migrationKey = 'novaflow.watch.account-migration.v1';
    if (localStorage.getItem(migrationKey) === 'done') return null;
    const payload = await collectLocalState();
    const hasData =
      payload.sources.length ||
      payload.history.length ||
      payload.progress.length ||
      Object.keys(payload.preferences).length;
    if (!hasData) {
      localStorage.setItem(migrationKey, 'done');
      return null;
    }
    const result = await importLocal(payload);
    localStorage.setItem(migrationKey, 'done');
    return result;
  }

  async function historyFromIndexedDb() {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const request = db
        .transaction('history', 'readonly')
        .objectStore('history')
        .getAll();
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  async function progressFromIndexedDb() {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const request = db
        .transaction('progress', 'readonly')
        .objectStore('progress')
        .getAll();
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  async function config() {
    return nativeRequest('/status');
  }

  async function recommendations(type = 'tv', source = 'douban', options = {}) {
    const listId =
      options.listId ||
      (type === 'tv' ? 'douban_tv_chinese' : 'douban_movie_weekly');
    const query = new URLSearchParams({
      source,
      type,
      tag: options.tag || '热门',
      page_start: '0',
      page_size: '24',
      list_id: listId,
    });
    const payload = await nativeRequest(
      `/recommendations?${query.toString()}`,
    );
    const items = payload.items
      || (payload.days || []).flatMap((day) => day.items || []);
    return { ...payload, items };
  }

  async function favorites() {
    const payload = await nativeRequest('/favorites');
    return payload.items || [];
  }

  async function saveFavorite(item) {
    return nativeRequest('/favorites', {
      method: 'POST',
      body: JSON.stringify(item),
    });
  }

  async function deleteFavorite(id) {
    return nativeRequest(`/favorites/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  }

  async function search(title, sources, signal) {
    const payload = await nativeRequest('/search', {
      method: 'POST',
      body: JSON.stringify({
        query: String(title || '').trim().slice(0, 120),
        source_ids: sources.map((source) => source.key || source.id),
        adult_filter: true,
      }),
      signal,
    });
    return {
      list: (payload.results || []).map(normalizeResult),
      failures: (payload.failures || []).map(normalizeFailure),
    };
  }

  async function searchStream(title, sources, onSource, signal) {
    const response = await fetch(`${NATIVE_BASE}/search/stream`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        Accept: 'application/x-ndjson',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        query: String(title || '').trim().slice(0, 120),
        source_ids: sources.map((source) => source.key || source.id),
        adult_filter: true,
      }),
      signal,
    });
    if (!response.ok || !response.body) {
      throw new Error(`搜索失败 (${response.status})`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let final = { list: [], failures: [] };
    const consume = (line) => {
      const text = line.trim();
      if (!text) return;
      const event = JSON.parse(text);
      if (event.type === 'source') {
        onSource?.({
          sourceKey: event.source_id,
          ok: event.ok !== false,
          list: (event.results || []).map(normalizeResult),
          error: event.failure?.error || '',
          timedOut: event.failure?.timed_out === true,
        });
      } else if (event.type === 'done') {
        final = {
          list: (event.results || []).map(normalizeResult),
          failures: (event.failures || []).map(normalizeFailure),
        };
      }
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf('\n')) >= 0) {
        consume(buffer.slice(0, index));
        buffer = buffer.slice(index + 1);
      }
    }
    buffer += decoder.decode();
    consume(buffer);
    return final;
  }

  function normalizeResult(item) {
    return {
      sourceKey: item.source_id || item.sourceKey || '',
      sourceName: item.source_name || item.sourceName || '',
      vodId: item.vod_id || item.vodId || '',
      name: item.name || '',
      pic: item.pic || '',
      typeName: item.type_name || item.typeName || '',
      year: item.year || '',
      area: item.region || item.area || '',
      remarks: item.remarks || '',
      sourceUrl: item.source_url || item.sourceUrl || '',
      isAdult: item.adult === true || item.isAdult === true,
    };
  }

  function normalizeFailure(item) {
    return {
      sourceKey: item.source_id || item.sourceKey || '',
      error: item.error || '',
      timedOut: item.timed_out === true || item.timedOut === true,
    };
  }

  async function detail(id, source, signal) {
    const payload = await nativeRequest('/detail', {
      method: 'POST',
      body: JSON.stringify({
        source_id: source.key || source.id,
        vod_id: id,
      }),
      signal,
    });
    return {
      episodes: (payload.episodes || [])
        .map((episode) =>
          typeof episode === 'string' ? episode : episode.url,
        )
        .filter(Boolean),
      videoInfo: payload.video_info || payload.videoInfo || {},
    };
  }

  async function quality(items, signal) {
    const payload = await nativeRequest('/quality', {
      method: 'POST',
      body: JSON.stringify({
        items: items.map((item) => ({
          source_id: item.sourceKey || item.source_id,
          vod_id: item.vodId || item.vod_id,
          episode_index: Number(item.episodeIndex || item.episode_index || 0),
        })),
      }),
      signal,
    });
    return payload.items || [];
  }

  async function skipMark(title) {
    const payload = await nativeRequest(
      `/skip-mark?title=${encodeURIComponent(title)}`,
    );
    return payload.item || null;
  }

  async function saveSkipMark(title, mark) {
    return nativeRequest('/skip-mark', {
      method: 'PUT',
      body: JSON.stringify({
        title_key: title,
        enabled: mark.enabled !== false,
        segments: mark.segments || [],
      }),
    });
  }

  async function importSourceList(url) {
    const subscription = await nativeRequest('/subscriptions', {
      method: 'POST',
      body: JSON.stringify({ url, name: '' }),
    });
    return nativeRequest(
      `/subscriptions/${encodeURIComponent(subscription.id)}/sync`,
      { method: 'POST' },
    );
  }

  async function subscriptions() {
    const payload = await nativeRequest('/subscriptions');
    return Array.isArray(payload.items) ? payload.items : [];
  }

  async function syncSubscription(subscriptionId) {
    return nativeRequest(
      `/subscriptions/${encodeURIComponent(subscriptionId)}/sync`,
      { method: 'POST' },
    );
  }

  async function testSource(url) {
    const source = readSources().find((entry) => entry.url === url);
    return nativeRequest('/sources/test', {
      method: 'POST',
      body: JSON.stringify(source?.key ? { source_id: source.key } : {
        name: source?.name || '测试来源',
        api_url: url,
      }),
    });
  }

  async function livePlaylist(url, force = false, signal) {
    const query = new URLSearchParams({ url });
    if (force) query.set('force', '1');
    return nativeRequest(`/live/playlist?${query.toString()}`, { signal });
  }

  async function liveEpg(url, channel, signal) {
    const query = new URLSearchParams({ url, channel });
    return nativeRequest(`/live/epg?${query.toString()}`, { signal });
  }

  async function liveProbe(channels, signal) {
    return nativeRequest('/live/probe', {
      method: 'POST',
      body: JSON.stringify({ channels }),
      signal,
    });
  }

  async function exportLive(channels) {
    const response = await fetch(`${NATIVE_BASE}/live/export`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channels }),
    });
    if (!response.ok) throw new Error(`导出失败 (${response.status})`);
    return response.blob();
  }

  function proxiedImage(url) {
    const value = String(url || '').trim();
    if (!value) return '';
    if (value.startsWith('/')) return value;
    return `/api/v1/life/watch/proxy?url=${encodeURIComponent(value)}`;
  }

  function openDatabase() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onerror = () => reject(request.error);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains('history')) {
          const store = db.createObjectStore('history', { keyPath: 'id' });
          store.createIndex('updatedAt', 'updatedAt');
        }
        if (!db.objectStoreNames.contains('progress')) {
          const store = db.createObjectStore('progress', { keyPath: 'key' });
          store.createIndex('updatedAt', 'updatedAt');
        }
        if (!db.objectStoreNames.contains('searchHistory')) {
          const store = db.createObjectStore('searchHistory', { keyPath: 'query' });
          store.createIndex('updatedAt', 'updatedAt');
        }
      };
      request.onsuccess = () => resolve(request.result);
    });
    return dbPromise;
  }

  async function withStore(name, mode, operation) {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(name, mode);
      const store = transaction.objectStore(name);
      let result;
      try {
        result = operation(store);
      } catch (error) {
        reject(error);
        return;
      }
      transaction.oncomplete = () => resolve(result?.result ?? result);
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  }

  async function history() {
    const payload = await nativeRequest('/history');
    return (payload.items || []).map(mapHistory);
  }

  async function saveHistory(entry) {
    return nativeRequest('/history', {
      method: 'POST',
      body: JSON.stringify({
        favorite_id: entry.favoriteId || '',
        title: entry.title || '未知视频',
        source_id: entry.sourceKey || entry.source_id || '',
        vod_id: entry.vodId || entry.vod_id || '',
        episode_index: Number(entry.episodeIndex || entry.episode_index || 0),
        position_seconds: Number(entry.position || entry.position_seconds || 0),
        duration_seconds: Number(entry.duration || entry.duration_seconds || 0),
      }),
    }).then(mapHistory);
  }

  async function removeHistory(id) {
    return nativeRequest(`/history/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  }

  async function clearHistory() {
    return nativeRequest('/history', { method: 'DELETE' });
  }

  async function progress(key) {
    const parts = String(key || '').split('_');
    if (parts.length < 3) return null;
    const episodeIndex = Number(parts.pop());
    const vodId = parts.pop();
    const sourceId = parts.join('_');
    const payload = await nativeRequest('/state');
    const rows = payload.progress || [];
    return rows.find(
      (item) =>
        item.source_id === sourceId &&
        item.vod_id === vodId &&
        Number(item.episode_index) === episodeIndex,
    ) || null;
  }

  async function saveProgress(entry) {
    const parts = String(entry.key || '').split('_');
    const episodeIndex = Number(parts.pop() || 0);
    const vodId = parts.pop() || entry.vodId || '';
    const sourceId = parts.join('_') || entry.sourceKey || '';
    return nativeRequest('/progress', {
      method: 'PUT',
      body: JSON.stringify({
        title: entry.title || '',
        source_id: sourceId,
        vod_id: vodId,
        episode_index: episodeIndex,
        position_seconds: Number(entry.position || 0),
        duration_seconds: Number(entry.duration || 0),
      }),
    });
  }

  async function saveLiveFavorite(channel, selected) {
    return nativeRequest('/live/favorites', {
      method: 'POST',
      body: JSON.stringify({ channel, selected }),
    });
  }

  async function recordLiveRecent(channel) {
    return nativeRequest('/live/recent', {
      method: 'POST',
      body: JSON.stringify({ channel }),
    });
  }

  async function addSearchHistory(query) {
    const value = String(query || '').trim().slice(0, 100);
    if (!value) return;
    return value;
  }

  async function searchHistory() {
    const payload = await nativeRequest('/search/history');
    return Array.isArray(payload.items) ? payload.items.slice(0, 10) : [];
  }

  async function clearSearchHistory() {
    return nativeRequest('/search/history', { method: 'DELETE' });
  }

  function mapHistory(item) {
    return {
      ...item,
      id: item.id,
      sourceKey: item.source_id || '',
      vodId: item.vod_id || '',
      episodeIndex: Number(item.episode_index || 0),
      position: Number(item.position_seconds || 0),
      duration: Number(item.duration_seconds || 0),
      updatedAt: item.watched_at || '',
    };
  }

  window.NovaWatchData = {
    addSearchHistory,
    clearSearchHistory,
    config,
    clearHistory,
    detail,
    deleteSource,
    deleteLiveSource,
    exportConfig,
    history,
    importLocal,
    importConfig,
    migrateLegacyShows,
    migrateLocalState,
    importSourceList,
    liveEpg,
    liveProbe,
    livePlaylist,
    progress,
    quality,
    proxiedImage,
    readLiveSources,
    readSources,
    recordLiveRecent,
    exportLive,
    favorites,
    recommendations,
    removeHistory,
    restoreSource,
    saveLiveFavorite,
    saveLiveSource,
    saveSkipMark,
    savePreferences,
    saveHistory,
    saveFavorite,
    saveProgress,
    saveSource,
    search,
    searchStream,
    searchHistory,
    subscriptions,
    syncSubscription,
    skipMark,
    sourceKey,
    state,
    deleteFavorite,
    testSource,
    updateSource,
    updateLiveSource,
    writeLiveSources,
    writeSources,
  };
})();
