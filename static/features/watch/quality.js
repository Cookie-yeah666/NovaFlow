(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.NovaWatchQuality = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  function qualityLabel(result) {
    if (!result) return '待探测';
    if (result.error) return '测速失败';
    const height = Number(result.height || 0);
    return height > 0 ? `${height}P` : '未知';
  }

  function sortQualitySources(sources, results) {
    const bySource = new Map(
      (Array.isArray(results) ? results : []).map((item) => [
        item.source_id || item.sourceKey,
        item,
      ]),
    );
    return [...(sources || [])].sort((left, right) => {
      const leftResult =
        bySource.get(left.id || left.key || left.sourceKey) || {};
      const rightResult =
        bySource.get(right.id || right.key || right.sourceKey) || {};
      const leftScore = leftResult.error ? -1 : Number(leftResult.height || 0);
      const rightScore = rightResult.error ? -1 : Number(rightResult.height || 0);
      if (rightScore !== leftScore) return rightScore - leftScore;
      return Number(leftResult.ms || leftResult.latency_ms || 1e9) -
        Number(rightResult.ms || rightResult.latency_ms || 1e9);
    });
  }

  return { qualityLabel, sortQualitySources };
});
