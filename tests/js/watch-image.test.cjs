const test = require('node:test');
const assert = require('node:assert/strict');

const { imageUrl } = require('../../static/features/watch/image-url.js');

test('direct image mode preserves remote and local images', () => {
  assert.equal(
    imageUrl('https://img.example/a.jpg', { mode: 'direct' }),
    'https://img.example/a.jpg',
  );
  assert.equal(imageUrl('/static/cover.jpg', { mode: 'direct' }), '/static/cover.jpg');
});

test('server image mode uses the native bounded proxy', () => {
  assert.equal(
    imageUrl('https://img.example/a.jpg', { mode: 'proxy' }),
    '/api/v1/life/watch/proxy?url=https%3A%2F%2Fimg.example%2Fa.jpg',
  );
});

test('custom image proxy supports url placeholders and suffix forms', () => {
  assert.equal(
    imageUrl('https://img.example/a.jpg', {
      mode: 'custom',
      customProxy: 'https://proxy.example/?url={url}',
    }),
    'https://proxy.example/?url=https%3A%2F%2Fimg.example%2Fa.jpg',
  );
  assert.equal(
    imageUrl('https://img.example/a.jpg', {
      mode: 'custom',
      customProxy: 'https://proxy.example/?url=',
    }),
    'https://proxy.example/?url=https%3A%2F%2Fimg.example%2Fa.jpg',
  );
  assert.equal(
    imageUrl('https://img.example/a.jpg', {
      mode: 'custom',
      customProxy: 'https://proxy.example/convert?token=demo',
    }),
    'https://proxy.example/convert?token=demo&https%3A%2F%2Fimg.example%2Fa.jpg',
  );
});

test('unsafe, incomplete and local image inputs are not sent to custom proxies', () => {
  assert.equal(imageUrl('', { mode: 'proxy' }), '');
  assert.equal(
    imageUrl('javascript:alert(1)', { mode: 'custom', customProxy: 'https://proxy.example/?url=' }),
    '',
  );
  assert.equal(
    imageUrl('https://img.example/a.jpg', {
      mode: 'custom',
      customProxy: 'javascript:alert(1)',
    }),
    '/api/v1/life/watch/proxy?url=https%3A%2F%2Fimg.example%2Fa.jpg',
  );
});
