(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchRecovery = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function decidePlaybackAction(errorKind, state = {}) {
    if (errorKind === 'format') {
      return { action: 'switchSource', delayMs: 0 };
    }
    if (errorKind === 'media') {
      const attempts = Number(state.mediaAttempts || 0);
      if (attempts === 0) return { action: 'recoverMedia', delayMs: 300 };
      if (attempts === 1) return { action: 'swapAudio', delayMs: 300 };
      return { action: 'switchSource', delayMs: 0 };
    }
    if (errorKind === 'network') {
      const attempts = Number(state.networkAttempts || 0);
      if (attempts < 3) {
        return {
          action: 'retry',
          delayMs: Math.min(8000, 800 * 2 ** attempts),
        };
      }
      return state.proxied
        ? { action: 'switchSource', delayMs: 0 }
        : { action: 'proxy', delayMs: 0 };
    }
    return { action: 'report', delayMs: 0 };
  }

  function createRecoveryState() {
    return {
      networkAttempts: 0,
      mediaAttempts: 0,
      healthySince: -1,
      markHealthy(now = Date.now()) {
        if (this.healthySince < 0) this.healthySince = now;
        if (now - this.healthySince >= 3000) {
          this.networkAttempts = 0;
          this.mediaAttempts = 0;
        }
      },
      markFailure(kind) {
        this.healthySince = -1;
        if (kind === 'network') this.networkAttempts += 1;
        if (kind === 'media') this.mediaAttempts += 1;
      },
    };
  }

  return { decidePlaybackAction, createRecoveryState };
});
