(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchLiveTransport = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function isFlvUrl(url) {
    try {
      const parsed = new URL(url, 'http://localhost');
      return /\.flv$/i.test(parsed.pathname);
    } catch {
      return /\.flv(?:$|\?)/i.test(String(url || ''));
    }
  }

  function liveProxyUrl(url) {
    return `/api/v1/life/watch/live/stream?url=${encodeURIComponent(url)}`;
  }

  function sortLiveChannels(channels, probes, sort = 'availability') {
    const list = [...(channels || [])];
    if (sort === 'name') {
      return list.sort((a, b) =>
        String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN'),
      );
    }
    if (sort === 'group') {
      return list.sort(
        (a, b) =>
          String(a.group || '').localeCompare(String(b.group || ''), 'zh-CN') ||
          String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN'),
      );
    }
    return list.sort((a, b) => {
      const left = probes?.[a.url] || {};
      const right = probes?.[b.url] || {};
      if (!!right.ok !== !!left.ok) return right.ok ? 1 : -1;
      return (
        Number(left.latency_ms || 1e9) -
          Number(right.latency_ms || 1e9) ||
        String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN')
      );
    });
  }

  return { isFlvUrl, liveProxyUrl, sortLiveChannels };
});
