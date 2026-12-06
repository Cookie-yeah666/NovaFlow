(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchControls = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function keyboardAction(event) {
    const key = String(event?.key || '').toLowerCase();
    if (event?.altKey) {
      if (key === 'arrowleft') return 'prevEpisode';
      if (key === 'arrowright') return 'nextEpisode';
      return null;
    }
    if (key === ' ') return 'toggle';
    if (key === 'arrowleft') return 'seekBack';
    if (key === 'arrowright') return 'seekForward';
    if (key === 'arrowup') return 'volumeUp';
    if (key === 'arrowdown') return 'volumeDown';
    if (key === 'f') return 'fullscreen';
    return null;
  }

  return { keyboardAction };
});
