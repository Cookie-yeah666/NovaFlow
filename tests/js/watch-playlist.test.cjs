const test = require('node:test');
const assert = require('node:assert/strict');

const {
  filterAndRewritePlaylist,
} = require('../../static/features/watch/playlist-filter.js');

test('media playlist drops obvious ad segments and proxies remaining segments', () => {
  const source = `#EXTM3U
#EXT-X-VERSION:3
#EXTINF:5,
seg1.ts
#EXT-X-CUE-OUT:10
#EXTINF:10,
https://ads.example/preroll.ts
#EXT-X-CUE-IN
#EXTINF:5,
seg2.ts
#EXT-X-ENDLIST`;
  const result = filterAndRewritePlaylist(
    source,
    'https://cdn.example/show/index.m3u8',
    { proxy: true, adFilter: true },
  );
  assert.doesNotMatch(result, /preroll\.ts/);
  assert.match(result, /\/api\/v1\/life\/watch\/proxy\?url=https%3A%2F%2Fcdn\.example%2Fshow%2Fseg1\.ts/);
  assert.match(result, /\/api\/v1\/life\/watch\/proxy\?url=https%3A%2F%2Fcdn\.example%2Fshow%2Fseg2\.ts/);
});

test('master playlists are not filtered as if they were media segments', () => {
  const source = `#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=1280x720
720p.m3u8`;
  const result = filterAndRewritePlaylist(
    source,
    'https://cdn.example/master.m3u8',
    { proxy: false, adFilter: true },
  );
  assert.match(result, /https:\/\/cdn\.example\/720p\.m3u8/);
});
