(() => {
  'use strict';

  const MAX_FILES = 500;
  const MAX_TEXT_BYTES = 1024 * 1024;
  const SKIP_DIRS = new Set(['.git', 'node_modules', '.venv', 'dist', 'build', 'vendor']);
  const BLOCKED_FILES = new Set(['.env', '.env.local', '.env.production', '.npmrc', 'credentials.json', 'secrets.json']);
  const B = {
    handle: null,
    entries: [],
    selectedPath: '',
    selectedContent: '',
    editorContent: '',
    pending: null,
    changes: [],
    messages: [],
    search: '',
    busy: false,
    mobilePanel: '',
    notice: '',
  };

  const esc = (value) => window.escapeHtml(String(value ?? ''));
  const attr = (value) => window.escapeAttr(String(value ?? ''));
  const icon = (name) => window.icon(name);
  const update = () => window.render?.();

  function validatePath(path) {
    const raw = String(path || '').trim().replaceAll('\\', '/');
    const parts = raw.split('/');
    if (!raw || raw.length > 240 || raw.startsWith('/') || parts.some((part) => !part || part === '.' || part === '..' || /[<>:"|?*\x00-\x1f]/.test(part))) {
      throw new Error('文件名必须是所选文件夹内的相对路径，不能包含 .. 或系统保留字符');
    }
    if (parts.some((part) => BLOCKED_FILES.has(part.toLowerCase()) || SKIP_DIRS.has(part.toLowerCase()))) {
      throw new Error('敏感配置文件不能在此工作台修改');
    }
    return parts.join('/');
  }

  function parseCreate(text) {
    if (!/(创建|新建|生成|写一个)/.test(text)) return null;
    const name = text.match(/(?:名为|叫做?|文件名(?:是|为)?)\s*["“「']?([^\s"”」'，,。]+?\.[A-Za-z0-9]{1,12})(?=的?文件|[\s"”」'，,。]|$)/u)
      || text.match(/([^\s"”」'，,。]+?\.[A-Za-z0-9]{1,12})(?=的?文件|[\s"”」'，,。]|$)/u);
    const content = text.match(/(?:内容(?:是|为)|写入|内容[:：])\s*[：:,，]?\s*([\s\S]+)$/u);
    if (!name || !content) return null;
    let value = content[1].trim();
    const pairs = [['“', '”'], ['「', '」'], ['"', '"'], ["'", "'"]];
    for (const [left, right] of pairs) {
      if (value.startsWith(left) && value.endsWith(right)) {
        value = value.slice(left.length, -right.length);
        break;
      }
    }
    return { path: validatePath(name[1]), content: value };
  }

  async function permission() {
    if (!B.handle) throw new Error('请先选择本地文件夹');
    const options = { mode: 'readwrite' };
    if (await B.handle.queryPermission(options) === 'granted') return;
    if (await B.handle.requestPermission(options) !== 'granted') {
      throw new Error('没有获得该文件夹的读写权限');
    }
  }

  async function resolveFile(path, create = false) {
    const parts = validatePath(path).split('/');
    let parent = B.handle;
    for (const part of parts.slice(0, -1)) {
      parent = await parent.getDirectoryHandle(part, { create });
    }
    const name = parts.at(-1);
    return { parent, name, file: await parent.getFileHandle(name, { create }) };
  }

  async function readExisting(path) {
    try {
      const { file } = await resolveFile(path);
      const blob = await file.getFile();
      if (blob.size > MAX_TEXT_BYTES) throw new Error('文件超过 1 MB，浏览器工作台不读取它');
      const bytes = await blob.arrayBuffer();
      if (new Uint8Array(bytes).includes(0)) throw new Error('当前文件不是纯文本，浏览器工作台不修改它');
      try {
        return { exists: true, content: new TextDecoder('utf-8', { fatal: true }).decode(bytes) };
      } catch (error) {
        throw new Error('当前文件不是 UTF-8 文本，浏览器工作台不修改它');
      }
    } catch (error) {
      if (error?.name === 'NotFoundError') return { exists: false, content: '' };
      throw error;
    }
  }

  async function refreshTree() {
    if (!B.handle) return;
    const entries = [];
    const walk = async (directory, prefix = '', depth = 0) => {
      if (depth > 6 || entries.length >= MAX_FILES) return;
      const children = [];
      for await (const [name, handle] of directory.entries()) children.push({ name, handle });
      children.sort((a, b) => Number(b.handle.kind === 'directory') - Number(a.handle.kind === 'directory') || a.name.localeCompare(b.name, 'zh-CN'));
      for (const { name, handle } of children) {
        if (entries.length >= MAX_FILES) return;
        if (handle.kind === 'directory' && SKIP_DIRS.has(name)) continue;
        if (BLOCKED_FILES.has(name.toLowerCase())) continue;
        const path = prefix ? `${prefix}/${name}` : name;
        entries.push({ path, name, kind: handle.kind, depth });
        if (handle.kind === 'directory') await walk(handle, path, depth + 1);
      }
    };
    await walk(B.handle);
    B.entries = entries;
    update();
  }

  async function chooseFolder() {
    if (typeof window.showDirectoryPicker !== 'function') {
      B.notice = '当前浏览器不能授权本地文件夹。请使用最新版 Chrome 或 Edge，或使用 NovaFlow Desktop。';
      update();
      return;
    }
    try {
      B.handle = await window.showDirectoryPicker({ mode: 'readwrite' });
      B.selectedPath = '';
      B.selectedContent = '';
      B.editorContent = '';
      B.pending = null;
      B.changes = [];
      B.notice = `已连接「${B.handle.name}」。文件只在你授权的文件夹内读写。`;
      await refreshTree();
    } catch (error) {
      if (error?.name !== 'AbortError') {
        B.notice = `选择文件夹失败：${error.message}`;
        update();
      }
    }
  }

  async function openFile(path) {
    try {
      const result = await readExisting(path);
      if (!result.exists) throw new Error('文件已不存在，请刷新文件树');
      B.selectedPath = path;
      B.selectedContent = result.content;
      B.editorContent = result.content;
      B.mobilePanel = '';
      update();
    } catch (error) {
      B.notice = error.message;
      update();
    }
  }

  async function stageWrite(path, content, userMessage = '') {
    await permission();
    const safePath = validatePath(path);
    if (new TextEncoder().encode(content).length > MAX_TEXT_BYTES) throw new Error('文件内容不能超过 1 MB');
    const before = await readExisting(safePath);
    if (before.exists && before.content === content) throw new Error('文件内容没有变化');
    B.pending = { kind: 'write', path: safePath, before: before.content, existed: before.exists, after: content };
    if (userMessage) B.messages.push({ role: 'user', content: userMessage });
    B.notice = `请检查右侧预览，再确认写入 ${safePath}。`;
    update();
  }

  async function stageDelete(path) {
    await permission();
    const before = await readExisting(path);
    if (!before.exists) throw new Error('文件已不存在');
    B.pending = { kind: 'delete', path: validatePath(path), before: before.content, existed: true, after: null };
    B.notice = `请检查右侧预览，再确认删除 ${path}。`;
    update();
  }

  async function applyPending() {
    if (!B.pending || B.busy) return;
    B.busy = true;
    const action = B.pending;
    try {
      await permission();
      const current = await readExisting(action.path);
      if (current.exists !== action.existed || current.content !== action.before) {
        throw new Error('文件在预览后发生变化；请重新发起操作，避免覆盖新内容');
      }
      if (action.kind === 'delete') {
        const { parent, name } = await resolveFile(action.path);
        await parent.removeEntry(name);
      } else {
        const { file } = await resolveFile(action.path, true);
        const writable = await file.createWritable();
        await writable.write(action.after);
        await writable.close();
        const verified = await readExisting(action.path);
        if (!verified.exists || verified.content !== action.after) throw new Error('写入后校验失败');
      }
      B.changes.unshift({ ...action, id: crypto.randomUUID(), status: 'applied' });
      B.messages.push({ role: 'assistant', content: action.kind === 'delete'
        ? `已从本地文件夹删除 ${action.path}。可以在右侧撤销。`
        : `已在本地文件夹「${B.handle.name}」${action.existed ? '更新' : '创建'} ${action.path}，并重新读取确认内容。` });
      B.pending = null;
      B.notice = '';
      await refreshTree();
      if (action.kind === 'write') await openFile(action.path);
      else if (B.selectedPath === action.path) B.selectedPath = '';
    } catch (error) {
      B.notice = error.message;
    } finally {
      B.busy = false;
      update();
    }
  }

  async function undoChange(id) {
    const change = B.changes.find((item) => item.id === id && item.status === 'applied');
    if (!change) return;
    try {
      await permission();
      const current = await readExisting(change.path);
      if (current.exists !== (change.kind !== 'delete') || current.content !== (change.after || '')) {
        throw new Error('文件之后又被修改，不能直接撤销，以免覆盖新内容');
      }
      if (change.existed) {
        const { file } = await resolveFile(change.path, true);
        const writable = await file.createWritable();
        await writable.write(change.before);
        await writable.close();
      } else {
        const { parent, name } = await resolveFile(change.path);
        await parent.removeEntry(name);
      }
      change.status = 'reverted';
      B.messages.push({ role: 'assistant', content: `已撤销 ${change.path} 的本次修改。` });
      await refreshTree();
      if (change.existed) await openFile(change.path);
      else B.selectedPath = '';
      B.notice = '';
      update();
    } catch (error) {
      B.notice = error.message;
      update();
    }
  }

  function renderDiff(change) {
    if (!change) return '<p class="browser-agent-muted">提交任务后，改动预览会显示在这里。</p>';
    return `<article class="browser-agent-diff"><header><strong>${esc(change.path)}</strong><span>${change.kind === 'delete' ? '删除' : change.existed ? '修改' : '新建'}</span></header>
      ${change.before ? `<pre class="is-before">− ${esc(change.before.slice(0, 12000))}</pre>` : ''}
      ${change.after !== null ? `<pre class="is-after">+ ${esc(change.after.slice(0, 12000))}</pre>` : ''}
    </article>`;
  }

  function render(modeSwitch) {
    const files = B.entries.filter((entry) => entry.path.toLocaleLowerCase('zh-CN').includes(B.search.toLocaleLowerCase('zh-CN')));
    return `<section class="browser-agent-page">
      ${modeSwitch}
      <div class="browser-agent-view ${B.mobilePanel ? `is-mobile-${attr(B.mobilePanel)}` : ''}">
        <aside class="browser-agent-left">
          <header><strong>${icon('folder')} 本地文件</strong><button type="button" data-browser-agent-folder>${B.handle ? '切换文件夹' : '选择文件夹'}</button><button type="button" class="browser-agent-mobile-only" data-browser-agent-panel="">关闭</button></header>
          <p>${B.handle ? `已授权 · ${esc(B.handle.name)}` : '选择电脑上的文件夹后，才能真实读写其中的文件。'}</p>
          <label class="browser-agent-search">${icon('search')}<input data-browser-agent-search placeholder="搜索文件" value="${attr(B.search)}"></label>
          <div class="browser-agent-tree">${B.handle ? files.map((entry) => `<button type="button" class="${entry.kind === 'directory' ? 'is-directory' : ''} ${B.selectedPath === entry.path ? 'is-active' : ''}" data-browser-agent-file="${attr(entry.path)}" style="--depth:${entry.depth}">${entry.kind === 'directory' ? icon('folder') : icon('paper')}<span>${esc(entry.name)}</span></button>`).join('') || '<p>文件夹里还没有可显示的文件。</p>' : ''}</div>
          <button type="button" class="browser-agent-new" data-browser-agent-new ${B.handle ? '' : 'disabled'}>＋ 新建文件</button>
        </aside>
        <main class="browser-agent-center">
          <header><button type="button" class="browser-agent-mobile-only" data-browser-agent-panel="left">☰</button><div><strong>Coding Agent</strong><span>${B.handle ? `本地文件夹 · ${esc(B.handle.name)}` : '等待授权本地文件夹'}</span></div><button type="button" class="browser-agent-mobile-only" data-browser-agent-panel="right">改动</button></header>
          <div class="browser-agent-messages">${B.messages.length ? B.messages.map((message) => `<article class="is-${attr(message.role)}"><span>${message.role === 'user' ? '你' : 'NovaFlow'}</span><p>${esc(message.content)}</p></article>`).join('') : `<div class="browser-agent-empty"><span>${icon('spark')}</span><h2>让任务真正落到本地文件</h2><p>先选定一个文件夹。提交后先检查改动预览，再确认写入。</p><button type="button" data-browser-agent-example>试试：请在左面创建名为 111.txt 的文件，内容为“成功了！”</button></div>`}</div>
          ${B.notice ? `<p class="browser-agent-notice" role="status">${esc(B.notice)}</p>` : ''}
          <form class="browser-agent-composer" id="browser-agent-form"><textarea id="browser-agent-input" rows="3" placeholder="请在左面创建名为 111.txt 的文件，内容为“成功了！”"></textarea><div><span>浏览器只操作已授权的文件夹 · 修改前可预览</span><button type="submit" ${B.busy ? 'disabled' : ''}>发送 →</button></div></form>
        </main>
        <aside class="browser-agent-right"><header><strong>文件与改动</strong><button type="button" class="browser-agent-mobile-only" data-browser-agent-panel="">关闭</button></header>
          <div class="browser-agent-right-scroll">${B.selectedPath ? `<section class="browser-agent-editor"><header><strong>${esc(B.selectedPath)}</strong><button type="button" data-browser-agent-save>预览修改</button><button type="button" data-browser-agent-delete>删除</button></header><textarea id="browser-agent-editor" spellcheck="false">${esc(B.editorContent)}</textarea></section>` : ''}
            ${B.pending ? `<section class="browser-agent-pending"><h3>待确认的本地改动</h3>${renderDiff(B.pending)}<div><button type="button" data-browser-agent-cancel>取消</button><button type="button" data-browser-agent-apply ${B.busy ? 'disabled' : ''}>${B.pending.kind === 'delete' ? '确认删除' : '确认写入'}</button></div></section>` : ''}
            <section class="browser-agent-changes"><h3>本次会话的改动</h3>${B.changes.length ? B.changes.map((change) => `<div>${renderDiff(change)}<footer><span>${change.status === 'applied' ? '已写入本地' : '已撤销'}</span>${change.status === 'applied' ? `<button type="button" data-browser-agent-undo="${attr(change.id)}">撤销这次改动</button>` : ''}</footer></div>`).join('') : '<p class="browser-agent-muted">还没有文件改动。</p>'}</section>
          </div>
        </aside>
      </div>
    </section>`;
  }

  document.addEventListener('click', async (event) => {
    if (!event.target.closest('.browser-agent-view')) return;
    const target = event.target;
    try {
      if (target.closest('[data-browser-agent-folder]')) return chooseFolder();
      if (target.closest('[data-browser-agent-example]')) {
        const input = document.querySelector('#browser-agent-input');
        input.value = '请在左面创建名为 111.txt 的文件，内容为“成功了！”';
        input.focus();
        return;
      }
      const panel = target.closest('[data-browser-agent-panel]');
      if (panel) { B.mobilePanel = panel.dataset.browserAgentPanel; update(); return; }
      const file = target.closest('[data-browser-agent-file]');
      if (file) return B.entries.find((entry) => entry.path === file.dataset.browserAgentFile)?.kind === 'file' ? openFile(file.dataset.browserAgentFile) : undefined;
      if (target.closest('[data-browser-agent-new]')) {
        const path = window.prompt('新文件名（可包含子文件夹）', '111.txt');
        if (path === null) return;
        const content = window.prompt('文件内容', '');
        if (content === null) return;
        await stageWrite(path, content, `新建 ${path}`);
        return;
      }
      if (target.closest('[data-browser-agent-save]')) return stageWrite(B.selectedPath, document.querySelector('#browser-agent-editor')?.value || '', `修改 ${B.selectedPath}`);
      if (target.closest('[data-browser-agent-delete]')) return stageDelete(B.selectedPath);
      if (target.closest('[data-browser-agent-cancel]')) { B.pending = null; B.notice = ''; update(); return; }
      if (target.closest('[data-browser-agent-apply]')) return applyPending();
      const undo = target.closest('[data-browser-agent-undo]');
      if (undo) return undoChange(undo.dataset.browserAgentUndo);
    } catch (error) { B.notice = error.message; update(); }
  });

  document.addEventListener('input', (event) => {
    if (event.target.matches('[data-browser-agent-search]')) {
      B.search = event.target.value;
      document.querySelectorAll('[data-browser-agent-file]').forEach((row) => {
        row.hidden = !row.dataset.browserAgentFile.toLocaleLowerCase('zh-CN').includes(B.search.toLocaleLowerCase('zh-CN'));
      });
    }
    if (event.target.id === 'browser-agent-editor') B.editorContent = event.target.value;
  });

  document.addEventListener('submit', async (event) => {
    if (event.target.id !== 'browser-agent-form') return;
    event.preventDefault();
    const input = document.querySelector('#browser-agent-input');
    const message = input?.value.trim() || '';
    if (!message) return;
    try {
      const command = parseCreate(message);
      if (!command) throw new Error('网页版当前支持在授权文件夹中创建文本文件；复杂代码修改和终端任务请使用 Desktop Agent。');
      await stageWrite(command.path, command.content, message);
      input.value = '';
    } catch (error) { B.notice = error.message; update(); }
  });

  document.addEventListener('keydown', (event) => {
    if (event.target.id === 'browser-agent-input' && event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      document.querySelector('#browser-agent-form')?.requestSubmit();
    }
  });

  window.BrowserLocalAgent = { render, parseCreate, validatePath };
})();
