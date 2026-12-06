(function (root, factory) {
  const api = factory(root);
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchDownload = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function absolute(url, base) {
    try {
      return new URL(url, base).toString();
    } catch {
      return url;
    }
  }

  function attributes(value) {
    const result = {};
    const source = String(value || '');
    const pattern = /([A-Z0-9-]+)=("[^"]*"|[^,]*)/gi;
    let match;
    while ((match = pattern.exec(source))) {
      result[match[1].toUpperCase()] = match[2].replace(/^"|"$/g, '');
    }
    return result;
  }

  function looksLikeAd(url) {
    return /(?:^|[/_.-])(ad|ads|advert|preroll|midroll)(?:[/_.-]|$)/i.test(
      String(url || ''),
    );
  }

  function parseKey(value, baseUrl) {
    const parsed = attributes(value.replace(/^#EXT-X-KEY:/i, ''));
    const method = String(parsed.METHOD || 'NONE').toUpperCase();
    if (method === 'NONE') return null;
    return {
      method,
      url: parsed.URI ? absolute(parsed.URI, baseUrl) : '',
      iv: parsed.IV || '',
    };
  }

  function parseMediaPlaylist(text, baseUrl) {
    const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
    const segments = [];
    let duration = 0;
    let cueOut = false;
    let key = null;
    let mapUri = '';
    let mapKey = null;
    let sequence = 0;
    let start = 0;
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (/^#EXT-X-MEDIA-SEQUENCE:/i.test(line)) {
        sequence = Number(line.split(':')[1]) || 0;
      } else if (/^#EXT-X-KEY:/i.test(line)) {
        key = parseKey(line, baseUrl);
      } else if (/^#EXT-X-MAP:/i.test(line)) {
        const uri = attributes(line.replace(/^#EXT-X-MAP:/i, '')).URI;
        mapUri = uri ? absolute(uri, baseUrl) : '';
        mapKey = key;
      } else if (/^#EXT-X-CUE-OUT\b/i.test(line)) {
        cueOut = true;
      } else if (/^#EXT-X-CUE-IN\b/i.test(line)) {
        cueOut = false;
      } else if (line.startsWith('#EXTINF:')) {
        duration = Number(line.slice(8).split(',')[0]) || 0;
      } else if (line && !line.startsWith('#')) {
        const url = absolute(line, baseUrl);
        segments.push({
          url,
          duration,
          start,
          end: start + duration,
          sequence,
          key,
          mapUri,
          mapKey,
          isAd: cueOut || looksLikeAd(url),
        });
        start += duration;
        sequence += 1;
        duration = 0;
      }
    }
    return segments;
  }

  function pickVariant(text, baseUrl) {
    const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
    let best = '';
    let bestBandwidth = -1;
    for (let index = 0; index < lines.length; index += 1) {
      const line = lines[index];
      if (!line.startsWith('#EXT-X-STREAM-INF')) continue;
      const bandwidth = Number(/BANDWIDTH=(\d+)/.exec(line)?.[1] || 0);
      const next = lines.slice(index + 1).find((item) => item && !item.startsWith('#'));
      if (next && bandwidth >= bestBandwidth) {
        best = absolute(next.trim(), baseUrl);
        bestBandwidth = bandwidth;
      }
    }
    return best;
  }

  function filterSegments(segments, options = {}) {
    const totalDuration = segments.reduce(
      (sum, segment) => Math.max(sum, Number(segment.end || 0)),
      0,
    );
    const skips = Array.isArray(options.skipSegments)
      ? options.skipSegments
      : [];
    return segments.filter((segment) => {
      if (options.adFilter !== false && segment.isAd) return false;
      const midpoint =
        (Number(segment.start || 0) + Number(segment.end || 0)) / 2;
      return !skips.some((mark) => {
        const end =
          mark.type === 'ending'
            ? totalDuration
            : Number(mark.end ?? mark.start ?? 0);
        const start =
          mark.type === 'ending'
            ? totalDuration - Number(mark.endingTail || 0)
            : Number(mark.start || 0);
        return midpoint >= start && midpoint < end;
      });
    });
  }

  function abortError() {
    return new DOMException('下载已取消', 'AbortError');
  }

  async function fetchBinary(fetchImpl, url, signal) {
    let lastError;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      if (signal?.aborted) throw abortError();
      let response;
      try {
        response = await fetchImpl(url, { signal });
      } catch (error) {
        if (error?.name === 'AbortError') throw error;
        lastError = error;
        if (attempt === 2) throw error;
        await sleep(400 * 2 ** attempt);
        continue;
      }
      if (response.ok) return new Uint8Array(await response.arrayBuffer());
      if (response.status === 404) throw new Error('下载分片返回 404');
      lastError = new Error(`下载分片返回 ${response.status}`);
      if (response.status < 500) throw lastError;
      await sleep(400 * 2 ** attempt);
    }
    throw lastError || new Error('下载失败');
  }

  function parseIv(value, sequence) {
    const hex = String(value || '').replace(/^0x/i, '');
    if (hex && /^[0-9a-f]+$/i.test(hex)) {
      const padded = hex.padStart(32, '0').slice(-32);
      return Uint8Array.from(
        padded.match(/.{2}/g).map((pair) => parseInt(pair, 16)),
      );
    }
    const iv = new Uint8Array(16);
    let valueNumber = BigInt(sequence || 0);
    for (let index = 15; index >= 0; index -= 1) {
      iv[index] = Number(valueNumber & 0xffn);
      valueNumber >>= 8n;
    }
    return iv;
  }

  async function decryptSegment(bytes, key, sequence, fetchImpl, signal, keyCache) {
    if (!key) return bytes;
    if (key.method !== 'AES-128' || !key.url) {
      throw new Error(`不支持的加密方式：${key.method}`);
    }
    if (!root.crypto?.subtle) {
      throw new Error('当前浏览器不支持 AES-128 解密');
    }
    let keyBytes = keyCache.get(key.url);
    if (!keyBytes) {
      keyBytes = await fetchBinary(fetchImpl, key.url, signal);
      keyCache.set(key.url, keyBytes);
    }
    const cryptoKey = await root.crypto.subtle.importKey(
      'raw',
      keyBytes,
      { name: 'AES-CBC' },
      false,
      ['decrypt'],
    );
    return new Uint8Array(
      await root.crypto.subtle.decrypt(
        { name: 'AES-CBC', iv: parseIv(key.iv, sequence) },
        cryptoKey,
        bytes,
      ),
    );
  }

  async function mapLimit(items, limit, worker) {
    const results = new Array(items.length);
    let cursor = 0;
    const workers = Array.from(
      { length: Math.max(1, Math.min(limit, items.length || 1)) },
      async () => {
        while (cursor < items.length) {
          const index = cursor;
          cursor += 1;
          results[index] = await worker(items[index], index);
        }
      },
    );
    await Promise.all(workers);
    return results;
  }

  async function transmuxMp4(bytes) {
    const mux = root.mux;
    if (!mux?.mp4?.Transmuxer) {
      throw new Error('MP4 转换库不可用，请选择 TS 格式');
    }
    return new Promise((resolve, reject) => {
      const chunks = [];
      const transmuxer = new mux.mp4.Transmuxer();
      transmuxer.on('data', (segment) => {
        if (segment.initSegment) chunks.push(new Uint8Array(segment.initSegment));
        if (segment.data) chunks.push(new Uint8Array(segment.data));
      });
      transmuxer.on('done', () => {
        const size = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
        const output = new Uint8Array(size);
        let offset = 0;
        for (const chunk of chunks) {
          output.set(chunk, offset);
          offset += chunk.length;
        }
        resolve(output);
      });
      try {
        transmuxer.push(bytes);
        transmuxer.flush();
      } catch (error) {
        reject(error);
      }
    });
  }

  async function saveBlob(blob, filename) {
    if (root.showSaveFilePicker) {
      const handle = await root.showSaveFilePicker({
        suggestedName: filename,
      });
      const writable = await handle.createWritable();
      await writable.write(blob);
      await writable.close();
      return { name: handle.name || filename };
    }
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { name: filename };
  }

  function createDownloadController() {
    const controller = new AbortController();
    let paused = false;
    let resumeWaiters = [];
    const resume = () => {
      paused = false;
      const waiters = resumeWaiters;
      resumeWaiters = [];
      waiters.forEach((resolve) => resolve());
    };
    return {
      signal: controller.signal,
      pause() {
        paused = true;
      },
      resume,
      cancel() {
        controller.abort();
        resume();
      },
      isPaused() {
        return paused;
      },
      async waitIfPaused() {
        if (controller.signal.aborted) throw abortError();
        if (!paused) return;
        await new Promise((resolve) => resumeWaiters.push(resolve));
        if (controller.signal.aborted) throw abortError();
      },
    };
  }

  async function downloadHls(options) {
    const fetchImpl = options.fetchImpl || root.fetch.bind(root);
    const control = options.controller || null;
    const signal = options.signal || control?.signal;
    if (signal?.aborted) throw abortError();
    let manifestUrl = options.manifestUrl;
    let manifestResponse = await fetchImpl(manifestUrl, { signal });
    if (!manifestResponse.ok) {
      throw new Error(`播放列表返回 ${manifestResponse.status}`);
    }
    let manifest = new TextDecoder().decode(
      await manifestResponse.arrayBuffer(),
    );
    if (manifest.includes('#EXT-X-STREAM-INF')) {
      const variant = pickVariant(manifest, manifestUrl);
      if (variant) {
        manifestUrl = variant;
        manifestResponse = await fetchImpl(manifestUrl, { signal });
        if (!manifestResponse.ok) {
          throw new Error(`清晰度列表返回 ${manifestResponse.status}`);
        }
        manifest = new TextDecoder().decode(
          await manifestResponse.arrayBuffer(),
        );
      }
    }
    const allSegments = parseMediaPlaylist(manifest, manifestUrl);
    const segments = filterSegments(allSegments, options);
    if (!segments.length) throw new Error('播放列表没有可下载分片');

    const startedAt = Date.now();
    let completed = 0;
    let downloadedBytes = 0;
    const keyCache = new Map();
    const mapChunks = new Map();
    const mapSegments = new Map();
    for (const segment of segments) {
      if (segment.mapUri && !mapSegments.has(segment.mapUri)) {
        mapSegments.set(segment.mapUri, segment);
      }
    }
    await Promise.all(
      [...mapSegments.entries()].map(async ([mapUri, segment]) => {
        let bytes = await fetchBinary(fetchImpl, mapUri, signal);
        bytes = await decryptSegment(
          bytes,
          segment.mapKey,
          segment.sequence,
          fetchImpl,
          signal,
          keyCache,
        );
        downloadedBytes += bytes.length;
        mapChunks.set(mapUri, bytes);
      }),
    );
    const chunks = await mapLimit(
      segments,
      Number(options.concurrency || 4),
      async (segment) => {
        await control?.waitIfPaused();
        if (signal?.aborted) throw abortError();
        let bytes = await fetchBinary(fetchImpl, segment.url, signal);
        bytes = await decryptSegment(
          bytes,
          segment.key,
          segment.sequence,
          fetchImpl,
          signal,
          keyCache,
        );
        completed += 1;
        downloadedBytes += bytes.length;
        const elapsedSeconds = Math.max(0.001, (Date.now() - startedAt) / 1000);
        options.onProgress?.({
          completed,
          total: segments.length,
          percent: Math.round((completed / segments.length) * 100),
          bytes: downloadedBytes,
          bytesPerSecond: Math.round(downloadedBytes / elapsedSeconds),
        });
        return bytes;
      },
    );
    await control?.waitIfPaused();
    if (signal?.aborted) throw abortError();
    const orderedChunks = [];
    let previousMap = '';
    segments.forEach((segment, index) => {
      if (segment.mapUri && segment.mapUri !== previousMap) {
        const map = mapChunks.get(segment.mapUri);
        if (map) orderedChunks.push(map);
      }
      previousMap = segment.mapUri || '';
      orderedChunks.push(chunks[index]);
    });
    const total = orderedChunks.reduce((sum, chunk) => sum + chunk.length, 0);
    if (total === 0) throw new Error('下载结果为空');
    const ts = new Uint8Array(total);
    let offset = 0;
    for (const chunk of orderedChunks) {
      ts.set(chunk, offset);
      offset += chunk.length;
    }
    const format = String(options.format || 'TS').toUpperCase();
    const fragmentedMp4 = segments.some((segment) => segment.mapUri);
    const bytes =
      format === 'MP4' && !fragmentedMp4 ? await transmuxMp4(ts) : ts;
    if (!bytes.length) throw new Error('下载结果为空');
    const outputFormat = fragmentedMp4 ? 'MP4' : format;
    const extension = outputFormat === 'MP4' ? 'mp4' : 'ts';
    const filename = `${String(options.title || 'video').replace(/[\\/:*?"<>|]/g, '_')}.${extension}`;
    const blob = new Blob([bytes], {
      type: outputFormat === 'MP4' ? 'video/mp4' : 'video/mp2t',
    });
    const saveImpl = options.saveImpl || saveBlob;
    return saveImpl(blob, filename);
  }

  return {
    createDownloadController,
    downloadHls,
    filterSegments,
    parseMediaPlaylist,
  };
});
