(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchPlaylist = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function proxyUri(url, proxy) {
    return proxy
      ? `/api/v1/life/watch/proxy?url=${encodeURIComponent(url)}`
      : url;
  }

  function absoluteUri(uri, baseUrl) {
    try {
      return new URL(uri, baseUrl).toString();
    } catch {
      return uri;
    }
  }

  function looksLikeAd(url) {
    return /(?:^|[/_.-])(ad|ads|advert|preroll|midroll)(?:[/_.-]|$)/i.test(url);
  }

  function filterAndRewritePlaylist(source, baseUrl, options = {}) {
    const text = String(source || '').replace(/\r\n?/g, '\n');
    const lines = text.split('\n');
    const master = lines.some((line) => line.startsWith('#EXT-X-STREAM-INF'));
    if (master) {
      return lines
        .map((line) => {
          if (!line || line.startsWith('#')) return line;
          return proxyUri(absoluteUri(line.trim(), baseUrl), options.proxy);
        })
        .join('\n');
    }
    const output = [];
    let inAdCue = false;
    for (const line of lines) {
      if (line.startsWith('#EXT-X-CUE-OUT')) {
        if (options.adFilter !== false) {
          inAdCue = true;
          continue;
        }
      }
      if (line.startsWith('#EXT-X-CUE-IN')) {
        if (inAdCue) inAdCue = false;
        continue;
      }
      if (inAdCue && options.adFilter !== false) continue;
      if (!line || line.startsWith('#')) {
        output.push(line);
        continue;
      }
      const uri = absoluteUri(line.trim(), baseUrl);
      if (options.adFilter !== false && looksLikeAd(uri)) {
        if (output.at(-1)?.startsWith('#EXTINF')) output.pop();
        continue;
      }
      output.push(proxyUri(uri, options.proxy));
    }
    return output.join('\n');
  }

  return { filterAndRewritePlaylist };
});
