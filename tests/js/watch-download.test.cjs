const test = require('node:test');
const assert = require('node:assert/strict');

const {
  downloadHls,
  parseMediaPlaylist,
} = require('../../static/features/watch/download.js');

const MANIFEST = `#EXTM3U
#EXT-X-VERSION:3
#EXTINF:2,
seg1.ts
#EXTINF:2,
seg2.ts
#EXT-X-ENDLIST`;

test('downloads every segment and saves one non-empty file', async () => {
  const saved = [];
  const result = await downloadHls({
    manifestUrl: 'https://cdn.example/index.m3u8',
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      arrayBuffer: async () =>
        new TextEncoder().encode(url.endsWith('.m3u8') ? MANIFEST : 'data').buffer,
    }),
    saveImpl: async (blob) => {
      saved.push(blob);
      return { name: 'video.ts' };
    },
  });
  assert.equal(result.name, 'video.ts');
  assert.equal(saved.length, 1);
  assert.ok(saved[0].size > 0);
});

test('cancel aborts without saving an empty file', async () => {
  const controller = new AbortController();
  controller.abort();
  let saved = 0;
  await assert.rejects(
    downloadHls({
      manifestUrl: 'https://cdn.example/index.m3u8',
      signal: controller.signal,
      fetchImpl: async () => {
        throw new DOMException('aborted', 'AbortError');
      },
      saveImpl: async () => {
        saved += 1;
      },
    }),
    /取消|abort/i,
  );
  assert.equal(saved, 0);
});

test('404 fails immediately and empty playlists are rejected', async () => {
  await assert.rejects(
    downloadHls({
      manifestUrl: 'https://cdn.example/index.m3u8',
      fetchImpl: async () => ({
        ok: false,
        status: 404,
        arrayBuffer: async () => new ArrayBuffer(0),
      }),
      saveImpl: async () => {},
    }),
    /404/,
  );
  assert.deepEqual(parseMediaPlaylist('#EXTM3U\n#EXT-X-ENDLIST', 'https://cdn.example/a.m3u8'), []);
});

test('AES-128 encrypted segments are decrypted before saving', async () => {
  const keyBytes = new Uint8Array(16).fill(7);
  const iv = new Uint8Array(16);
  const plain = new TextEncoder().encode('decrypted-segment');
  const cryptoKey = await crypto.subtle.importKey(
    'raw',
    keyBytes,
    { name: 'AES-CBC' },
    false,
    ['encrypt'],
  );
  const encrypted = new Uint8Array(
    await crypto.subtle.encrypt({ name: 'AES-CBC', iv }, cryptoKey, plain),
  );
  const manifest = `#EXTM3U
#EXT-X-KEY:METHOD=AES-128,URI="key.bin",IV=0x${'00'.repeat(16)}
#EXTINF:2,
encrypted.ts
#EXT-X-ENDLIST`;
  let savedBlob;

  await downloadHls({
    manifestUrl: 'https://cdn.example/index.m3u8',
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      arrayBuffer: async () =>
        (
          url.endsWith('index.m3u8')
            ? new TextEncoder().encode(manifest)
            : url.endsWith('key.bin')
              ? keyBytes
              : encrypted
        ).buffer,
    }),
    saveImpl: async (blob) => {
      savedBlob = blob;
      return { name: 'encrypted.ts' };
    },
  });

  assert.equal(
    new TextDecoder().decode(await savedBlob.arrayBuffer()),
    'decrypted-segment',
  );
});

test('ad cue segments are identified and excluded by default', async () => {
  const manifest = `#EXTM3U
#EXTINF:2,
content-1.ts
#EXT-X-CUE-OUT:15
#EXTINF:15,
ad.ts
#EXT-X-CUE-IN
#EXTINF:2,
content-2.ts
#EXT-X-ENDLIST`;
  const segments = parseMediaPlaylist(
    manifest,
    'https://cdn.example/index.m3u8',
  );
  assert.deepEqual(
    segments.map((segment) => segment.isAd),
    [false, true, false],
  );

  let savedBlob;
  await downloadHls({
    manifestUrl: 'https://cdn.example/index.m3u8',
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      arrayBuffer: async () =>
        new TextEncoder().encode(
          url.endsWith('index.m3u8')
            ? manifest
            : url.split('/').at(-1).replace('.ts', ''),
        ).buffer,
    }),
    saveImpl: async (blob) => {
      savedBlob = blob;
      return { name: 'filtered.ts' };
    },
  });
  const text = new TextDecoder().decode(await savedBlob.arrayBuffer());
  assert.equal(text, 'content-1content-2');
});

test('segment downloads use bounded concurrency', async () => {
  let active = 0;
  let peak = 0;
  const segmentLines = Array.from(
    { length: 6 },
    (_, index) => `#EXTINF:1,\nsegment-${index}.ts`,
  ).join('\n');
  const manifest = `#EXTM3U\n${segmentLines}\n#EXT-X-ENDLIST`;

  await downloadHls({
    manifestUrl: 'https://cdn.example/index.m3u8',
    concurrency: 2,
    fetchImpl: async (url) => {
      if (url.endsWith('index.m3u8')) {
        return {
          ok: true,
          status: 200,
          arrayBuffer: async () => new TextEncoder().encode(manifest).buffer,
        };
      }
      active += 1;
      peak = Math.max(peak, active);
      await new Promise((resolve) => setTimeout(resolve, 5));
      active -= 1;
      return {
        ok: true,
        status: 200,
        arrayBuffer: async () => new Uint8Array([1]).buffer,
      };
    },
    saveImpl: async () => ({ name: 'bounded.ts' }),
  });

  assert.ok(peak <= 2, `expected peak <= 2, got ${peak}`);
});

test('fMP4 init maps are included and do not require TS transmuxing', async () => {
  const manifest = `#EXTM3U
#EXT-X-MAP:URI="init.mp4"
#EXTINF:2,
fragment.m4s
#EXT-X-ENDLIST`;
  let savedBlob;

  await downloadHls({
    manifestUrl: 'https://cdn.example/index.m3u8',
    format: 'MP4',
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      arrayBuffer: async () =>
        new TextEncoder().encode(
          url.endsWith('index.m3u8')
            ? manifest
            : url.endsWith('init.mp4')
              ? 'INIT'
              : 'SEGMENT',
        ).buffer,
    }),
    saveImpl: async (blob) => {
      savedBlob = blob;
      return { name: 'fragmented.mp4' };
    },
  });

  assert.equal(
    new TextDecoder().decode(await savedBlob.arrayBuffer()),
    'INITSEGMENT',
  );
});
