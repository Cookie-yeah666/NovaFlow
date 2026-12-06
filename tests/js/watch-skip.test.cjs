const test = require('node:test');
const assert = require('node:assert/strict');

const {
  activeSkipSegment,
  normalizeSkipTitle,
} = require('../../static/features/watch/skip-marks.js');

test('normalized title shares marks across punctuation and spaces', () => {
  assert.equal(normalizeSkipTitle(' 漫长的季节 '), '漫长的季节');
  assert.equal(normalizeSkipTitle('漫长的季节！'), '漫长的季节');
});

test('active segment uses ending-relative anchor', () => {
  const marks = {
    enabled: true,
    segments: [
      { type: 'opening', start: 0, end: 90 },
      { type: 'ending', endingTail: 120 },
      { type: 'middle', start: 1200, end: 1320 },
    ],
  };
  assert.equal(activeSkipSegment(marks, 40, 2400).type, 'opening');
  assert.equal(activeSkipSegment(marks, 2290, 2400).type, 'ending');
  assert.equal(activeSkipSegment(marks, 1250, 2400).type, 'middle');
  assert.equal(activeSkipSegment(marks, 500, 2400), null);
});
