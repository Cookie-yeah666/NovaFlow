const test = require('node:test');
const assert = require('node:assert/strict');

const {
  sortQualitySources,
  qualityLabel,
} = require('../../static/features/watch/quality.js');

test('quality labels distinguish unknown and failed probes', () => {
  assert.equal(qualityLabel({ height: 1080 }), '1080P');
  assert.equal(qualityLabel({ height: null }), '未知');
  assert.equal(qualityLabel({ error: 'timeout' }), '测速失败');
});

test('quality sorting puts higher working sources first', () => {
  const sources = [
    { id: 'a', name: 'A' },
    { id: 'b', name: 'B' },
    { id: 'c', name: 'C' },
  ];
  const results = [
    { source_id: 'a', height: 720, error: '' },
    { source_id: 'b', height: 1080, error: '' },
    { source_id: 'c', height: null, error: 'timeout' },
  ];
  assert.deepEqual(
    sortQualitySources(sources, results).map((item) => item.id),
    ['b', 'a', 'c'],
  );
});
