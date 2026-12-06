(function (root) {
  'use strict';

  function attachLongPress(video, options = {}) {
    const holdMs = Number(options.holdMs || 800);
    const boostedRate = Number(options.rate || 3);
    let timer = null;
    let previousRate = 1;
    const stop = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      if (video.playbackRate === boostedRate) {
        video.playbackRate = previousRate;
        options.onEnd?.();
      }
    };
    const start = () => {
      stop();
      timer = setTimeout(() => {
        previousRate = video.playbackRate || 1;
        video.playbackRate = boostedRate;
        options.onStart?.(boostedRate);
      }, holdMs);
    };
    video.addEventListener('pointerdown', start);
    video.addEventListener('pointerup', stop);
    video.addEventListener('pointercancel', stop);
    video.addEventListener('pointerleave', stop);
    return () => {
      stop();
      video.removeEventListener('pointerdown', start);
      video.removeEventListener('pointerup', stop);
      video.removeEventListener('pointercancel', stop);
      video.removeEventListener('pointerleave', stop);
    };
  }

  root.NovaWatchTouch = { attachLongPress };
})(typeof globalThis !== 'undefined' ? globalThis : window);
