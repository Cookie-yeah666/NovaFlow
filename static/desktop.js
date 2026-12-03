(() => {
  'use strict';

  const runtimeToken = window.__STUDYFORGE_RUNTIME_TOKEN__
    || sessionStorage.getItem('studyforge_runtime_token')
    || localStorage.getItem('studyforge_runtime_token')
    || '';
  const nativeFetch = window.fetch.bind(window);
  const desktopState = {
    ready: null,
    role: 'unknown',
    capabilities: {},
    releases: null,
    releaseError: '',
    download: { status: 'idle', progress: 0, message: '' },
  };

  const esc = (value) => String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');

  function mergeHeaders(input, init) {
    const headers = new Headers(init.headers || (input instanceof Request ? input.headers : {}));
    if (runtimeToken) {
      headers.set('X-StudyForge-Runtime-Token', runtimeToken);
    }
    const method = String(init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (runtimeToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      headers.set('X-StudyForge-Runtime-Request', '1');
    }
    return headers;
  }

  window.fetch = async (input, init = {}) => {
    const rawUrl = input instanceof Request ? input.url : String(input);
    const url = new URL(rawUrl, window.location.href);
    if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/v1/')) {
      return nativeFetch(input, init);
    }
    return nativeFetch(input, {
      credentials: 'same-origin',
      ...init,
      headers: mergeHeaders(input, init),
    });
  };

  const nativeXhrOpen = XMLHttpRequest.prototype.open;
  const nativeXhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.__studyForgeRequest = {
      method: String(method || 'GET').toUpperCase(),
      url: String(url || ''),
    };
    return nativeXhrOpen.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.send = function (...args) {
    try {
      const requestUrl = new URL(
        this.__studyForgeRequest?.url || '',
        window.location.href,
      );
      if (
        runtimeToken
        && requestUrl.origin === window.location.origin
        && requestUrl.pathname.startsWith('/api/v1/')
      ) {
        this.setRequestHeader('X-StudyForge-Runtime-Token', runtimeToken);
        if (!['GET', 'HEAD', 'OPTIONS'].includes(this.__studyForgeRequest.method)) {
          this.setRequestHeader('X-StudyForge-Runtime-Request', '1');
        }
      }
    } catch {
      // Browser mode and malformed URLs continue to use their normal request path.
    }
    return nativeXhrSend.apply(this, args);
  };

  function runtimeInvoke(command, args = {}) {
    const invoke = window.__TAURI__?.core?.invoke || window.__TAURI__?.invoke;
    return typeof invoke === 'function' ? invoke(command, args) : Promise.reject(new Error('Desktop bridge unavailable'));
  }

  let runtimeHealthTimer = 0;

  function showRuntimeStoppedBanner(detail = '') {
    let banner = document.querySelector('#runtime-stopped-banner');
    if (!banner) {
      banner = document.createElement('section');
      banner.id = 'runtime-stopped-banner';
      banner.className = 'runtime-stopped-banner';
      banner.innerHTML = `
        <div>
          <strong>本地服务已停止</strong>
          <p>导入、问答和保存暂时不可用。应用数据仍在，可以重启本地服务后继续。</p>
          <small>日志：应用兼容数据目录中的 logs/runtime.log</small>
        </div>
        <button type="button" data-runtime-restart>重启服务</button>
      `;
      document.body.appendChild(banner);
    }
    const message = banner.querySelector('p');
    if (message && detail) message.textContent = detail;
  }

  async function checkRuntimeHealth() {
    if (desktopState.role !== 'desktop-local') return;
    try {
      const response = await nativeFetch('/api/v1/health', {
        cache: 'no-store',
        credentials: 'same-origin',
        headers: runtimeToken
          ? { 'X-StudyForge-Runtime-Token': runtimeToken }
          : {},
      });
      if (!response.ok) throw new Error(`Runtime 健康检查 ${response.status}`);
    } catch (error) {
      showRuntimeStoppedBanner(`本地 Runtime 没有响应：${error.message}`);
    }
  }

  function startRuntimeHealthMonitor() {
    if (runtimeHealthTimer || desktopState.role !== 'desktop-local') return;
    runtimeHealthTimer = window.setInterval(checkRuntimeHealth, 5000);
  }

  async function loadRuntimeStatus() {
    try {
      const response = await nativeFetch('/api/v1/runtime/status', {
        credentials: 'same-origin',
        headers: runtimeToken
          ? { 'X-StudyForge-Runtime-Token': runtimeToken }
          : {},
      });
      if (!response.ok) throw new Error(`Runtime 状态 ${response.status}`);
      const data = await response.json();
      desktopState.role = data.role || 'unknown';
      desktopState.capabilities = data.capabilities || {};
      document.body.dataset.runtimeRole = desktopState.role;
      updateRuntimeChrome();
      startRuntimeHealthMonitor();
    } catch (error) {
      desktopState.role = 'unknown';
      desktopState.capabilities = {};
      console.warn('NovaFlow runtime status unavailable', error);
    }
  }

  function updateRuntimeChrome() {
    const chip = document.querySelector('#runtime-mode-chip');
    if (chip) {
      chip.classList.toggle('is-local', desktopState.role === 'desktop-local');
      chip.textContent = desktopState.role === 'desktop-local'
        ? '本机完整模式'
        : desktopState.role === 'cloud'
          ? '云端轻量模式'
          : '网页版';
    }
    document.querySelectorAll('.nav-item').forEach((item) => {
      item.classList.remove('needs-desktop');
    });
  }

  function isCloud() {
    return desktopState.role === 'cloud';
  }

  function allowed(capability) {
    return desktopState.capabilities[capability]?.allowed !== false;
  }

  function capabilityReason(capability) {
    return desktopState.capabilities[capability]?.reason || '需要 NovaFlow Desktop';
  }

  function detectPlatform() {
    const raw = navigator.userAgentData?.platform || navigator.platform || '';
    const platform = /win/i.test(raw) ? 'windows' : /mac/i.test(raw) ? 'macos' : /linux/i.test(raw) ? 'linux' : 'unknown';
    const arch = /arm64|aarch64/i.test(navigator.userAgent) ? 'arm64' : 'x64';
    return { platform, arch, label: `${platform === 'windows' ? 'Windows' : platform === 'macos' ? 'macOS' : platform === 'linux' ? 'Linux' : '当前系统'} · ${arch.toUpperCase()}` };
  }

  function formatBytes(value) {
    const size = Number(value || 0);
    if (!size) return '等待官方清单';
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
  }

  function releaseArtifact(kind) {
    const release = desktopState.releases?.releases?.[kind];
    if (!release?.artifacts) return null;
    const target = detectPlatform();
    const item = release.artifacts.find((artifact) => artifact.platform === target.platform && artifact.arch === target.arch);
    return item ? { ...item, version: release.version, channel: release.channel || 'stable' } : null;
  }

  function renderDownloadBody() {
    const target = detectPlatform();
    const artifact = releaseArtifact('desktop');
    if (!desktopState.releases) {
      return `<div class="desktop-download-notice">正在读取官方版本清单…</div>`;
    }
    if (!desktopState.releases.configured) {
      return `
        <div class="desktop-release-card">
          <span class="desktop-release-kicker">Official release</span>
          <h3>Desktop 安装包尚未发布</h3>
          <p>当前环境没有配置官方版本清单。页面不会用示例地址伪装成可下载安装包。</p>
          <div class="desktop-release-meta">
            <div><span>当前系统</span><strong>${esc(target.label)}</strong></div>
            <div><span>稳定版本</span><strong>待发布</strong></div>
            <div><span>完整性校验</span><strong>SHA256 + Ed25519</strong></div>
          </div>
          <div class="desktop-download-notice">发布者需要先上传签名后的 Desktop 与 Runtime 清单；公开演示环境只展示能力边界。</div>
        </div>`;
    }
    if (!artifact) {
      return `
        <div class="desktop-release-card">
          <span class="desktop-release-kicker">Platform support</span>
          <h3>当前系统暂不支持</h3>
          <p>${esc(target.label)} 没有匹配的官方安装包。请使用 Windows 10/11 x64，或查看其他官方渠道。</p>
        </div>`;
    }
    const trusted = desktopState.releases.trusted === true;
    const progress = desktopState.download;
    return `
      <div class="desktop-release-card">
        <span class="desktop-release-kicker">Official release · ${esc(artifact.channel)}</span>
        <h3>NovaFlow Desktop ${esc(artifact.version)}</h3>
        <p>完整本地学习工作台，包含 Agent、终端、Science Worker、本地资料与项目快照。</p>
        <div class="desktop-release-meta">
          <div><span>当前系统</span><strong>${esc(target.label)}</strong></div>
          <div><span>安装包</span><strong>${esc(formatBytes(artifact.size))}</strong></div>
          <div><span>SHA256</span><strong>${esc(String(artifact.sha256 || '').slice(0, 16))}…</strong></div>
        </div>
        <div class="desktop-release-actions">
          <button type="button" data-desktop-download ${progress.status === 'downloading' || !trusted ? 'disabled' : ''}>${progress.status === 'downloading' ? '正在下载' : progress.status === 'verified' ? '重新下载' : '下载并校验'}</button>
          ${trusted ? `<a class="is-secondary" href="${esc(artifact.url)}" target="_blank" rel="noopener">浏览器直接下载</a>` : ''}
          <button type="button" class="is-secondary" data-desktop-launch>打开 Desktop</button>
        </div>
        ${trusted ? '' : '<div class="desktop-download-notice is-error">官方版本清单签名未通过，本页面已禁用安装包下载。请等待发布者修复签名。</div>'}
        ${progress.status !== 'idle' ? `<div class="desktop-download-progress"><div><i style="--desktop-progress:${Math.max(0, Math.min(100, progress.progress))}%"></i></div><p>${esc(progress.message)}</p></div>` : ''}
        ${progress.status === 'failed' ? `<div class="desktop-download-notice is-error">${esc(progress.message)}</div>` : ''}
      </div>`;
  }

  function renderDownloadCenter() {
    const body = document.querySelector('#desktop-portal');
    if (!body) return;
    body.innerHTML = `
      <div class="desktop-download-backdrop" data-desktop-close>
        <section class="desktop-download-dialog" role="dialog" aria-modal="true" aria-labelledby="desktop-download-title">
          <header class="desktop-download-head">
            <div>
              <span class="desktop-download-kicker">NovaFlow Desktop</span>
              <h2 id="desktop-download-title">把重活留在自己的电脑上。</h2>
              <p>项目文件、实验原始数据、终端和快照都在本机。云端只保留账号与允许同步的结构化学习记录。</p>
            </div>
            <button type="button" class="desktop-download-close" data-desktop-close aria-label="关闭">关闭</button>
          </header>
          <div class="desktop-download-body">
            ${renderDownloadBody()}
            <aside class="desktop-safety-card">
              <p>安装前先确认来源。官方包必须通过 SHA256 与 Ed25519 签名校验。</p>
              <div><span>项目文件</span><strong>仅保存在本机</strong></div>
              <div><span>Agent 执行</span><strong>仅 Desktop 本地</strong></div>
              <div><span>实验数据</span><strong>不上传云端备份</strong></div>
              <div><span>卸载默认</span><strong>保留用户数据</strong></div>
            </aside>
          </div>
        </section>
      </div>`;
  }

  async function openDownloadCenter() {
    desktopState.download = { status: 'idle', progress: 0, message: '' };
    renderDownloadCenter();
    if (!desktopState.releases) {
      try {
        const response = await window.fetch('/api/v1/desktop/releases');
        if (!response.ok) throw new Error(`版本清单 ${response.status}`);
        desktopState.releases = await response.json();
      } catch (error) {
        desktopState.releases = { configured: false, releases: {}, message: error.message };
      }
      renderDownloadCenter();
    }
  }

  function closeDownloadCenter() {
    const portal = document.querySelector('#desktop-portal');
    if (portal) portal.innerHTML = '';
  }

  async function downloadArtifact() {
    const artifact = releaseArtifact('desktop');
    if (!artifact) return;
    desktopState.download = { status: 'downloading', progress: 0, message: '正在连接下载地址…' };
    renderDownloadCenter();
    try {
      const response = await nativeFetch(artifact.url, { mode: 'cors' });
      if (!response.ok || !response.body) throw new Error(`下载失败 (${response.status})`);
      const total = Number(response.headers.get('content-length') || artifact.size || 0);
      const reader = response.body.getReader();
      const chunks = [];
      let received = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value);
        received += value.length;
        desktopState.download.progress = total ? received / total * 100 : 0;
        desktopState.download.message = total
          ? `${formatBytes(received)} / ${formatBytes(total)}`
          : `已下载 ${formatBytes(received)}`;
        const bar = document.querySelector('.desktop-download-progress i');
        const text = document.querySelector('.desktop-download-progress p');
        if (bar) bar.style.setProperty('--desktop-progress', `${desktopState.download.progress}%`);
        if (text) text.textContent = desktopState.download.message;
      }
      desktopState.download.message = '正在校验 SHA256…';
      renderDownloadCenter();
      const data = new Blob(chunks);
      const buffer = await data.arrayBuffer();
      const digest = await crypto.subtle.digest('SHA-256', buffer);
      const hash = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
      if (hash.toLowerCase() !== String(artifact.sha256).toLowerCase()) {
        throw new Error('SHA256 校验失败，文件未保存');
      }
      desktopState.download = { status: 'verified', progress: 100, message: 'SHA256 校验通过，安装包可保存。' };
      renderDownloadCenter();
      const objectUrl = URL.createObjectURL(data);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = `NovaFlow-${artifact.version}-${artifact.platform}-${artifact.arch}.exe`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 30000);
    } catch (error) {
      desktopState.download = {
        status: 'failed',
        progress: 0,
        message: `${error.message}。可重试，或使用“浏览器直接下载”。`,
      };
      renderDownloadCenter();
    }
  }

  function agentDemo() {
    return `
      <section class="agent-view desktop-demo">
        <div class="desktop-demo-banner">
          <div><strong>演示数据 · Coding Agent 在 Desktop 中执行</strong><p>云端不读取你的项目，也不运行命令。下列文件、Diff 和终端输出只用于展示工作方式。</p></div>
          <button type="button" data-open-desktop>获取 NovaFlow Desktop</button>
        </div>
        <div class="desktop-demo-shell">
          <aside class="desktop-demo-panel">
            <span class="desktop-demo-label">演示工作区</span>
            <h2 style="margin-top:10px">实验数据分析</h2>
            <div class="desktop-demo-tree">
              <div>▾ analysis/</div><div>clean.py</div><div>fit_model.py</div>
              <div>▾ tests/</div><div>test_fit.py</div><div>README.md</div>
            </div>
          </aside>
          <main class="desktop-demo-panel">
            <span class="desktop-demo-label">任务计划</span>
            <div class="desktop-demo-steps">
              <div class="desktop-demo-step"><span>1</span><div><h3>定位数据与测试</h3><p>只读取关联文件，修改前建立快照。</p></div></div>
              <div class="desktop-demo-step"><span>2</span><div><h3>修改拟合流程</h3><p>先生成 Diff，再应用并运行真实 pytest。</p></div></div>
              <div class="desktop-demo-step"><span>3</span><div><h3>验证并回滚</h3><p>测试失败可自动修复；用户后续修改不会被覆盖。</p></div></div>
            </div>
            <div class="desktop-demo-message"><strong>NovaFlow Agent</strong><p>我已找到缺失值处理的问题。下面的修改只会发生在你的 Desktop 工作区。</p></div>
            <div class="desktop-demo-terminal"><b>$ python -m pytest -q</b><br>...... [100%]<br>6 passed in 1.42s</div>
          </main>
          <aside class="desktop-demo-panel">
            <span class="desktop-demo-label">Diff 与状态</span>
            <div class="desktop-demo-diff">
              <div>@@ clean.py @@</div>
              <div class="is-del">- frame.fillna(0)</div>
              <div class="is-add">+ frame.interpolate(limit_area="inside")</div>
            </div>
            <div class="desktop-demo-status">
              <div><span>执行位置</span><strong>本机 Desktop</strong></div>
              <div><span>快照</span><strong>已建立</strong></div>
              <div><span>终端</span><strong>真实运行</strong></div>
              <div><span>云端文件</span><strong>无</strong></div>
            </div>
          </aside>
        </div>
      </section>`;
  }

  function scienceDemo() {
    return `
      <section class="science-workbench desktop-demo desktop-science-demo">
        <header class="science-hero">
          <div class="desktop-demo-banner" style="margin:0;border-color:rgba(187,225,213,.34);background:rgba(255,255,255,.08)">
            <div><strong style="color:#effaf6">演示数据 · 科研计算在 Desktop 中执行</strong><p style="color:#bdd6ce">原始数据、计算子进程、图表和报告保存在本机，云端不接收实验文件。</p></div>
            <button type="button" data-open-desktop>获取 NovaFlow Desktop</button>
          </div>
        </header>
        <div class="science-layout" style="margin-top:18px">
          <main class="science-main">
            <section class="science-card">
              <div class="science-card-head"><div><span class="desktop-demo-label">演示项目</span><h2 style="margin-top:8px">金属电阻温度系数测量</h2><p>数据版本 v3 · 线性回归 · 不确定度合成</p></div><span class="science-pill science-pill--ok">结果可追溯</span></div>
              <div class="desktop-demo-chart">${[36, 46, 54, 63, 72, 84].map((height) => `<span style="--bar:${height}"></span>`).join('')}</div>
              <div class="science-stat-grid">
                <div class="science-stat"><span>拟合斜率</span><strong>0.00412</strong></div>
                <div class="science-stat"><span>R²</span><strong>0.998</strong></div>
                <div class="science-stat"><span>合成不确定度</span><strong>0.00008</strong></div>
                <div class="science-stat"><span>数据位置</span><strong>本机</strong></div>
              </div>
            </section>
          </main>
          <aside class="science-sidebar">
            <section class="science-card"><h3>本地计算链路</h3><div class="desktop-demo-steps"><div class="desktop-demo-step"><span>✓</span><div><h3>数据校验</h3><p>缺失、单位与异常值口径由用户确认。</p></div></div><div class="desktop-demo-step"><span>✓</span><div><h3>注册方法运行</h3><p>独立子进程带超时、取消和资源限制。</p></div></div><div class="desktop-demo-step"><span>✓</span><div><h3>报告与图表</h3><p>版本、参数和依赖全部可追溯。</p></div></div></div></section>
          </aside>
        </div>
      </section>`;
  }

  function handleClick(event) {
    if (event.target.closest('[data-open-desktop], #desktop-download-button')) {
      event.preventDefault();
      openDownloadCenter();
      return;
    }
    if (event.target.closest('[data-runtime-restart]')) {
      const button = event.target.closest('[data-runtime-restart]');
      button.disabled = true;
      button.textContent = '正在重启…';
      runtimeInvoke('desktop_restart').catch((error) => {
        button.disabled = false;
        button.textContent = '再次尝试';
        showRuntimeStoppedBanner(`本地服务重启失败：${error}`);
      });
      return;
    }
    if (event.target.closest('[data-desktop-close]')) {
      const backdrop = event.target.closest('[data-desktop-close]');
      if (backdrop.classList.contains('desktop-download-backdrop') && event.target !== backdrop && !event.target.closest('.desktop-download-close')) return;
      closeDownloadCenter();
      return;
    }
    if (event.target.closest('[data-desktop-download]')) {
      event.preventDefault();
      downloadArtifact();
      return;
    }
    if (event.target.closest('[data-desktop-launch]')) {
      window.location.href = 'studyforge://open';
    }
  }

  document.addEventListener('click', handleClick);
  desktopState.ready = loadRuntimeStatus();
  window.StudyForgeDesktop = {
    state: desktopState,
    ready: desktopState.ready,
    isCloud,
    allowed,
    capabilityReason,
    openDownloadCenter,
    renderAgentDemo: agentDemo,
    renderScienceDemo: scienceDemo,
  };
})();
