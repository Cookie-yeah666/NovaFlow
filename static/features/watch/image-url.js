(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchImage = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  const NATIVE_PROXY = '/api/v1/life/watch/proxy?url=';

  function isHttpUrl(value) {
    return /^https?:\/\//i.test(String(value || ''));
  }

  function nativeProxy(value) {
    return `${NATIVE_PROXY}${encodeURIComponent(value)}`;
  }

  function imageUrl(value, options = {}) {
    const url = String(value || '').trim();
    if (!url) return '';
    if (url.startsWith('/')) return url;
    if (!isHttpUrl(url)) return '';

    const mode = options.mode || 'proxy';
    if (mode === 'direct') return url;
    if (mode === 'custom') {
      const custom = String(options.customProxy || '').trim();
      if (isHttpUrl(custom)) {
        const encoded = encodeURIComponent(url);
        if (custom.includes('{url}')) {
          return custom.replaceAll('{url}', encoded);
        }
        const separator =
          custom.endsWith('=') || custom.endsWith('&')
            ? ''
            : custom.includes('?')
              ? '&'
              : '?';
        return `${custom}${separator}${encoded}`;
      }
    }
    return nativeProxy(url);
  }

  return { imageUrl };
});
