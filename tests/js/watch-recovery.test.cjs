const test = require('node:test');
const assert = require('node:assert/strict');

const {
  decidePlaybackAction,
  createRecoveryState,
} = require('../../static/features/watch/playback-recovery.js');

test('network errors use bounded exponential backoff then proxy', () => {
  assert.deepEqual(
    decidePlaybackAction('network', { networkAttempts: 0, proxied: false }),
    { action: 'retry', delayMs: 800 },
  );
  assert.deepEqual(
    decidePlaybackAction('network', { networkAttempts: 2, proxied: false }),
    { action: 'retry', delayMs: 3200 },
  );
  assert.deepEqual(
    decidePlaybackAction('network', { networkAttempts: 3, proxied: false }),
    { action: 'proxy', delayMs: 0 },
  );
  assert.deepEqual(
    decidePlaybackAction('network', { networkAttempts: 3, proxied: true }),
    { action: 'switchSource', delayMs: 0 },
  );
});

test('media errors recover once, swap audio second, then switch source', () => {
  assert.equal(
    decidePlaybackAction('media', { mediaAttempts: 0 }).action,
    'recoverMedia',
  );
  assert.equal(
    decidePlaybackAction('media', { mediaAttempts: 1 }).action,
    'swapAudio',
  );
  assert.equal(
    decidePlaybackAction('media', { mediaAttempts: 2 }).action,
    'switchSource',
  );
  assert.equal(
    decidePlaybackAction('format', {}).action,
    'switchSource',
  );
});

test('recovery state resets budgets after stable playback', () => {
  const state = createRecoveryState();
  state.networkAttempts = 3;
  state.mediaAttempts = 2;
  state.markHealthy(0);
  state.markHealthy(3100);
  assert.equal(state.networkAttempts, 0);
  assert.equal(state.mediaAttempts, 0);
});
