const test = require('node:test');
const assert = require('node:assert/strict');

const {
  isFlvUrl,
  liveProxyUrl,
} = require('../../static/features/watch/live-transport.js');

test('live transport recognizes HTTP-FLV without treating HLS as FLV', () => {
  assert.equal(isFlvUrl('https://live.example/room.flv?token=1'), true);
  assert.equal(isFlvUrl('https://live.example/list.m3u8'), false);
  assert.equal(isFlvUrl('https://live.example/segment.ts'), false);
});

test('live proxy URL uses the native watch endpoint', () => {
  assert.equal(
    liveProxyUrl('https://live.example/room.flv?token=1'),
    '/api/v1/life/watch/live/stream?url=https%3A%2F%2Flive.example%2Froom.flv%3Ftoken%3D1',
  );
});
