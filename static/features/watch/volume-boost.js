(function (root) {
  'use strict';

  function attachVolumeBoost(video, enabled) {
    if (!enabled || !root.AudioContext || video.dataset.volumeBoost === 'on') {
      return null;
    }
    try {
      const Context = root.AudioContext || root.webkitAudioContext;
      const context = new Context();
      const source = context.createMediaElementSource(video);
      const gain = context.createGain();
      gain.gain.value = 1.8;
      source.connect(gain);
      gain.connect(context.destination);
      video.dataset.volumeBoost = 'on';
      return () => {
        video.dataset.volumeBoost = '';
        source.disconnect();
        gain.disconnect();
        context.close();
      };
    } catch {
      return null;
    }
  }

  root.NovaWatchVolume = { attachVolumeBoost };
})(typeof globalThis !== 'undefined' ? globalThis : window);
