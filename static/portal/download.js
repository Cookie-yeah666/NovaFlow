(() => {
  'use strict';

  const panel = document.querySelector('#release-panel');
  if (!panel) return;

  const esc = (value) => String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');

  function platform() {
    const raw = navigator.userAgentData?.platform || navigator.platform || '';
    return /win/i.test(raw) ? 'windows' : /mac/i.test(raw) ? 'macos' : /linux/i.test(raw) ? 'linux' : 'unknown';
  }

  function arch() {
    return /arm64|aarch64/i.test(navigator.userAgent) ? 'arm64' : 'x64';
  }

  function formatBytes(value) {
    const size = Number(value || 0);
    if (!size) return '未知';
    return size > 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${(size / 1024).toFixed(1)} KB`;
  }

  function renderUnavailable(payload) {
    panel.dataset.state = 'blocked';
    panel.innerHTML = `
      <div class="release-head">
        <div><span class="utility-kicker">Official release channel</span><h2>Desktop 安装包尚未发布</h2><p>${esc(payload.message || '当前部署没有配置签名后的官方发布清单。')}</p></div>
        <span class="release-status">未开放</span>
      </div>
      <div class="release-meta">
        <div><span>当前平台</span><strong>${esc(platform())} · ${esc(arch()).toUpperCase()}</strong></div>
        <div><span>签名状态</span><strong>${payload.trusted ? '已通过' : '等待官方清单'}</strong></div>
        <div><span>下载行为</span><strong>未生成地址</strong></div>
      </div>`;
  }

  function renderRelease(payload) {
    const release = payload.releases?.desktop;
    const artifact = release?.artifacts?.find((item) => item.platform === platform() && item.arch === arch());
    if (!payload.configured || !release || !artifact) {
      renderUnavailable(payload.configured ? { message: '当前平台没有匹配的官方安装包。' } : payload);
      return;
    }
    if (payload.trusted !== true) {
      renderUnavailable({ message: '发布清单签名未通过，下载已禁用。', trusted: false });
      return;
    }
    panel.dataset.state = 'ready';
    panel.innerHTML = `
      <div class="release-head">
        <div><span class="utility-kicker">Verified official release</span><h2>NovaFlow Desktop ${esc(release.version)}</h2><p>已找到匹配当前平台的签名产物。下载前仍会校验 SHA256。</p></div>
        <span class="release-status">可下载</span>
      </div>
      <div class="release-meta">
        <div><span>平台</span><strong>${esc(platform())} · ${esc(arch()).toUpperCase()}</strong></div>
        <div><span>大小</span><strong>${esc(formatBytes(artifact.size))}</strong></div>
        <div><span>SHA256</span><strong>${esc(String(artifact.sha256 || '').slice(0, 20))}…</strong></div>
      </div>
      <div class="download-list"><div class="download-row"><span>${esc(artifact.url)}</span><a href="${esc(artifact.url)}" rel="noopener">打开官方下载地址</a></div></div>`;
  }

  fetch(panel.dataset.releaseEndpoint, { credentials: 'same-origin' })
    .then((response) => {
      if (!response.ok) throw new Error(`发布清单读取失败 (${response.status})`);
      return response.json();
    })
    .then(renderRelease)
    .catch((error) => renderUnavailable({ message: error.message }));
})();
