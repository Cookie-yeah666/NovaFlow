const test = require('node:test');
const assert = require('node:assert/strict');

const { keyboardAction } = require('../../static/features/watch/controls.js');

test('player keyboard map covers playback, seek, volume, fullscreen and episodes', () => {
  assert.equal(keyboardAction({ key: ' ', altKey: false }), 'toggle');
  assert.equal(keyboardAction({ key: 'ArrowLeft', altKey: false }), 'seekBack');
  assert.equal(keyboardAction({ key: 'ArrowRight', altKey: false }), 'seekForward');
  assert.equal(keyboardAction({ key: 'ArrowUp', altKey: false }), 'volumeUp');
  assert.equal(keyboardAction({ key: 'ArrowDown', altKey: false }), 'volumeDown');
  assert.equal(keyboardAction({ key: 'f', altKey: false }), 'fullscreen');
  assert.equal(keyboardAction({ key: 'ArrowLeft', altKey: true }), 'prevEpisode');
  assert.equal(keyboardAction({ key: 'ArrowRight', altKey: true }), 'nextEpisode');
});

test('unmapped keyboard actions return null', () => {
  assert.equal(keyboardAction({ key: 'x', altKey: false }), null);
});
