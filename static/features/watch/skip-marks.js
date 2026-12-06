(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchSkipMarks = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function normalizeSkipTitle(value) {
    return String(value || '')
      .trim()
      .replace(/[\s\p{P}\p{S}]+/gu, '')
      .toLowerCase();
  }

  function segmentBounds(segment, duration) {
    if (segment.type === 'ending') {
      const tail = Number(segment.endingTail || 0);
      return [Math.max(0, duration - tail), duration];
    }
    return [Number(segment.start || 0), Number(segment.end || 0)];
  }

  function activeSkipSegment(mark, currentTime, duration) {
    if (!mark?.enabled || !Array.isArray(mark.segments)) return null;
    for (const segment of mark.segments) {
      const [start, end] = segmentBounds(segment, duration);
      if (currentTime >= start && currentTime < end) return segment;
    }
    return null;
  }

  return { activeSkipSegment, normalizeSkipTitle, segmentBounds };
});
