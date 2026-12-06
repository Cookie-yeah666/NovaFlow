/* ============================================================
   错题 / 练习题库：导入 → 校对 → 提交 → 题库列表
   只走 /api/v1/exam/*，不改旧 learning 接口。
   ============================================================ */
'use strict';

let examInsightTimer = null;
let examOcrTimer = null;

function readExamOcrNumber(key, fallback, minimum, maximum) {
  const raw = Number(localStorage.getItem(key));
  if (!Number.isFinite(raw) || raw < minimum || raw > maximum) return fallback;
  return Math.round(raw);
}

const examBankState = {
  kind: 'wrong',
  captureMode: '',
  singleInputMode: 'image',
  pageMode: 'import',
  query: '',
  batch: null,
  items: [],
  questions: [],
  total: 0,
  questionCounts: { wrong: 0, bank: 0 },
  busy: false,
  selected: new Set(),
  matchPanel: null,
  insight: null,
  reviewQueue: [],
  libraries: [],
  targetLibraryId: '',
  bankCollections: [],
  targetBankCollectionId: '',
  bankCollectionFilter: '',
  singleImage: '',
  singleImagePreviewUrl: '',
  singleDraftBatch: null,
  singleDraftItems: [],
  due: [],
  revealedDue: new Set(),
  ocrJob: null,
  uploading: false,
  trash: [],
  trashOpen: false,
  trashSelected: new Set(),
  editQuestion: null,
  attemptsInFlight: new Set(),
  ocrConcurrency: readExamOcrNumber('zhixing-exam-ocr-concurrency', 3, 1, 5),
  ocrTokens: readExamOcrNumber('zhixing-exam-ocr-tokens', 32768, 2048, 65536),
  ocrTimeout: readExamOcrNumber('zhixing-exam-ocr-timeout', 120, 30, 600),
  readable: localStorage.getItem('zhixing-exam-readable') !== '0',
};

function canReviewExam() {
  const role = typeof state !== 'undefined' ? state.user?.role : '';
  return role === 'teacher' || role === 'admin';
}

function examRich(text) {
  let value = String(text || '');
  // 模型偶尔把 \langle 写成 \{langle，这里只修已知命令，避免把普通左花括号误伤。
  value = value.replace(/\\\{(langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)/g, '\\$1');
  if (typeof renderInlineRich === 'function') return renderInlineRich(value);
  return escapeHtml(value);
}


const EXAM_READABLE_SYMBOLS = {
  oplus: '⊕', ominus: '⊖', otimes: '⊗', cup: '∪', cap: '∩', times: '×', div: '÷',
  pm: '±', mp: '∓', leq: '≤', le: '≤', geq: '≥', ge: '≥', neq: '≠', ne: '≠',
  approx: '≈', equiv: '≡', infty: '∞', sum: '∑', prod: '∏', int: '∫',
  partial: '∂', nabla: '∇', rightarrow: '→', to: '→', leftarrow: '←',
  leftrightarrow: '↔', forall: '∀', exists: '∃', notin: '∉', in: '∈',
  subset: '⊂', subseteq: '⊆', supset: '⊃', supseteq: '⊇', emptyset: '∅',
  varnothing: '∅', langle: '⟨', rangle: '⟩', lbrace: '{', rbrace: '}',
  mid: '∣', cdot: '·', cdots: '⋯', ldots: '…', dots: '…', ast: '∗',
  star: '⋆', circ: '∘', aleph: 'ℵ', hbar: 'ℏ', ell: 'ℓ', top: '⊤',
  bot: '⊥', models: '⊨', vdash: '⊢', dashv: '⊣', sim: '∼', cong: '≅',
  triangle: '△', vert: '|', Vert: '‖', setminus: '∖', backslash: '\\',
  preceq: '≼', prec: '≺', succ: '≻', sqsubset: '⊏', sqsupset: '⊐',
  nsubseteq: '⊈', nsupseteq: '⊉', sqsubseteq: '⊑', sqsupseteq: '⊒',
  alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ',
  lambda: 'λ', mu: 'μ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ',
  omega: 'ω', Delta: 'Δ', Sigma: 'Σ', Omega: 'Ω', Phi: 'Φ', Pi: 'Π',
};

/** 把 Aoplus / Bcup 这种漏写反斜杠的裸命令补成 \\oplus；已是 \\oplus 的不动。 */
function examFixBareCommands(text) {
  const value = String(text || '');
  const names = [...EXAM_BARE_COMMANDS].sort((a, b) => b.length - a.length).join('|');
  return value.replace(new RegExp(`(${names})`, 'g'), (match, _name, offset, whole) => {
    const before = whole[offset - 1] || '';
    const after = whole[offset + match.length] || '';
    if (before === '\\' || /[a-z]/.test(before) || /[A-Za-z]/.test(after)) return match;
    return `\\${match}`;
  });
}

/** 把常见 LaTeX 命令转成人能直接读的 Unicode；用于“易读编辑”和一键去乱码。 */
function examHumanize(text) {
  let value = String(text || '');
  value = value.replace(/\\\{(langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)/g, '\\$1');
  value = examFixBareCommands(value);
  value = value.replace(/\\not\s*\\(subseteq|supseteq|in|ni|equiv)/g, (_, name) => ({
    subseteq: '⊈', supseteq: '⊉', in: '∉', ni: '∌', equiv: '≢',
  }[name] || name));
  value = value.replace(/\\\{/g, '{').replace(/\\\}/g, '}');
  value = value.replace(/\\(?:left|right|bigl|bigr|Bigl|Bigr|,|;|!|quad|qquad)/g, ' ');
  value = value.replace(/\\(?:text|mathrm|mathbf|mathit|mathbb|mathcal|mathfrak|operatorname)\s*\{([^{}]*)\}/g, '$1');
  value = value.replace(/\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '($1)/($2)');
  value = value.replace(/\\sqrt\s*\{([^{}]*)\}/g, '√($1)');
  value = value.replace(/\\([A-Za-z]+)/g, (_, name) => EXAM_READABLE_SYMBOLS[name] ?? name);
  value = value.replace(/\$+/g, '').replace(/\\[()[\]]/g, '');
  return value.replace(/[ \t]{2,}/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
}

const EXAM_BARE_COMMANDS = [
  'oplus', 'ominus', 'otimes', 'cup', 'cap', 'times', 'div', 'pm', 'mp',
  'leq', 'le', 'geq', 'ge', 'neq', 'ne', 'approx', 'equiv', 'infty', 'sum',
  'prod', 'int', 'partial', 'nabla', 'rightarrow', 'leftarrow', 'leftrightarrow',
  'forall', 'exists', 'notin', 'subseteq', 'subset', 'supset', 'supseteq',
  'varnothing', 'emptyset', 'langle', 'rangle', 'setminus', 'sqsubseteq',
  'sqsupseteq', 'nsubseteq', 'nsupseteq',
];

/** 返回人能看懂的疑似乱码/公式问题；不调用 AI，也不改文本。 */
function examSelfCheck(text) {
  const value = String(text || '');
  const issues = [];
  const replacement = (value.match(/\uFFFD/g) || []).length;
  if (replacement) issues.push(`包含 ${replacement} 个替换字符（�），原文在导入时已损坏`);
  const malformed = value.match(/\\\{(?:langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)/g);
  if (malformed) issues.push(`半截转义：${[...new Set(malformed)].slice(0, 3).join('、')}`);
  const bare = [];
  for (const name of EXAM_BARE_COMMANDS) {
    let from = 0;
    while (from < value.length) {
      const at = value.indexOf(name, from);
      if (at < 0) break;
      from = at + name.length;
      if (value[at - 1] !== '\\') bare.push(name);
    }
  }
  if (bare.length) issues.push(`缺少反斜杠/未排版：${[...new Set(bare)].slice(0, 5).join('、')}`);
  const dollars = (value.match(/\$/g) || []).length;
  if (dollars % 2 === 1) issues.push('$ 公式定界符数量为奇数，公式可能只排了一半');
  return [...new Set(issues)];
}

function examSelfCheckBanner(payload, itemId = '') {
  const parts = [payload.question_text || '', payload.reference_answer || '', ...(payload.options || [])];
  const issues = examSelfCheck(parts.join('\n'));
  if (!issues.length) return '';
  return `<div class="exam-selfcheck">
    <div><b>上部编辑区有 ${issues.length} 处疑似乱码</b><span>${escapeHtml(issues.join('；'))}</span></div>
    <button type="button" class="text-btn" data-exam-action="repair-item" data-item-id="${escapeAttr(itemId)}">去除上部乱码</button>
  </div>`;
}

function examRepairText(text) {
  const fixed = String(text || '')
    .replace(/\\\{(langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)/g, '\\$1')
    .replace(/\uFFFD/g, '');
  return examHumanize(fixed);
}

function examUpdateRowPreview(row, key) {
  const field = row?.querySelector(`[data-exam-field="${key}"]`);
  const preview = row?.querySelector(`[data-exam-preview="${key}"]`);
  if (!field || !preview) return;
  preview.innerHTML = examRich(field.value || (key === 'reference_answer' ? '（暂无答案）' : ''));
}

function examRepairItem(itemId, quiet = false) {
  const row = document.querySelector(`[data-exam-row="${itemId}"]`);
  if (!row) return 0;
  let repaired = 0;
  ['question_text', 'reference_answer'].forEach((key) => {
    const field = row.querySelector(`[data-exam-field="${key}"]`);
    if (!field) return;
    const next = examRepairText(field.value);
    if (next !== field.value) {
      field.value = next;
      repaired += 1;
    }
  });
  row.querySelector('.exam-selfcheck')?.remove();
  if (repaired) row.classList.add('is-dirty');
  if (!quiet) toast(repaired ? '已清理上部编辑框；下方排版未动，确认后再点「AI 重排」。' : '上部没有能本地修复的乱码；可点下方「AI 重排」。', repaired ? 'success' : 'info');
  return repaired;
}

function examRepairAll() {
  const rows = [...document.querySelectorAll('[data-exam-row]')];
  let repaired = 0;
  rows.forEach((row) => { repaired += examRepairItem(row.dataset.examRow, true); });
  toast(repaired ? `已处理 ${rows.length} 道题，修改了 ${repaired} 个字段；记得保存或点「AI 重排」。` : '没有能本地修复的乱码；逐题点「AI 重排」让模型处理。', repaired ? 'success' : 'info');
}

function examSelfCheckAll() {
  const rows = [...document.querySelectorAll('[data-exam-row]')];
  let count = 0;
  rows.forEach((row) => { count += row.querySelectorAll('.exam-selfcheck').length; });
  toast(count ? `有 ${count} 道题存在疑似乱码；卡片里已标红，可点「一键去乱码」。` : '当前预览没有发现明显乱码。', count ? 'info' : 'success');
}

function toggleExamReadable() {
  if (document.querySelector('.exam-preview-card.is-dirty') && !window.confirm('切换后会重新渲染，尚未保存的修改会丢失。继续吗？')) return;
  examBankState.readable = !examBankState.readable;
  localStorage.setItem('zhixing-exam-readable', examBankState.readable ? '1' : '0');
  renderExamBankBody();
  toast(examBankState.readable ? '已切换到易读编辑：公式会显示成普通符号；点「AI 重排」可恢复漂亮排版。' : '已切回源码编辑：可以看到 LaTeX 原文。');
}

function setExamButtonBusy(button, busy, label = '处理中…') {
  if (!button) return;
  if (busy) {
    if (button.dataset.examBusy === '1') return;
    button.dataset.examBusy = '1';
    button.dataset.examLabel = button.innerHTML;
    button.disabled = true;
    button.classList.add('is-busy');
    button.textContent = label;
    return;
  }
  button.dataset.examBusy = '';
  button.classList.remove('is-busy');
  if (button.dataset.examLabel) button.innerHTML = button.dataset.examLabel;
  button.disabled = false;
}

function collectExamItemPatch(itemId) {
  const row = document.querySelector(`[data-exam-row="${itemId}"]`);
  if (!row) return null;
  const patch = {};
  row.querySelectorAll('[data-exam-field]').forEach((field) => {
    patch[field.dataset.examField] = field.value;
  });
  patch.knowledge_points = String(patch.knowledge_points || '')
    .split(/[,，、;；|/]+/)
    .map((value) => value.trim())
    .filter(Boolean);
  return patch;
}

function examBankShellHTML() {
  return `
    <div class="exam-bank" id="exam-bank">
      <div id="exam-bank-body"></div>
      <div class="exam-lightbox" id="exam-lightbox" hidden>
        <button type="button" class="exam-lightbox-close" data-exam-action="close-lightbox" aria-label="关闭大图">×</button>
        <img id="exam-lightbox-img" alt="题目附图大图" />
      </div>
    </div>`;
}

function examBankBodyHTML() {
  if (examBankState.pageMode === 'bank_questions') {
    return `${examBankListHTML()}${examBankEditHTML()}`;
  }
  if (examBankState.pageMode === 'trash') {
    examBankState.trashOpen = true;
    return `<div class="exam-bank-page-head"><div><span class="eyebrow">RECYCLE BIN</span><h3>题库回收站</h3><p>删除的题目在这里保留 7 天，可恢复或彻底删除。</p></div></div>${examBankTrashHTML()}${examBankEditHTML()}`;
  }
  const mode = examBankState.captureMode;
  return `
    <div class="exam-capture-bar ${mode ? '' : 'is-choosing'}">
      <div><span class="eyebrow">QUICK CAPTURE</span><h3>先选怎么收题</h3><p>单题适合拍照后马上整理；多题适合整页课件、试卷和表格。两种方式都可选训练题库或具体错题库。</p></div>
      ${mode ? `<div class="exam-capture-actions">
        <button type="button" class="exam-capture-choice ${mode === 'single' ? 'is-active' : ''}" data-exam-action="single-import"><span>${icon('upload')}</span><strong>单题导入</strong><small>拍照或手工录入一道题</small></button>
        <button type="button" class="exam-capture-choice ${mode === 'multi' ? 'is-active' : ''}" data-exam-action="focus-multi-import"><span>${icon('paper')}</span><strong>多题 / 整页</strong><small>试卷、课件和表格批量识别</small></button>
        <button type="button" class="exam-refresh-button" data-exam-action="refresh">${icon('refresh')} 刷新</button>
      </div>` : ''}
    </div>
    ${!mode ? `<div class="exam-capture-start-grid" aria-label="选择收题方式">
      <button type="button" data-exam-action="single-import"><span>${icon('upload')}</span><strong>导入一道题</strong><small>拍照、上传图片，或直接输入题干。适合随手收题。</small><em>开始单题导入 →</em></button>
      <button type="button" data-exam-action="focus-multi-import"><span>${icon('paper')}</span><strong>导入整页或多题</strong><small>上传试卷、课件或表格，再逐题检查识别结果。</small><em>开始批量导入 →</em></button>
    </div>` : ''}
    ${mode === 'single' ? singleQuestionWorkspaceHTML() : ''}
    ${mode === 'multi' ? multiQuestionWorkspaceHTML() : ''}
    ${examBankEditHTML()}`;
}

function examBankListHTML() {
  return `
    <div class="exam-bank-list">
      <div class="bank-collection-bar">
        <div><span class="eyebrow">TRAINING BANKS</span><h3>训练题库</h3><p>按课程或考试建立自己的题库分组；系统不提供默认题库。</p></div>
        <div class="bank-collection-actions">
          <select id="bank-collection-filter"><option value="">全部训练题库</option>${bankCollectionOptions(examBankState.bankCollectionFilter)}</select>
          <button type="button" class="ghost-btn" data-exam-action="new-bank-collection">新建训练题库</button>
        </div>
      </div>
      <div class="exam-bank-list-head">
        <h3>题库 <span class="exam-count">${examBankState.total}</span></h3>
        <div class="exam-search">
          <input id="exam-search" type="search" placeholder="搜索题干或知识点" value="${escapeAttr(examBankState.query)}" />
          <button type="button" class="ghost-btn" data-exam-action="search">搜索</button>
        </div>
      </div>
      <div class="exam-export-bar">
        <span>已选 <b data-exam-selected-count>${examBankState.selected.size}</b> 题</span>
        <label class="exam-option" title="选中当前题库列表的全部题目"><input type="checkbox" id="exam-select-all" /> 全选</label>
        <label class="exam-option"><input type="checkbox" id="exam-export-answer" checked /> 答案</label>
        <label class="exam-option"><input type="checkbox" id="exam-export-analysis" checked /> 解析</label>
        <label class="exam-option"><input type="checkbox" id="exam-export-meta" checked /> 知识点/页码</label>
        <label class="exam-option"><input type="checkbox" id="exam-export-original" /> 附原题截图</label>
        <select id="exam-export-position" class="exam-export-select" title="原题截图的位置">
          <option value="after">原题在后</option>
          <option value="before">原题在前</option>
        </select>
        <label class="exam-option" title="缺答案的题先用 AI 生成并复核，导出会变慢"><input type="checkbox" id="exam-export-ai" checked /> AI 补全解答并复核</label>
        <button type="button" class="ghost-btn" data-exam-action="export" data-format="pdf" ${examBankState.selected.size ? '' : 'disabled'}>${icon('arrow')} 导出 PDF</button>
        <button type="button" class="ghost-btn" data-exam-action="export" data-format="docx" ${examBankState.selected.size ? '' : 'disabled'}>${icon('arrow')} 导出 DOCX</button>
        <button type="button" class="ghost-btn exam-danger" data-exam-action="bulk-delete" ${examBankState.selected.size ? '' : 'disabled'}>批量删除</button>
        <span class="exam-hint">勾选题目后导出；取消“答案”即可生成隐藏答案的练习卷。批量删除会先移入回收站。</span>
      </div>
      ${examBankMatchHTML()}
      ${examBankQuestionsHTML()}
    </div>
  `;
}

function multiQuestionWorkspaceHTML() {
  const batch = examBankState.batch;
  return `
    <div class="exam-import-card">
      <div class="exam-import-card-head">
        <div><span class="exam-step-label">多题 / 整页</span><h3>上传一份包含多道题的文件</h3><p>适合试卷、课件、表格和整页截图。识别后逐题校对，再统一提交。</p></div>
        <button type="button" class="text-btn" data-exam-action="close-capture">收起</button>
      </div>
      <div class="exam-import-row">
        <label class="exam-field">
          <span>导入到</span>
          <select id="exam-kind">
            <option value="bank" ${examBankState.kind === 'bank' ? 'selected' : ''}>课程题库</option>
            <option value="wrong" ${examBankState.kind === 'wrong' ? 'selected' : ''}>我的错题</option>
          </select>
        </label>
        ${examBankState.kind === 'wrong' ? `
          <label class="exam-field exam-target-field">
            <span>加入错题库</span>
            <select id="exam-target-library">
              ${examBankState.libraries.map((library) => `<option value="${escapeAttr(library.id)}" ${examBankState.targetLibraryId === library.id ? 'selected' : ''}>${escapeHtml(library.name)}</option>`).join('') || '<option value="">还没有错题库</option>'}
            </select>
          </label>
          <button type="button" class="text-btn" data-exam-action="new-library">新建错题库</button>` : ''}
        ${examBankState.kind === 'bank' ? `
          <label class="exam-field exam-target-field">
            <span>加入训练题库</span>
            <select id="exam-target-bank-collection">${bankCollectionOptions(examBankState.targetBankCollectionId)}</select>
          </label>
          <button type="button" class="text-btn" data-exam-action="new-bank-collection">新建训练题库</button>` : ''}
        <input id="exam-file" type="file" accept=".csv,.json,.xlsx,.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp" multiple hidden />
        <button type="button" class="primary-btn" data-exam-action="choose-file" ${examBankState.busy ? 'disabled' : ''}>
          ${icon('upload')} 选择文件
        </button>
        <label class="exam-vision-toggle" title="把 DOC/PDF 先渲染成页面，再让视觉模型逐页识别；比零散公式小图可靠">
          <input id="exam-vision-mode" type="checkbox" checked />
          <span>文档用 AI 逐页识别</span>
        </label>
        <button type="button" class="exam-ocr-settings-btn" data-exam-action="ocr-settings" title="调整逐页识别的并发和单页额度">
          ${icon('settings')} 识别设置
          <small>${examBankState.ocrConcurrency} 页并发 · ${examBankState.ocrTokens} tokens/页</small>
        </button>
        <span class="exam-hint">支持 CSV / JSON / XLSX / PDF / DOCX / DOC / 图片；旧版 DOC 需要本机安装 Word 或 LibreOffice 转换；DOC/PDF 默认整页视觉识别，需先在「模型设置」配置 DeepSeek Flash 或其他支持图片的视觉模型；图片可一次选多张后台识别。图片单张 10MB；文档 30MB；单批最多 2000 行。</span>
      </div>
      ${examBankOcrHTML()}
      ${batch ? examBankPreviewHTML() : ''}
      ${examReviewHTML()}
    </div>
  `;
}

function singleQuestionWorkspaceHTML() {
  const mode = examBankState.singleInputMode || 'image';
  return `
    <div class="exam-import-card single-question-workspace">
      <div class="exam-import-card-head">
        <div><span class="exam-step-label">单题</span><h3>收一道题</h3><p>图片和文字都可以识别；图形题保留原图，文字题先由 AI 拆成可校对结构。</p></div>
        <button type="button" class="text-btn" data-exam-action="close-capture">收起</button>
      </div>
      <form class="single-question-form" id="single-question-form">
        <div class="single-input-mode-switch" role="tablist" aria-label="单题录入方式">
          <button type="button" role="tab" aria-selected="${mode === 'image'}" data-exam-action="single-input-image" class="${mode === 'image' ? 'is-active' : ''}">${icon('image')}图片导入</button>
          <button type="button" role="tab" aria-selected="${mode === 'text'}" data-exam-action="single-input-text" class="${mode === 'text' ? 'is-active' : ''}">${icon('spark')}文字智能分析</button>
        </div>
        <div class="single-import-dual">
          <section class="single-input-panel ${mode === 'image' ? 'is-active' : ''}" data-single-input-panel="image" ${mode === 'image' ? '' : 'hidden'}>
            <div class="single-panel-head"><strong>图片导入</strong><span>默认入口</span></div>
            <label class="single-question-dropzone">
              <span class="single-dropzone-icon">${icon('image')}</span>
              <strong>粘贴题目截图，或从电脑选择图片</strong>
              <small>支持 Ctrl+V、拖拽和 PNG / JPG / WebP；几何图与流程图会保留为原题附件</small>
              <input id="single-question-image" type="file" accept=".png,.jpg,.jpeg,.webp" hidden>
            </label>
            <div id="single-question-image-preview" class="single-question-image-preview single-question-source-image" hidden></div>
            <div id="single-question-recognition-progress" class="single-recognition-progress" aria-live="polite"></div>
            <div class="single-image-note"><span>${examBankState.ocrTokens} tokens/页</span><button type="button" class="text-btn" data-exam-action="ocr-settings">识别设置</button></div>
          </section>
          <section class="single-input-panel ${mode === 'text' ? 'is-active' : ''}" data-single-input-panel="text" ${mode === 'text' ? '' : 'hidden'}>
            <div class="single-panel-head"><strong>文字智能分析</strong><button type="button" class="text-btn" data-exam-action="analyze-single-text">AI 拆分</button></div>
            <textarea id="single-question-raw-text" class="single-question-raw" rows="9" placeholder="把整道题直接粘贴到这里，包括题干、选项和说明。AI 会拆出结构，再由你确认。"></textarea>
            <div id="single-question-analysis-status" class="single-analysis-status">先粘贴文字，再点击“AI 拆分”。</div>
          </section>
        </div>
        <section class="single-structured-editor">
          <div class="single-panel-head"><strong>确认题目结构</strong><span>识别结果可以逐项修改</span></div>
          <div class="single-question-content-grid">
            <div class="single-question-compose-main">
              <label class="login-field"><span>题干</span><textarea id="single-question-text" class="learning-textarea" rows="5" placeholder="题干会显示在这里"></textarea></label>
              <label class="login-field"><span>选项（每行一个）</span><textarea id="single-question-options" class="learning-textarea" rows="4" placeholder="A. ...&#10;B. ..."></textarea></label>
            </div>
            <aside class="single-question-compose-side">
              <label class="login-field"><span>知识点（可修改）</span><input id="single-question-knowledge" class="text-input" placeholder="AI 识别后可在这里修改"></label>
              <label class="single-answer-toggle"><input type="checkbox" data-toggle-single-answer> 手动添加答案与解析</label>
              <div class="single-answer-fields" data-single-answer-fields hidden>
                <label class="login-field"><span>答案</span><textarea id="single-question-answer" class="learning-textarea" rows="3"></textarea></label>
                <label class="login-field"><span>解析</span><textarea id="single-question-analysis" class="learning-textarea" rows="4"></textarea></label>
              </div>
            </aside>
          </div>
        </section>
        <section class="single-question-target-panel">
          <div><span class="exam-step-label">保存位置</span><h4>这道题要收进哪里？</h4></div>
          <input id="single-question-target" type="hidden" value="wrong">
          <div class="single-target-switch">
            <button type="button" class="is-active" data-single-target="wrong">${icon('book')}错题本</button>
            <button type="button" data-single-target="bank">${icon('paper')}训练题库</button>
          </div>
          <div id="single-wrong-library" class="single-target-picker">
            <label class="login-field"><span>选择错题本</span><select id="single-library" class="select-input">${libraryOptions(examBankState.targetLibraryId)}</select></label>
            <button type="button" class="text-btn" data-exam-action="new-library">新建错题本</button>
          </div>
          <div id="single-bank-library" class="single-target-picker" hidden>
            <label class="login-field"><span>选择训练题库</span><select id="single-bank-collection" class="select-input">${bankCollectionOptions(examBankState.targetBankCollectionId)}</select></label>
            <button type="button" class="text-btn" data-exam-action="new-bank-collection">新建训练题库</button>
          </div>
        </section>
        <div class="single-question-submit"><button type="button" class="text-btn" data-exam-action="close-capture">取消</button><button type="submit" class="primary-btn" id="single-question-submit-label">保存到错题本</button></div>
      </form>
    </div>`;
}

function examReviewHTML() {
  if (!canReviewExam()) return '';
  const items = examBankState.reviewQueue || [];
  return `
    <div class="exam-review-panel">
      <div class="exam-review-head">
        <strong>老师审核队列</strong>
        <span class="exam-muted">${items.length} 道待处理</span>
      </div>
      ${items.length ? items.map((question) => `
        <div class="exam-review-row">
          <div>
            <p>${escapeHtml(question.question_text || '')}</p>
            <span class="exam-muted">${question.status === 'withdrawn' ? '已撤回' : '草稿'} · ${question.kind === 'wrong' ? '错题' : '题库'}</span>
          </div>
          <div class="exam-review-actions">
            <button type="button" class="text-btn" data-exam-action="review" data-id="${escapeAttr(question.id)}" data-status="published">发布</button>
            <button type="button" class="text-btn" data-exam-action="review" data-id="${escapeAttr(question.id)}" data-status="withdrawn">撤回</button>
          </div>
        </div>`).join('') : '<div class="exam-empty">暂无待处理题目。</div>'}
    </div>`;
}

function examBankDueHTML() {
  const due = examBankState.due || [];
  if (!due.length) return '';
  return `
    <div class="exam-due">
      <div class="exam-due-head">
        <div>
          <strong>今日待复习 · ${due.length} 题</strong>
          <span class="exam-muted">答案默认隐藏；答错回到 1 天后，答对按 1/3/7/14/30/60 天递进。</span>
        </div>
        <button type="button" class="text-btn" data-exam-action="refresh-due">${icon('refresh')} 刷新</button>
      </div>
      ${due.slice(0, 5).map((question) => {
        const revealed = examBankState.revealedDue.has(question.id);
        return `
          <div class="exam-due-row">
            <div class="exam-due-question">
              <p>${examRich(question.question_text || '')}</p>
              <span class="exam-muted">${revealed ? `答案：${examRich(question.reference_answer || '未填写')}` : '答案已隐藏'}</span>
            </div>
            <div class="exam-due-actions">
              <button type="button" class="text-btn" data-exam-action="reveal-due" data-id="${escapeAttr(question.id)}">${revealed ? '隐藏答案' : '显示答案'}</button>
              <button type="button" class="text-btn" data-exam-action="attempt-correct" data-id="${escapeAttr(question.id)}">答对</button>
              <button type="button" class="text-btn" data-exam-action="attempt-wrong" data-id="${escapeAttr(question.id)}">答错</button>
            </div>
          </div>`;
      }).join('')}
    </div>`;
}

function examPageLabel(filename) {
  const name = String(filename || '');
  const page = name.match(/第\s*(\d+)\s*页/);
  if (page) return `第 ${page[1]} 页`;
  const seq = name.match(/(?:page|img|image)[-_]?(\d+)/i);
  if (seq) return `第 ${Number(seq[1])} 页`;
  return '';
}

function examBankOcrHTML() {
  const job = examBankState.ocrJob;
  if (!job) {
    if (!examBankState.uploading) return '';
    return `
      <div class="exam-ocr-panel is-uploading">
        <div class="exam-ocr-head">
          <div>
            <strong>正在上传并转换文档…</strong>
            <span class="exam-muted">DOC/PDF 会先转成页面图片，再逐页识别；请稍候，不要重复点击。</span>
          </div>
        </div>
        <div class="exam-bar exam-ocr-bar is-indeterminate"><i></i></div>
      </div>`;
  }
  const items = Array.isArray(job.items) ? job.items : [];
  const done = Number(job.completed_count || 0);
  const failed = Number(job.failed_count || 0);
  const total = Number(job.total_count || 0);
  const percent = total ? Math.round(((done + failed) / total) * 100) : 0;
  const running = job.status === 'queued' || job.status === 'running';

  // 一页可能被 AI 切成多道题，所以按文件名聚合，不要把题数当页数。
  const groups = [];
  const byName = new Map();
  for (const item of items) {
    const name = String(item.filename || '');
    if (!byName.has(name)) {
      const group = { filename: name, statuses: [], errors: [], count: 0 };
      byName.set(name, group);
      groups.push(group);
    }
    const group = byName.get(name);
    group.statuses.push(String(item.status || 'queued'));
    if (item.error) group.errors.push(String(item.error));
    group.count += 1;
  }
  const pageStates = groups.map((group, index) => {
    let status = 'queued';
    if (group.statuses.some((value) => value === 'running')) status = 'running';
    else if (group.statuses.every((value) => value === 'succeeded')) status = 'succeeded';
    else if (group.statuses.some((value) => value === 'failed')) status = 'failed';
    else if (group.statuses.some((value) => value === 'succeeded')) status = 'running';
    return {
      ...group,
      status,
      error: group.errors[0] || '',
      index: index + 1,
      label: examPageLabel(group.filename) || `第 ${index + 1} 页`,
    };
  });
  const failedPages = pageStates.filter((page) => page.status === 'failed');
  const active = pageStates.find((page) => page.status === 'running') || pageStates.find((page) => page.status === 'queued');
  const current = active ? `${active.label}（${Math.min(active.index, total)}/${total}）` : (total ? '全部页面已处理' : '等待开始');
  const statusText = { queued: '等待', running: '识别中', succeeded: '完成', failed: '失败' };
  return `
    <div class="exam-ocr-panel ${running ? 'is-running' : 'is-done'}">
      <div class="exam-ocr-head">
        <div>
          <strong>${running ? `正在识别 ${current}` : `逐页识别完成 · ${done}/${total} 页`}${failed ? ` · ${failed} 页失败` : ''}</strong>
          <span class="exam-muted">${running ? '后台识别中，可以切到别的页面，回来继续看进度；每页识别完会自动推进。' : job.batch_id ? '已生成导入草稿，去下方逐题校对。' : '识别完成，可合并成一个导入批次。'}</span>
        </div>
        ${job.batch_id ? '' : `<button type="button" class="primary-btn" data-exam-action="apply-ocr" ${running || !done ? 'disabled' : ''}>合并为导入草稿</button>`}
      </div>
      <div class="exam-bar exam-ocr-bar"><i style="width:${percent}%"></i></div>
      ${pageStates.length ? `<div class="exam-ocr-pages" aria-label="逐页识别进度">
        ${pageStates.map((page) => `<div class="exam-ocr-page is-${page.status}" title="${escapeAttr(`${page.label}：${statusText[page.status]}，${page.count} 道题${page.error ? `；${page.error}` : ''}`)}">
          <b>${escapeHtml(page.label)}</b>
          <span>${statusText[page.status]}${page.count > 1 ? ` · ${page.count}题` : ''}</span>
          ${page.error ? `<small class="exam-ocr-page-error">${escapeHtml(page.error)}</small>` : ''}
        </div>`).join('')}
      </div>` : ''}
      ${failedPages.length ? `<div class="exam-ocr-failures">
        ${failedPages.map((page) => `<div><b>${escapeHtml(page.label)} 失败</b><span>${escapeHtml(page.error || '未知原因')}</span></div>`).join('')}
      </div>` : ''}
      ${job.error ? `<div class="exam-error">${escapeHtml(job.error)}</div>` : ''}
    </div>`;
}

function examBankPreviewHTML() {
  const batch = examBankState.batch;
  const rows = examBankState.items;
  if (!batch) return '';
  const warningCount = rows.filter((item) =>
    (item.warnings || []).some((warning) => warning.includes("疑似页码引用"))
  ).length;
  return `
    <div class="exam-preview">
      <div class="exam-preview-head">
        <div>
          <strong>${escapeHtml(batch.filename)}</strong>
          <span class="exam-muted">共 ${batch.total_count} 行 · 有效 ${batch.valid_count} · 重复 ${batch.duplicate_count} · 错误 ${batch.invalid_count}</span>
        </div>
        <div class="exam-preview-head-actions">
          <button type="button" class="text-btn" data-exam-action="classify-all" title="逐题判断图片是题干公式还是辅助图">图片分图（全部）</button>
          <button type="button" class="primary-btn" data-exam-action="commit" ${batch.valid_count ? '' : 'disabled'}>
            ${icon('check')} 提交有效题目
          </button>
        </div>
      </div>
      ${warningCount ? `<div class="exam-warning-note">有 ${warningCount} 行含「见P29」这类页码提示。系统已保留，不会自动丢弃；请逐行确认是题目还是引用，避免漏题。</div>` : ''}
      ${examActionHelpHTML()}
      <div class="exam-preview-list">
        ${rows.map((item) => examBankPreviewRowHTML(item)).join('') || '<div class="exam-empty">没有可预览的行</div>'}
      </div>
    </div>`;
}

function examActionHelpHTML() {
  return `<div class="exam-action-help">
    <span><b>去除上部乱码</b> 只清理上面编辑框，不动下方排版</span>
    <span><b>AI 重排</b> 把编辑框内容重新排成下方公式版式</span>
    <span><b>保存</b> 保存文字和字段，不重新识别</span>
    <span><b>图片分图</b> 判断题干公式/附图</span>
    <span><b>AI 补答案</b> 结合图片生成答案和解析</span>
    <span><b>删除</b> 移入回收站，保留 7 天</span>
  </div>`;
}

function examSourceLine(payload) {
  const bits = [];
  if (payload?.source) bits.push(payload.source);
  if (payload?.source_question_no) bits.push(payload.source_question_no);
  if (payload?.source_page) bits.push(`第${payload.source_page}页`);
  return bits.join(' · ');
}

function examBankPreviewRowHTML(item) {
  const payload = item.payload || {};
  const status = item.status || 'valid';
  const statusLabel = { valid: '待提交', duplicate: '重复', invalid: '有错误', committed: '已提交' }[status] || status;
  const errors = (item.errors || []).length
    ? `<span class="exam-error">${escapeHtml((item.errors || []).join('；'))}</span>`
    : '';
  const warnings = (item.warnings || []).length
    ? `<span class="exam-warning">${escapeHtml((item.warnings || []).join('；'))}</span>`
    : '';
  const knowledge = (payload.knowledge_points || []).join('、');
  const hasMedia = examDisplayMedia(payload.media).length > 0;
  const shownQuestion = examBankState.readable ? examHumanize(payload.question_text || '') : (payload.question_text || '');
  const shownAnswer = examBankState.readable ? examHumanize(payload.reference_answer || '') : (payload.reference_answer || '');
  return `
    <article class="exam-preview-card exam-row-${escapeAttr(status)}" data-exam-row="${escapeAttr(item.id)}">
      <div class="exam-preview-card-head">
        <div class="exam-preview-title">
          <span class="exam-preview-index">第 ${item.row_number} 题</span>
          <span class="exam-status exam-status-${escapeAttr(status)}">${statusLabel}</span>
          ${examSourceLine(payload) ? `<span class="exam-source">${escapeHtml(examSourceLine(payload))}</span>` : ''}
          ${errors}${warnings}
        </div>
        <div class="exam-preview-actions">
          <button type="button" class="text-btn" title="保存当前文字，不重新识别" data-exam-action="save-item" data-item-id="${escapeAttr(item.id)}">保存</button>
          ${hasMedia ? `<button type="button" class="text-btn" title="判断每张图是题干公式还是辅助图" data-exam-action="classify-media" data-item-id="${escapeAttr(item.id)}">图片分图</button>` : ''}
          ${hasMedia ? `<button type="button" class="text-btn" title="让 AI 结合图片补答案和解析" data-exam-action="ai-enrich" data-item-id="${escapeAttr(item.id)}">AI 补答案</button>` : ''}
          <button type="button" class="text-btn exam-danger" title="移入回收站，保留 7 天" data-exam-action="delete-item" data-item-id="${escapeAttr(item.id)}">删除</button>
        </div>
      </div>
      ${examSelfCheckBanner(payload, item.id)}
      <div class="exam-preview-main">
        <label class="exam-preview-field">
          <span>题干（可直接修改${examBankState.readable ? '；当前为易读文本' : ''}）</span>
          <textarea class="exam-input exam-question-input" data-exam-field="question_text">${escapeHtml(shownQuestion)}</textarea>
          <span class="exam-editor-hint">上面是你的编辑区；下面独立排版。改完点下方「AI 重排」。</span>
        </label>
        <div class="exam-render-head">
          <span class="exam-render-label">排版预览（只读）</span>
          <button type="button" class="text-btn" data-exam-action="reformat-item" data-item-id="${escapeAttr(item.id)}">AI 重排</button>
        </div>
        <div class="exam-question-render" data-exam-preview="question_text">${examRich(payload.question_text || '')}</div>
        ${examMediaNote(payload.media)}
      </div>
      <div class="exam-preview-meta">
        <label class="exam-preview-field exam-preview-answer">
          <span>答案（可编辑${examBankState.readable ? '；当前为易读文本' : ''}）</span>
          <textarea class="exam-input exam-answer-input" data-exam-field="reference_answer">${escapeHtml(shownAnswer)}</textarea>
          <div class="exam-answer-render" data-exam-preview="reference_answer">${examRich(payload.reference_answer || '（暂无答案）')}</div>
        </label>
        <label class="exam-preview-field">
          <span>知识点</span>
          <input class="exam-input" data-exam-field="knowledge_points" value="${escapeAttr(knowledge)}" />
        </label>
        <label class="exam-preview-field">
          <span>难度</span>
          <select class="exam-input" data-exam-field="difficulty">
            <option value="easy" ${payload.difficulty === 'easy' ? 'selected' : ''}>简单</option>
            <option value="medium" ${payload.difficulty === 'medium' ? 'selected' : ''}>中等</option>
            <option value="hard" ${payload.difficulty === 'hard' ? 'selected' : ''}>困难</option>
          </select>
        </label>
      </div>
    </article>`;
}

function examDisplayMedia(media) {
  return Array.isArray(media)
    ? media.filter((item) => item && item.path && String(item.role || '') !== 'page')
    : [];
}

function examMediaNote(media) {
  const items = examDisplayMedia(media);
  if (!items.length) return '';
  const names = items
    .slice(0, 3)
    .map((item) => String(item.path).split(/[\\/]/).pop())
    .filter(Boolean)
    .join('、');
  const thumbs = items
    .slice(0, 8)
    .map((item) => `<button type="button" class="exam-media-button" data-exam-action="view-media" title="点击查看大图"><img class="exam-media-thumb" data-exam-media="${escapeAttr(item.path)}" alt="附图" loading="lazy" /></button>`)
    .join('');
  return `<div class="exam-media-note">
    <div class="exam-media-thumbs">${thumbs}</div>
    <div>附图 ${items.length} 张${names ? `（${escapeHtml(names)}${items.length > 3 ? '…' : ''}）` : ''}，点击缩略图看大图；导出时会嵌入</div>
  </div>`;
}

async function hydrateExamMedia(root = document) {
  const nodes = Array.from(root.querySelectorAll('img[data-exam-media]'));
  await Promise.all(nodes.map(async (img) => {
    if (img.dataset.loaded) return;
    img.dataset.loaded = '1';
    const path = img.dataset.examMedia || '';
    if (!path) return;
    try {
      const response = await fetch(`${API}/exam/media?path=${encodeURIComponent(path)}`, {
        headers: state.token ? { Authorization: `Bearer ${state.token}` } : {},
      });
      if (!response.ok) throw new Error('media');
      const blob = await response.blob();
      img.src = URL.createObjectURL(blob);
    } catch (error) {
      img.remove();
    }
  }));
}

function examBankTrashHTML() {
  const items = examBankState.trash || [];
  const open = examBankState.trashOpen;
  const selectedCount = items.filter((item) => examBankState.trashSelected.has(item.id)).length;
  const allChecked = items.length > 0 && selectedCount === items.length;
  return `
    <section class="exam-trash-panel ${open ? 'is-open' : ''}">
      <div class="exam-trash-head">
        <div>
          <strong>回收站</strong>
          <span class="exam-muted">删除后保留 7 天，可恢复；到期自动清理。</span>
        </div>
        <button type="button" class="text-btn" data-exam-action="toggle-trash">${open ? '收起' : `展开${items.length ? `（${items.length}）` : ''}`}</button>
      </div>
      ${open ? `<div class="exam-trash-tools">
        <label class="exam-option"><input type="checkbox" id="exam-trash-select-all" ${allChecked ? 'checked' : ''} ${items.length ? '' : 'disabled'} /> 全选</label>
        <span class="exam-muted">已选 <b data-exam-trash-count>${selectedCount}</b> 项</span>
        <button type="button" class="ghost-btn" data-exam-action="bulk-restore" ${selectedCount ? '' : 'disabled'}>批量恢复</button>
      </div>
      <div class="exam-trash-list">
        ${items.length ? items.map((item) => {
          const purge = item.purge_at ? new Date(item.purge_at) : null;
          const days = purge ? Math.max(0, Math.ceil((purge.getTime() - Date.now()) / 86400000)) : 7;
          const checked = examBankState.trashSelected.has(item.id) ? 'checked' : '';
          return `<div class="exam-trash-row">
            <label class="exam-trash-select" title="选择这道题">
              <input type="checkbox" data-exam-trash-select="${escapeAttr(item.id)}" ${checked} />
            </label>
            <div class="exam-trash-main">
              <p>${examRich(item.question_text || '')}</p>
              <span class="exam-muted">剩余 ${days} 天 · 删除于 ${escapeHtml(item.deleted_at || '')}</span>
            </div>
            <div class="exam-trash-actions">
              <button type="button" class="text-btn" data-exam-action="restore-question" data-id="${escapeAttr(item.id)}">恢复</button>
              <button type="button" class="text-btn exam-danger" data-exam-action="purge-question" data-id="${escapeAttr(item.id)}">彻底删除</button>
            </div>
          </div>`;
        }).join('') : '<div class="exam-empty">回收站是空的。</div>'}
      </div>` : ''}
    </section>`;
}

function examBankEditHTML() {
  const q = examBankState.editQuestion;
  if (!q) return '';
  const editQuestion = examBankState.readable ? examHumanize(q.question_text || '') : (q.question_text || '');
  const editAnswer = examBankState.readable ? examHumanize(q.reference_answer || '') : (q.reference_answer || '');
  return `
    <div class="exam-modal" role="dialog" aria-modal="true" aria-label="修改题目">
      <div class="exam-modal-card">
        <div class="exam-modal-head">
          <strong>修改题目</strong>
          <button type="button" class="exam-modal-close" data-exam-action="close-edit" aria-label="关闭">×</button>
        </div>
        <label class="exam-preview-field"><span>题干</span>
          <textarea id="exam-edit-question" class="exam-input exam-question-input">${escapeHtml(editQuestion)}</textarea>
        </label>
        <label class="exam-preview-field"><span>选项（每行一个，可留空）</span>
          <textarea id="exam-edit-options" class="exam-input">${escapeHtml((q.options || []).join('\n'))}</textarea>
        </label>
        <div class="exam-modal-grid">
          <label class="exam-preview-field"><span>答案</span><input id="exam-edit-answer" class="exam-input" value="${escapeAttr(editAnswer)}" /></label>
          <label class="exam-preview-field"><span>难度</span>
            <select id="exam-edit-difficulty" class="exam-input">
              <option value="easy" ${q.difficulty === 'easy' ? 'selected' : ''}>简单</option>
              <option value="medium" ${q.difficulty === 'medium' ? 'selected' : ''}>中等</option>
              <option value="hard" ${q.difficulty === 'hard' ? 'selected' : ''}>困难</option>
            </select>
          </label>
        </div>
        <label class="exam-preview-field"><span>解析</span>
          <textarea id="exam-edit-analysis" class="exam-input">${escapeHtml(q.analysis || '')}</textarea>
        </label>
        <label class="exam-preview-field"><span>知识点（逗号分隔）</span>
          <input id="exam-edit-knowledge" class="exam-input" value="${escapeAttr((q.knowledge_points || []).join('、'))}" />
        </label>
        <div class="exam-modal-actions">
          <button type="button" class="ghost-btn" data-exam-action="close-edit">取消</button>
          <button type="button" class="primary-btn" data-exam-action="save-edit" data-id="${escapeAttr(q.id)}">保存修改</button>
        </div>
      </div>
    </div>`;
}

async function loadExamTrash() {
  try {
    const data = await api('/exam/trash?limit=100');
    examBankState.trash = data.items || [];
    const ids = new Set(examBankState.trash.map((item) => item.id));
    examBankState.trashSelected = new Set([...examBankState.trashSelected].filter((id) => ids.has(id)));
  } catch (error) {
    examBankState.trash = [];
    examBankState.trashSelected.clear();
  }
}

function updateExamTrashSelectionUI() {
  const count = examBankState.trash.filter((item) => examBankState.trashSelected.has(item.id)).length;
  const box = $('#exam-trash-select-all');
  if (box) {
    box.checked = examBankState.trash.length > 0 && count === examBankState.trash.length;
    box.indeterminate = count > 0 && count < examBankState.trash.length;
  }
  const label = $('[data-exam-trash-count]');
  if (label) label.textContent = String(count);
  const button = $('[data-exam-action="bulk-restore"]');
  if (button) button.disabled = count === 0;
}

async function restoreSelectedTrash(button = null) {
  const ids = [...examBankState.trashSelected];
  if (!ids.length) {
    toast('先勾选要恢复的题目', 'error');
    return;
  }
  if (!window.confirm(`恢复选中的 ${ids.length} 道题？`)) return;
  setExamButtonBusy(button, true, `恢复中 0/${ids.length}…`);
  let ok = 0;
  let failed = 0;
  for (let index = 0; index < ids.length; index += 1) {
    if (button) button.textContent = `恢复中 ${index + 1}/${ids.length}…`;
    try {
      await api(`/exam/trash/${encodeURIComponent(ids[index])}/restore`, { method: 'POST' });
      examBankState.trashSelected.delete(ids[index]);
      ok += 1;
    } catch (error) {
      failed += 1;
    }
  }
  setExamButtonBusy(button, false);
  await Promise.all([loadExamTrash(), loadExamBank()]);
  renderExamBankBody();
  if (failed) toast(`已恢复 ${ok} 道，${failed} 道失败。`, 'error');
  else toast(`已恢复 ${ok} 道题。`);
}

async function deleteSelectedQuestions(button = null) {
  const ids = [...examBankState.selected];
  if (!ids.length) {
    toast('先勾选要删除的题目', 'error');
    return;
  }
  if (!window.confirm(`把选中的 ${ids.length} 道题移入回收站？7 天内可以恢复。`)) return;
  setExamButtonBusy(button, true, `删除中 0/${ids.length}…`);
  let ok = 0;
  let failed = 0;
  for (let index = 0; index < ids.length; index += 1) {
    if (button) button.textContent = `删除中 ${index + 1}/${ids.length}…`;
    try {
      await api(`/exam/bank/questions/${encodeURIComponent(ids[index])}`, { method: 'DELETE' });
      examBankState.selected.delete(ids[index]);
      ok += 1;
    } catch (error) {
      failed += 1;
    }
  }
  setExamButtonBusy(button, false);
  await Promise.all([loadExamBank(), examBankState.trashOpen ? loadExamTrash() : Promise.resolve()]);
  renderExamBankBody();
  if (failed) toast(`已移入回收站 ${ok} 道，${failed} 道失败；失败的仍保持勾选。`, 'error');
  else toast(`已移入回收站 ${ok} 道，7 天内可恢复。`);
}

async function toggleExamTrash() {
  examBankState.trashOpen = !examBankState.trashOpen;
  if (examBankState.trashOpen) await loadExamTrash();
  renderExamBankBody();
}

function openExamEdit(questionId) {
  const question = examBankState.questions.find((item) => item.id === questionId);
  if (!question) return;
  examBankState.editQuestion = question;
  renderExamBankBody();
}

async function openExamQuestionDeepLink(questionId) {
  if (typeof state !== 'undefined') state.practiceMode = 'questionBank';
  examBankState.pageMode = 'bank_questions';
  examBankState.captureMode = '';
  if (typeof window.render === 'function') window.render();
  await new Promise((resolve) => window.setTimeout(resolve, 0));
  try {
    const result = await api(`/exam/bank/questions/${encodeURIComponent(questionId)}`);
    const question = result.question;
    examBankState.questions = [
      question,
      ...examBankState.questions.filter((item) => item.id !== question.id),
    ];
    await Promise.all([
      loadExamLibraries(),
      loadExamBankCollections(),
      loadExamReview(),
    ]);
    examBankState.editQuestion = question;
    renderExamBankBody();
    window.requestAnimationFrame(() => {
      document
        .querySelector(`[data-exam-action="edit-question"][data-id="${CSS.escape(question.id)}"]`)
        ?.closest(".exam-question-card")
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    return true;
  } catch (error) {
    toast("题目不存在、已删除或不属于当前用户。", "error");
    return false;
  }
}

window.ExamBankFeature = {
  openQuestion: openExamQuestionDeepLink,
};

async function saveExamEdit(questionId) {
  const base = examBankState.editQuestion;
  if (!base) return;
  const options = String($('#exam-edit-options')?.value || '')
    .split(/\n+/).map((value) => value.trim()).filter(Boolean);
  const knowledge = String($('#exam-edit-knowledge')?.value || '')
    .split(/[,，、;；|/]+/).map((value) => value.trim()).filter(Boolean);
  const draft = {
    question_text: $('#exam-edit-question')?.value.trim() || '',
    options,
    reference_answer: $('#exam-edit-answer')?.value.trim() || '',
    analysis: $('#exam-edit-analysis')?.value.trim() || '',
    knowledge_points: knowledge,
    error_types: base.error_types || [],
    difficulty: $('#exam-edit-difficulty')?.value || 'medium',
    question_type: base.question_type || 'other',
    source: base.source || '',
    source_page: base.source_page || null,
    source_doc_id: base.source_doc_id || '',
    source_chunk_id: base.source_chunk_id || '',
    source_quote: base.source_quote || '',
    tags: base.tags || [],
    media: base.media || [],
    raw_text: base.raw_text || '',
    raw_options: base.raw_options || [],
  };
  try {
    await api(`/exam/bank/questions/${encodeURIComponent(questionId)}`, { method: 'PATCH', body: draft });
    examBankState.editQuestion = null;
    toast('题目已修改。');
    await loadExamBank();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function deleteExamQuestion(questionId) {
  if (!window.confirm('确定把这道题移入回收站吗？7 天内可以恢复。')) return;
  try {
    await api(`/exam/bank/questions/${encodeURIComponent(questionId)}`, { method: 'DELETE' });
    toast('已移入回收站，保留 7 天。');
    await loadExamBank();
    if (examBankState.trashOpen) await loadExamTrash();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function deleteExamItem(itemId, button = null) {
  const batch = examBankState.batch;
  if (!batch) return;
  if (!window.confirm('删除这条预览？适合 AI 把两道题合成一道、或这条完全识别错的情况。')) return;
  setExamButtonBusy(button, true, '删除中…');
  try {
    const data = await api(`/exam/imports/${encodeURIComponent(batch.id)}/items/${encodeURIComponent(itemId)}`, { method: 'DELETE' });
    examBankState.items = examBankState.items.filter((item) => item.id !== itemId);
    if (data.batch) examBankState.batch = data.batch;
    renderExamBankBody();
    toast('已删除预览行。');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

async function restoreExamQuestion(questionId) {
  try {
    await api(`/exam/trash/${encodeURIComponent(questionId)}/restore`, { method: 'POST' });
    toast('已恢复到题库。');
    await loadExamTrash();
    await loadExamBank();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function purgeExamQuestion(questionId) {
  if (!window.confirm('彻底删除后不能恢复，确定吗？')) return;
  try {
    await api(`/exam/trash/${encodeURIComponent(questionId)}`, { method: 'DELETE' });
    toast('已彻底删除。');
    await loadExamTrash();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function openExamLightbox(trigger) {
  const img = trigger.querySelector('img');
  if (!img?.src) {
    toast('这张图还没加载出来，稍后再点。', 'error');
    return;
  }
  const box = $('#exam-lightbox');
  const target = $('#exam-lightbox-img');
  if (!box || !target) return;
  target.src = img.src;
  box.hidden = false;
}

function closeExamLightbox() {
  const box = $('#exam-lightbox');
  const target = $('#exam-lightbox-img');
  if (target) target.removeAttribute('src');
  if (box) box.hidden = true;
}

function examBankMatchHTML() {
  const panel = examBankState.matchPanel;
  if (!panel) return '';
  return `
    <div class="exam-match-panel">
      <div class="exam-match-head">
        <strong>${panel.mode === 'similar' ? '相似题' : '匹配结果'}</strong>
        <span class="exam-muted">${escapeHtml(panel.title || '')}</span>
        <button type="button" class="text-btn" data-exam-action="close-match">关闭</button>
      </div>
      ${(panel.items || []).length
        ? panel.items.map((item) => `
          <div class="exam-match-row">
            <span class="exam-match-score">${Math.round(Number(item.score || 0) * 100)}%</span>
            <div>
              <p>${escapeHtml((item.question || item.bank_question || {}).question_text || '')}</p>
              <span class="exam-muted">${escapeHtml((item.reasons || []).join('；') || '相似度匹配')}</span>
            </div>
          </div>`).join('')
        : '<div class="exam-empty">暂时没有匹配结果，先补充题库标签。</div>'}
    </div>`;
}

function examBankQuestionsHTML() {
  const selectedCollection = examBankState.bankCollections.find(
    (item) => item.id === examBankState.bankCollectionFilter,
  );
  const questions = selectedCollection
    ? examBankState.questions.filter((question) => (
      (question.tags || []).includes(`题库:${selectedCollection.name}`)
    ))
    : examBankState.questions;
  if (!examBankState.questions.length) {
    return '<div class="exam-empty">题库还是空的。先导入 CSV、JSON、XLSX、PDF、DOCX、DOC 或图片。</div>';
  }
  if (!questions.length) {
    return '<div class="exam-empty">这个训练题库还没有题目。切换到“错题导入”后再导入。</div>';
  }
  return `
    <div class="exam-question-grid">
      ${questions.map((question) => `
        <article class="exam-question-card ${examBankState.selected.has(question.id) ? 'is-selected' : ''}">
          <div class="exam-question-meta">
            <label class="exam-select">
              <input type="checkbox" data-exam-select="${escapeAttr(question.id)}" ${examBankState.selected.has(question.id) ? 'checked' : ''} aria-label="选择题目" />
            </label>
            <span class="exam-kind-pill">${question.kind === 'wrong' ? '错题' : '题库'}</span>
            <span>${question.question_type || 'other'} · ${question.difficulty || 'medium'}</span>
            <span>v${question.version || 1}</span>
            ${examSourceLine(question) ? `<span class="exam-source">${escapeHtml(examSourceLine(question))}</span>` : ''}
          </div>
          <h4>${examRich(question.question_text)}</h4>
          ${examMediaNote(question.media)}
          ${question.options?.length ? `<p class="exam-options">${question.options.map((option, index) => `<span>${String.fromCharCode(65 + index)}. ${examRich(option)}</span>`).join('')}</p>` : ''}
          <p class="exam-answer">答案：${examRich(question.reference_answer || '未填写')}</p>
          ${question.knowledge_points?.length ? `<div class="exam-tags">${question.knowledge_points.map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}</div>` : ''}
          ${question.error_types?.length ? `<div class="exam-tags exam-tags-error">${question.error_types.map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}</div>` : ''}
          <div class="exam-card-actions">
            <button type="button" class="text-btn" data-exam-action="practice-bank-question" data-id="${escapeAttr(question.id)}">练习</button>
            <button type="button" class="text-btn" data-exam-action="edit-question" data-id="${escapeAttr(question.id)}">修改</button>
            <button type="button" class="text-btn exam-danger" data-exam-action="delete-question" data-id="${escapeAttr(question.id)}">删除</button>
            <button type="button" class="text-btn" data-exam-action="attempt-correct" data-id="${escapeAttr(question.id)}">答对</button>
            <button type="button" class="text-btn" data-exam-action="attempt-wrong" data-id="${escapeAttr(question.id)}">答错</button>
            <button type="button" class="text-btn" data-exam-action="similar" data-id="${escapeAttr(question.id)}">相似题</button>
            ${question.kind === 'wrong' ? `<button type="button" class="text-btn" data-exam-action="match" data-id="${escapeAttr(question.id)}">匹配题库</button>` : ''}
          </div>
        </article>`).join('')}
    </div>`;
}

function renderExamBankBody() {
  const body = $('#exam-bank-body');
  if (body) {
    body.innerHTML = examBankBodyHTML();
    hydrateExamMedia(body);
  }
}

async function loadExamBank() {
  if (examBankState.busy) return;
  const body = $('#exam-bank-body');
  if (body) body.innerHTML = '<div class="exam-empty">正在加载题库…</div>';
  try {
    const query = examBankState.query ? `&q=${encodeURIComponent(examBankState.query)}` : '';
    const [data, overview] = await Promise.all([
      api(`/exam/bank/questions?limit=60${query}`),
      api('/exam/overview').catch(() => null),
    ]);
    examBankState.questions = data.items || [];
    examBankState.total = data.total || 0;
    const byKind = overview?.stats?.by_kind || {};
    examBankState.questionCounts = {
      wrong: Number(byKind.wrong || 0),
      bank: Number(byKind.bank || 0),
    };
    await Promise.all([
      loadExamLibraries(),
      loadExamBankCollections(),
      loadExamReview(),
      loadDueReview(),
      loadLatestOcrJob(),
      examBankState.pageMode === 'trash' ? loadExamTrash() : Promise.resolve(),
    ]);
    renderExamBankBody();
    syncPracticeExamTabCounts();
  } catch (error) {
    if (body) body.innerHTML = `<div class="exam-empty exam-empty-error">${escapeHtml(error.message)}</div>`;
  }
}

function syncPracticeExamTabCounts() {
  const bankTab = document.querySelector('[data-practice-mode="questionBank"]');
  if (bankTab) bankTab.textContent = `题库 ${examBankState.questionCounts.bank}`;
  const trashTab = document.querySelector('[data-practice-mode="trash"]');
  if (trashTab) trashTab.textContent = `回收站 ${examBankState.trash.length}`;
}

async function loadExamLibraries() {
  try {
    const data = await api('/learning/libraries');
    examBankState.libraries = data.items || [];
    if (!examBankState.targetLibraryId || !examBankState.libraries.some((item) => item.id === examBankState.targetLibraryId)) {
      examBankState.targetLibraryId = examBankState.libraries[0]?.id || '';
    }
  } catch (error) {
    examBankState.libraries = [];
    examBankState.targetLibraryId = '';
  }
}

async function loadExamBankCollections() {
  try {
    let data;
    try {
      data = await api('/exam/bank/collections');
    } catch {
      data = await api('/exam/tags?tag_type=bank_collection');
    }
    examBankState.bankCollections = data.items || [];
    if (
      !examBankState.targetBankCollectionId
      || !examBankState.bankCollections.some((item) => item.id === examBankState.targetBankCollectionId)
    ) {
      examBankState.targetBankCollectionId = examBankState.bankCollections[0]?.id || '';
    }
    if (
      examBankState.bankCollectionFilter
      && !examBankState.bankCollections.some((item) => item.id === examBankState.bankCollectionFilter)
    ) {
      examBankState.bankCollectionFilter = '';
    }
  } catch {
    examBankState.bankCollections = [];
    examBankState.targetBankCollectionId = '';
  }
}

function bankCollectionOptions(selectedId = '') {
  return examBankState.bankCollections
    .map((item) => `<option value="${escapeAttr(item.id)}" ${item.id === selectedId ? 'selected' : ''}>${escapeHtml(item.name)} · ${item.question_count || 0} 题</option>`)
    .join('') || '<option value="">还没有训练题库，先新建一个</option>';
}

function selectedBankCollection() {
  return examBankState.bankCollections.find(
    (item) => item.id === examBankState.targetBankCollectionId,
  ) || null;
}

async function loadExamReview() {
  if (!canReviewExam()) {
    examBankState.reviewQueue = [];
    return;
  }
  try {
    const data = await api('/exam/review/queue');
    examBankState.reviewQueue = data.items || [];
  } catch (error) {
    examBankState.reviewQueue = [];
  }
}

async function loadDueReview() {
  try {
    const data = await api('/exam/review/due?limit=30');
    examBankState.due = data.items || [];
  } catch (error) {
    examBankState.due = [];
  }
}

async function loadLatestOcrJob() {
  if (examBankState.ocrJob) return;
  try {
    const data = await api('/exam/ocr/jobs?limit=5');
    const active = (data.items || []).find((job) => job.status === 'queued' || job.status === 'running'
      || ((job.status === 'succeeded' || job.status === 'failed') && !job.batch_id));
    if (!active) return;
    await loadOcrJob(active.id, false);
    if (active.status === 'queued' || active.status === 'running') startExamOcrPolling(active.id);
  } catch (error) {
    /* 旧任务不影响题库主流程 */
  }
}

function libraryOptions(selectedId = '') {
  return examBankState.libraries
    .map((library) => `<option value="${escapeAttr(library.id)}" ${library.id === selectedId ? 'selected' : ''}>${escapeHtml(library.name)} · ${library.question_count || 0} 题</option>`)
    .join('') || '<option value="">还没有错题库，先新建一个</option>';
}

function openSingleQuestionImport() {
  examBankState.captureMode = 'single';
  examBankState.singleInputMode = 'text';
  examBankState.singleImage = '';
  renderExamBankBody();
}

function createQuestionLibrary() {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">新建错题本</span><h2>先给错题一个清楚的主题</h2><p>创建后会自动成为当前导入目标。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="new-question-library-form" class="wrong-book-create">
      <label><span>错题本名称</span><input id="new-question-library-name" maxlength="60" placeholder="例如：高数第一章易错题" required></label>
      <label><span>学科（可选）</span><input id="new-question-library-subject" maxlength="30" placeholder="例如：高等数学"></label>
      <div><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">创建错题本</button></div>
    </form>
  `, 'new-library-overlay');
}

async function submitQuestionLibrary(form) {
  const name = form.querySelector('#new-question-library-name')?.value.trim();
  const subject = form.querySelector('#new-question-library-subject')?.value.trim() || '';
  if (!name) return;
  try {
    const library = await api('/learning/libraries', {
      method: 'POST',
      body: { name, subject },
    });
    await loadExamLibraries();
    examBankState.targetLibraryId = library.id;
    closeOverlay();
    renderExamBankBody();
    const singleSelect = $('#single-library');
    if (singleSelect) singleSelect.innerHTML = libraryOptions(library.id);
    window.StudyForgePracticeFeature?.refreshBooks?.();
    toast('错题本已创建，并设为当前导入目标。');
  } catch (error) {
    toast(error.message, 'error');
  }
}

function createBankCollection() {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">新建训练题库</span><h2>按课程或考试建立题库</h2><p>创建后会自动成为当前导入目标。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="new-bank-collection-form" class="wrong-book-create">
      <label><span>训练题库名称</span><input id="new-bank-collection-name" maxlength="40" placeholder="例如：高等数学题库" required></label>
      <div><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">创建训练题库</button></div>
    </form>
  `, 'new-library-overlay');
}

async function submitBankCollection(form) {
  const name = form.querySelector('#new-bank-collection-name')?.value.trim();
  if (!name) return;
  try {
    let collection;
    try {
      collection = await api('/exam/bank/collections', {
        method: 'POST',
        body: { name },
      });
    } catch {
      const result = await api('/exam/tags', {
        method: 'POST',
        body: { tag_type: 'bank_collection', name },
      });
      collection = result.tag;
    }
    if (!collection?.id) throw new Error('训练题库创建失败');
    await loadExamBankCollections();
    examBankState.targetBankCollectionId = collection.id;
    closeOverlay();
    renderExamBankBody();
    toast('训练题库已创建，并设为当前导入目标。');
  } catch (error) {
    toast(error.message, 'error');
  }
}

function setSingleInputMode(mode) {
  examBankState.singleInputMode = mode === 'image' ? 'image' : 'text';
  document.querySelectorAll('[data-single-input-panel]').forEach((panel) => {
    const active = panel.dataset.singleInputPanel === examBankState.singleInputMode;
    panel.hidden = !active;
    panel.classList.toggle('is-active', active);
    panel.setAttribute('aria-hidden', String(!active));
  });
  document.querySelectorAll('[data-exam-action="single-input-text"], [data-exam-action="single-input-image"]').forEach((button) => {
    const active = button.dataset.examAction === `single-input-${examBankState.singleInputMode}`;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
}

async function analyzeSingleQuestionText() {
  const raw = document.querySelector('#single-question-raw-text')?.value.trim() || '';
  if (!raw) {
    toast('先把整道题粘贴到文字分析区。', 'error');
    return;
  }
  const button = document.querySelector('[data-exam-action="analyze-single-text"]');
  const status = document.querySelector('#single-question-analysis-status');
  if (button) {
    button.disabled = true;
    button.textContent = '分析中…';
  }
  if (status) status.innerHTML = '<span class="inline-loader"></span> 正在拆解题干、选项和知识点';
  try {
    const data = await api('/exam/imports/analyze-text', {
      method: 'POST',
      body: {
        raw_text: raw,
        allow_answer_analysis: Boolean(document.querySelector('[data-toggle-single-answer]')?.checked),
      },
    });
    const text = document.querySelector('#single-question-text');
    const options = document.querySelector('#single-question-options');
    const knowledge = document.querySelector('#single-question-knowledge');
    const answer = document.querySelector('#single-question-answer');
    const analysis = document.querySelector('#single-question-analysis');
    if (text) text.value = data.question_text || '';
    if (options) options.value = (data.options || []).join('\n');
    if (knowledge) knowledge.value = (data.knowledge_points || []).join('、');
    if (answer) answer.value = data.reference_answer || '';
    if (analysis) analysis.value = data.analysis || '';
    if (status) status.textContent = 'AI 已完成结构化拆分。请核对题干、选项和知识点，再保存。';
    toast('题目结构已生成，请确认后保存。');
  } catch (error) {
    if (status) status.innerHTML = `<span class="is-error">${escapeHtml(error.message)}</span>`;
    toast(error.message, 'error');
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = 'AI 拆分';
    }
  }
}

function setSingleTarget(target) {
  const selected = target === 'bank' ? 'bank' : 'wrong';
  const input = document.querySelector('#single-question-target');
  if (input) input.value = selected;
  document.querySelectorAll('[data-single-target]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.singleTarget === selected);
  });
  const wrongPanel = document.querySelector('#single-wrong-library');
  const bankPanel = document.querySelector('#single-bank-library');
  if (wrongPanel) wrongPanel.hidden = selected !== 'wrong';
  if (bankPanel) bankPanel.hidden = selected !== 'bank';
  const submitLabel = document.querySelector('#single-question-submit-label');
  if (submitLabel) submitLabel.textContent = selected === 'bank' ? '保存到训练题库' : '保存到错题本';
}

function showSingleQuestionImagePreview(file) {
  const preview = document.querySelector('#single-question-image-preview');
  if (!preview) return;
  if (examBankState.singleImagePreviewUrl) {
    URL.revokeObjectURL(examBankState.singleImagePreviewUrl);
    examBankState.singleImagePreviewUrl = '';
  }
  if (!file) {
    preview.hidden = true;
    preview.innerHTML = '';
    return;
  }
  const url = URL.createObjectURL(file);
  examBankState.singleImagePreviewUrl = url;
  preview.hidden = false;
  preview.innerHTML = `<img src="${escapeAttr(url)}" alt="已选择的题目图片"><span><strong>${escapeHtml(file.name)}</strong><small>${Math.max(1, Math.round(file.size / 1024))} KB</small></span><button type="button" class="text-btn" data-clear-single-question-image>移除</button>`;
}

function setSingleQuestionImage(file) {
  const input = document.querySelector('#single-question-image');
  if (!input || !file) return;
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    toast('请选择 PNG、JPG 或 WebP 图片。', 'error');
    return;
  }
  const transfer = new DataTransfer();
  transfer.items.add(file);
  input.files = transfer.files;
  setSingleInputMode('image');
  showSingleQuestionImagePreview(file);
  recognizeSingleQuestionImage(file);
}

function clearSingleQuestionImage() {
  const input = document.querySelector('#single-question-image');
  if (input) input.value = '';
  showSingleQuestionImagePreview(null);
  examBankState.singleDraftBatch = null;
  examBankState.singleDraftItems = [];
  const progress = document.querySelector('#single-question-recognition-progress');
  if (progress) progress.innerHTML = '';
}

async function recognizeSingleQuestionImage(file) {
  const progress = document.querySelector('#single-question-recognition-progress');
  if (!progress || !file) return;
  progress.innerHTML = '<div class="exam-bar exam-ocr-bar is-indeterminate"><i></i></div><p><span class="inline-loader"></span> 正在上传并识别题目，识别结果会填入下方编辑区</p>';
  try {
    const target = $('#single-question-target')?.value === 'bank' ? 'bank' : 'wrong';
    const data = await api('/exam/imports', {
      method: 'POST',
      body: {
        filename: file.name,
        kind: target,
        content_base64: await readExamFile(file),
        max_tokens: examBankState.ocrTokens,
        timeout_seconds: examBankState.ocrTimeout,
      },
    });
    examBankState.singleDraftBatch = data.batch;
    examBankState.singleDraftItems = data.items || [];
    const first = examBankState.singleDraftItems[0]?.payload || {};
    const text = document.querySelector('#single-question-text');
    const options = document.querySelector('#single-question-options');
    const knowledge = document.querySelector('#single-question-knowledge');
    const answer = document.querySelector('#single-question-answer');
    const analysis = document.querySelector('#single-question-analysis');
    if (text) text.value = first.question_text || '';
    if (options) options.value = (first.options || []).join('\n');
    if (knowledge) knowledge.value = (first.knowledge_points || []).join('、');
    if (answer) answer.value = first.reference_answer || '';
    if (analysis) analysis.value = first.analysis || '';
    const answerToggle = document.querySelector('[data-toggle-single-answer]');
    const answerFields = document.querySelector('[data-single-answer-fields]');
    if (answerToggle && (answer?.value || analysis?.value)) {
      answerToggle.checked = true;
      if (answerFields) answerFields.hidden = false;
    }
    progress.innerHTML = `<div class="exam-bar exam-ocr-bar"><i style="width:100%"></i></div><p>识别完成：${examBankState.singleDraftItems.length} 道题。结果已填入下方，可直接修改。</p>`;
    toast('识别完成，请核对下方题目结构。');
  } catch (error) {
    examBankState.singleDraftBatch = null;
    examBankState.singleDraftItems = [];
    progress.innerHTML = `<p class="is-error">${escapeHtml(error.message)}</p>`;
    toast(error.message, 'error');
  }
}

function singleItemPayload() {
  return {
    question_text: $('#single-question-text')?.value.trim() || '',
    options: ($('#single-question-options')?.value || '').split(/\n/).map((item) => item.trim()).filter(Boolean),
    reference_answer: $('#single-question-answer')?.value.trim() || '',
    analysis: $('#single-question-analysis')?.value.trim() || '',
    knowledge_points: ($('#single-question-knowledge')?.value || '').split(/[,，、]/).map((item) => item.trim()).filter(Boolean),
    difficulty: 'medium',
  };
}

async function submitSingleQuestion(form) {
  const target = $('#single-question-target')?.value || 'wrong';
  const libraryId = $('#single-library')?.value || '';
  const bankCollection = selectedBankCollection();
  if (target === 'wrong' && !libraryId) {
    toast('先新建一个错题库。', 'error');
    return;
  }
  if (target === 'bank' && !bankCollection) {
    toast('先新建一个训练题库。', 'error');
    return;
  }
  const file = $('#single-question-image')?.files?.[0];
  if (!file && !$('#single-question-text')?.value.trim()) {
    toast('输入题干或上传一张题目图片。', 'error');
    return;
  }
  const button = form.querySelector('[type="submit"]');
  setExamButtonBusy(button, true, '保存中…');
  try {
    if (file && examBankState.singleDraftBatch) {
      const firstItem = examBankState.singleDraftItems[0];
      if (!firstItem) throw new Error('图片没有识别出可保存的题目');
      const item = singleItemPayload();
      const patched = await api(`/exam/imports/${encodeURIComponent(examBankState.singleDraftBatch.id)}/items/${encodeURIComponent(firstItem.id)}`, {
        method: 'PATCH',
        body: item,
      });
      examBankState.singleDraftItems[0] = patched.item;
      await api(`/exam/imports/${encodeURIComponent(examBankState.singleDraftBatch.id)}/commit`, {
        method: 'POST',
        body: target === 'bank' ? { collection_name: bankCollection?.name || '' } : {},
      });
      if (target === 'wrong') {
        examBankState.kind = 'wrong';
        examBankState.targetLibraryId = libraryId;
        await mirrorItemsToWrongLibrary([patched.item]);
      }
      examBankState.singleDraftBatch = null;
      examBankState.singleDraftItems = [];
    } else if (file) {
      throw new Error('图片还在识别，请等识别完成后再保存。');
    } else {
      const item = singleItemPayload();
      if (target === 'wrong') {
        await api('/learning/questions/batch', {
          method: 'POST',
          body: { library_id: libraryId, items: [item] },
        });
      } else {
        await api('/exam/bank/questions', {
          method: 'POST',
          body: {
            kind: 'bank',
            question_text: item.question_text,
            options: item.options,
            reference_answer: item.reference_answer,
            analysis: item.analysis,
            knowledge_points: item.knowledge_points,
            error_types: [],
            difficulty: item.difficulty,
            question_type: item.options.length ? 'single_choice' : 'short_answer',
            source: '单题导入',
            tags: bankCollection ? [`题库:${bankCollection.name}`] : [],
            media: [],
          },
        });
      }
    }
    if (file && target === 'bank') examBankState.captureMode = 'multi';
    else examBankState.captureMode = '';
    await loadExamBank();
    window.StudyForgePracticeFeature?.refreshBooks?.();
    toast(file && target === 'bank' ? '识别完成，请校对后提交。' : '题目已保存到所选题库。', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

async function mirrorItemsToWrongLibrary(items) {
  if (examBankState.kind !== 'wrong' || !examBankState.targetLibraryId) return;
  const valid = (items || []).filter((item) => item.status === 'valid' && item.payload?.question_text);
  if (!valid.length) return;
  async function mediaBase64(payload) {
    const media = examDisplayMedia(payload.media)[0];
    if (!media?.path) return null;
    const response = await fetch(`${API}/exam/media?path=${encodeURIComponent(media.path)}`);
    if (!response.ok) return null;
    const blob = await response.blob();
    return await new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || '').split(',', 2)[1] || null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    });
  }
  const payloads = [];
  for (const item of valid) {
    payloads.push({
      question_text: item.payload.question_text,
      options: item.payload.options || [],
      reference_answer: item.payload.reference_answer || '',
      analysis: item.payload.analysis || '',
      knowledge_points: item.payload.knowledge_points || [],
      difficulty: item.payload.difficulty || 'medium',
      image_base64: await mediaBase64(item.payload),
    });
  }
  await api('/learning/questions/batch', {
    method: 'POST',
    body: {
      library_id: examBankState.targetLibraryId,
      items: payloads,
    },
  });
}

async function loadOcrJob(jobId, render = true) {
  try {
    const data = await api(`/exam/ocr/jobs/${encodeURIComponent(jobId)}`);
    examBankState.ocrJob = data.job;
    if (render && $('#exam-bank-body')) renderExamBankBody();
    return data.job;
  } catch (error) {
    return null;
  }
}

function startExamOcrPolling(jobId) {
  if (examOcrTimer) clearInterval(examOcrTimer);
  examOcrTimer = setInterval(async () => {
    const job = await loadOcrJob(jobId);
    if (!job || (job.status !== 'queued' && job.status !== 'running')) {
      clearInterval(examOcrTimer);
      examOcrTimer = null;
      if (job?.batch_id) await loadDueReview();
    }
  }, 1500);
}

async function applyExamOcrJob(button = null) {
  const job = examBankState.ocrJob;
  if (!job) return;
  setExamButtonBusy(button, true, '合并中…');
  try {
    const data = await api(`/exam/ocr/jobs/${encodeURIComponent(job.id)}/apply`, { method: 'POST' });
    examBankState.ocrJob = data.job;
    const detail = await api(`/exam/imports/${encodeURIComponent(data.batch.id)}`);
    examBankState.batch = detail.batch;
    examBankState.items = detail.items || [];
    toast(`已合并 ${data.batch.valid_count} 道图片题，先校对再提交。`);
    renderExamBankBody();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

function isExamImage(file) {
  return /\.(png|jpe?g|webp)$/i.test(file?.name || '');
}

function isExamDocument(file) {
  return /\.(pdf|docx?|doc)$/i.test(file?.name || '');
}

function examVisionEnabled() {
  return $('#exam-vision-mode')?.checked !== false;
}

async function uploadExamVision(file) {
  if (file.size > 30 * 1024 * 1024) {
    toast('文档超过 30MB 限制', 'error');
    return;
  }
  const format = String(file.name.split('.').pop() || '').toLowerCase();
  if (!['pdf', 'doc', 'docx'].includes(format)) return;
  examBankState.busy = true;
  examBankState.uploading = true;
  examBankState.ocrJob = null;
  renderExamBankBody();
  try {
    const content_base64 = await readExamFile(file);
    const data = await api('/exam/imports/vision', {
      method: 'POST',
      body: {
        filename: file.name,
        kind: examBankState.kind,
        format,
        content_base64,
        concurrency: examBankState.ocrConcurrency,
        max_tokens: examBankState.ocrTokens,
        timeout_seconds: examBankState.ocrTimeout,
      },
    });
    examBankState.batch = null;
    examBankState.items = [];
    examBankState.ocrJob = data.job;
    toast(`已创建逐页识别任务（${data.page_count} 页，${examBankState.ocrConcurrency} 页并发），后台处理中。`);
    startExamOcrPolling(data.job.id);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    examBankState.busy = false;
    examBankState.uploading = false;
    renderExamBankBody();
  }
}

async function uploadExamBatch(files) {
  if (examBankState.busy || !files.length) return;
  if (files.length > 10) {
    toast('一次最多选 10 张图片', 'error');
    return;
  }
  if (files.some((file) => file.size > 10 * 1024 * 1024)) {
    toast('单张图片不能超过 10MB', 'error');
    return;
  }
  examBankState.busy = true;
  renderExamBankBody();
  try {
    const images = await Promise.all(files.map(async (file) => ({
      filename: file.name,
      content_base64: await readExamFile(file),
    })));
    const data = await api('/exam/ocr/jobs', {
      method: 'POST',
      body: {
        kind: examBankState.kind,
        images,
        max_tokens: examBankState.ocrTokens,
        timeout_seconds: examBankState.ocrTimeout,
      },
    });
    examBankState.ocrJob = data.job;
    examBankState.batch = null;
    examBankState.items = [];
    toast(`已创建 ${files.length} 张图片的识别任务，后台处理中。`);
    startExamOcrPolling(data.job.id);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    examBankState.busy = false;
    renderExamBankBody();
  }
}

async function uploadExamFiles(files) {
  const list = [...(files || [])];
  if (!list.length) return;
  if (list.length > 1) {
    if (!list.every(isExamImage)) {
      toast('批量导入一次只支持图片', 'error');
      return;
    }
    await uploadExamBatch(list);
    return;
  }
  await uploadExamFile(list[0]);
}

function openExamOcrSettings() {
  if (typeof openDrawer !== 'function') {
    toast('识别设置只在学习空间内可用', 'error');
    return;
  }
  const concurrency = Number(examBankState.ocrConcurrency) || 3;
  const tokens = Number(examBankState.ocrTokens) || 32768;
  const timeout = Number(examBankState.ocrTimeout) || 120;
  const concurrencyPresets = [
    [1, '省额度', '一页一页跑，最稳但最慢'],
    [2, '平衡', '两页并发，适合网络一般'],
    [3, '推荐', '三页并发，速度和限流比较平衡'],
    [4, '快', '四页并发，可能触发限流'],
    [5, '极限', '五页并发，只适合短文档'],
  ];
  const tokenPresets = [
    [8192, '节省', '短题、题量少的页面'],
    [16384, '较快', '普通页面'],
    [32768, '推荐', '公式多、十几道题的大页面'],
    [49152, '很大', '整页密排/长解析，速度更慢'],
  ];
  const timeoutPresets = [
    [60, '快速', '网络很好时'],
    [120, '推荐', '大多数文档'],
    [180, '复杂', '公式特别多或模型很慢'],
    [300, '很慢', '只在反复超时时使用'],
  ];
  openDrawer(`
    <div class="drawer-head"><div><span class="eyebrow">PAGE RECOGNITION</span><h2>逐页识别设置</h2></div><button type="button" class="icon-btn" data-close-drawer aria-label="关闭">×</button></div>
    <div class="drawer-body recognition-settings">
      <div class="recognition-summary">
        <div><strong>${concurrency}</strong><span>页并发</span></div>
        <div><strong>${tokens}</strong><span>tokens / 页</span></div>
        <div><strong>${timeout}s</strong><span>单页超时</span></div>
      </div>
      <section class="recognition-block">
        <div class="recognition-block-head"><div><h3>同时识别几页</h3><p>页数多时更快，但更容易触发模型限流。</p></div><span>推荐 3 页</span></div>
        <div class="recognition-options">
          ${concurrencyPresets.map(([value, label, desc]) => `
            <button type="button" class="recognition-option ${concurrency === value ? 'is-active' : ''}" data-exam-action="ocr-concurrency" data-value="${value}" title="${escapeAttr(desc)}">
              <strong>${value}</strong><span>${label}</span>
            </button>`).join('')}
        </div>
        <label class="recognition-custom"><span>自定义</span><input id="exam-ocr-concurrency" class="text-input" type="number" min="1" max="5" step="1" value="${concurrency}" /><em>页</em></label>
      </section>
      <section class="recognition-block">
        <div class="recognition-block-head"><div><h3>每页识别额度</h3><p>题目多、公式多或解析长时使用更高额度。</p></div><span>推荐 32768</span></div>
        <div class="recognition-options">
          ${tokenPresets.map(([value, label, desc]) => `
            <button type="button" class="recognition-option ${tokens === value ? 'is-active' : ''}" data-exam-action="ocr-token" data-value="${value}" title="${escapeAttr(desc)}">
              <strong>${value}</strong><span>${label}</span>
            </button>`).join('')}
        </div>
        <label class="recognition-custom"><span>自定义</span><input id="exam-ocr-tokens" class="text-input" type="number" min="2048" max="65536" step="1024" value="${tokens}" /><em>tokens</em></label>
      </section>
      <section class="recognition-block">
        <div class="recognition-block-head"><div><h3>单页超时</h3><p>网络较差或模型较慢时适当延长。</p></div><span>推荐 120 秒</span></div>
        <div class="recognition-options">
          ${timeoutPresets.map(([value, label, desc]) => `
            <button type="button" class="recognition-option ${timeout === value ? 'is-active' : ''}" data-exam-action="ocr-timeout" data-value="${value}" title="${escapeAttr(desc)}">
              <strong>${value}</strong><span>${label}</span>
            </button>`).join('')}
        </div>
        <label class="recognition-custom"><span>自定义</span><input id="exam-ocr-timeout" class="text-input" type="number" min="30" max="600" step="10" value="${timeout}" /><em>秒</em></label>
      </section>
      <p class="recognition-footnote">设置保存后对下一次上传生效。被限流时先降低并发，不必提高额度。</p>
      <div class="recognition-footer"><button type="button" class="primary-btn" data-exam-action="save-ocr-settings">保存识别设置</button></div>
    </div>`);
}

function selectExamOcrPreset(action) {
  const kind = action.dataset.examAction;
  const value = Number(action.dataset.value || 0);
  const field = kind === 'ocr-concurrency'
    ? $('#exam-ocr-concurrency')
    : kind === 'ocr-token' ? $('#exam-ocr-tokens') : $('#exam-ocr-timeout');
  if (field) field.value = String(value);
  document.querySelectorAll(`[data-exam-action="${kind}"]`).forEach((button) => {
    button.classList.toggle('is-active', Number(button.dataset.value) === value);
  });
}

function saveExamOcrSettings() {
  const concurrency = Number($('#exam-ocr-concurrency')?.value || 0);
  const tokens = Number($('#exam-ocr-tokens')?.value || 0);
  const timeout = Number($('#exam-ocr-timeout')?.value || 0);
  if (!concurrency || concurrency < 1 || concurrency > 5) {
    toast('并发页数请填 1 到 5。', 'error');
    return;
  }
  if (!tokens || tokens < 2048 || tokens > 65536) {
    toast('单页 token 额度请填 2048 到 65536。', 'error');
    return;
  }
  if (!timeout || timeout < 30 || timeout > 600) {
    toast('单页超时请填 30 到 600 秒。', 'error');
    return;
  }
  examBankState.ocrConcurrency = Math.round(concurrency);
  examBankState.ocrTokens = Math.round(tokens);
  examBankState.ocrTimeout = Math.round(timeout);
  localStorage.setItem('zhixing-exam-ocr-concurrency', String(examBankState.ocrConcurrency));
  localStorage.setItem('zhixing-exam-ocr-tokens', String(examBankState.ocrTokens));
  localStorage.setItem('zhixing-exam-ocr-timeout', String(examBankState.ocrTimeout));
  if (typeof closeDrawer === 'function') closeDrawer();
  renderExamBankBody();
  toast(`已保存：${examBankState.ocrConcurrency} 页并发 · 每页 ${examBankState.ocrTokens} tokens · 超时 ${examBankState.ocrTimeout} 秒，下次上传生效。`);
}

async function reviewExamQuestion(questionId, status) {
  try {
    await api(`/exam/review/${encodeURIComponent(questionId)}`, {
      method: 'POST',
      body: { status, reason: status === 'withdrawn' ? '老师撤回' : '老师审核通过' },
    });
    toast(status === 'published' ? '已发布。' : '已撤回。');
    await loadExamBank();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function readExamFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || '').split(',', 2)[1] || '');
    reader.onerror = () => reject(new Error('文件读取失败'));
    reader.readAsDataURL(file);
  });
}

async function uploadExamFile(file) {
  if (!file || examBankState.busy) return;
  if (isExamDocument(file) && examVisionEnabled()) {
    await uploadExamVision(file);
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    toast('文件超过 10MB 限制', 'error');
    return;
  }
  examBankState.busy = true;
  renderExamBankBody();
  try {
    const content_base64 = await readExamFile(file);
    const data = await api('/exam/imports', {
      method: 'POST',
      body: {
        filename: file.name,
        kind: examBankState.kind,
        content_base64,
      },
    });
    examBankState.batch = data.batch;
    examBankState.items = data.items || [];
    toast(`已解析 ${data.batch.total_count} 行，先校对再提交。`);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    examBankState.busy = false;
    renderExamBankBody();
  }
}

async function saveExamItem(itemId, button = null) {
  const row = document.querySelector(`[data-exam-row="${itemId}"]`);
  if (!row) return;
  const patch = collectExamItemPatch(itemId);
  if (!patch) return;
  setExamButtonBusy(button, true, '保存中…');
  row.classList.add('is-busy');
  try {
    const data = await api(`/exam/imports/${encodeURIComponent(examBankState.batch.id)}/items/${encodeURIComponent(itemId)}`, {
      method: 'PATCH',
      body: patch,
    });
    examBankState.items = examBankState.items.map((item) => (item.id === itemId ? data.item : item));
    examBankState.batch = {
      ...examBankState.batch,
      valid_count: examBankState.items.filter((item) => item.status === 'valid').length,
      invalid_count: examBankState.items.filter((item) => item.status === 'invalid').length,
      duplicate_count: examBankState.items.filter((item) => item.status === 'duplicate').length,
    };
    renderExamBankBody();
    toast('已保存校对。');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
    row.classList.remove('is-busy');
  }
}

async function reformatExamItem(itemId, button = null, { quiet = false } = {}) {
  const patch = collectExamItemPatch(itemId);
  if (!patch) return false;
  if (!String(patch.question_text || '').trim()) {
    if (!quiet) toast('题干为空，先填写或粘贴题目再重排。', 'error');
    return false;
  }
  setExamButtonBusy(button, true, 'AI 重排中…');
  const row = document.querySelector(`[data-exam-row="${itemId}"]`);
  row?.classList.add('is-busy');
  try {
    if (!quiet) toast('正在让 AI 审查并重排，通常需要十几秒…');
    const data = await api(`/exam/imports/${encodeURIComponent(examBankState.batch.id)}/items/${encodeURIComponent(itemId)}/format-text`, {
      method: 'POST',
      body: {
        question_text: patch.question_text,
        reference_answer: patch.reference_answer || '',
      },
    });
    examBankState.items = examBankState.items.map((item) => (item.id === itemId ? data.item : item));
    renderExamBankBody();
    if (!quiet) toast('AI 已清理并重排，编辑框和预览已同步；请核对公式。');
    return true;
  } catch (error) {
    if (!quiet) toast(error.message, 'error');
    return false;
  } finally {
    setExamButtonBusy(button, false);
    row?.classList.remove('is-busy');
  }
}

async function aiRepairAll(button = null) {
  const ids = examBankState.items
    .filter((item) => examSelfCheck([item.payload?.question_text || '', item.payload?.reference_answer || '', ...(item.payload?.options || [])].join('\n')).length)
    .map((item) => item.id);
  if (!ids.length) {
    toast('当前没有自查发现的问题；可以直接保存，或逐题点「AI 重排」。', 'info');
    return;
  }
  if (!window.confirm(`将逐题调用 AI 审查 ${ids.length} 道题，可能耗时几分钟。继续吗？`)) return;
  setExamButtonBusy(button, true, 'AI 审查中…');
  let ok = 0;
  let failed = 0;
  for (let index = 0; index < ids.length; index += 1) {
    const itemId = ids[index];
    toast(`AI 审查中 ${index + 1}/${ids.length}…`);
    const passed = await reformatExamItem(itemId, null, { quiet: true });
    if (passed) ok += 1; else failed += 1;
  }
  setExamButtonBusy(button, false);
  toast(`AI 审查完成：成功 ${ok} 道${failed ? `，失败 ${failed} 道` : ''}；请抽查后保存/提交。`, failed ? 'info' : 'success');
}

async function commitExamBatch(button = null) {
  if (!examBankState.batch) return;
  const bankCollection = selectedBankCollection();
  if (examBankState.kind === 'bank' && !bankCollection) {
    toast('先新建或选择一个训练题库。', 'error');
    return;
  }
  setExamButtonBusy(button, true, '提交中…');
  try {
    const data = await api(`/exam/imports/${encodeURIComponent(examBankState.batch.id)}/commit`, {
      method: 'POST',
      body: examBankState.kind === 'bank'
        ? { collection_name: bankCollection?.name || '' }
        : {},
    });
    await mirrorItemsToWrongLibrary(examBankState.items);
    window.StudyForgePracticeFeature?.refreshBooks?.();
    toast(`已提交 ${data.created_count} 道题，跳过重复 ${data.skipped_count} 道。`);
    examBankState.batch = null;
    examBankState.items = [];
    await loadExamBank();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

function updateExamSelectionUI() {
  const count = document.querySelector('[data-exam-selected-count]');
  if (count) count.textContent = String(examBankState.selected.size);
  const boxes = [...document.querySelectorAll('[data-exam-select]')];
  const selectAll = $('#exam-select-all');
  if (selectAll) {
    selectAll.checked = boxes.length > 0 && boxes.every((box) => examBankState.selected.has(box.dataset.examSelect));
    selectAll.indeterminate = examBankState.selected.size > 0 && !selectAll.checked;
  }
  document.querySelectorAll('[data-exam-action="export"], [data-exam-action="bulk-delete"]').forEach((button) => {
    button.disabled = examBankState.selected.size === 0;
  });
}

async function exportExamQuestions(format, button = null) {
  const ids = [...examBankState.selected];
  if (!ids.length) {
    toast('先勾选要导出的题目', 'error');
    return;
  }
  setExamButtonBusy(button, true, ($('#exam-export-ai')?.checked ? 'AI 解答并导出中…' : '导出中…'));
  try {
    const data = await api('/exam/exports', {
      method: 'POST',
      body: {
        question_ids: ids,
        format,
        include_answer: $('#exam-export-answer')?.checked ?? true,
        include_analysis: $('#exam-export-analysis')?.checked ?? true,
        include_meta: $('#exam-export-meta')?.checked ?? true,
        include_original: $('#exam-export-original')?.checked ?? false,
        original_position: $('#exam-export-position')?.value || 'after',
        ai_answers: $('#exam-export-ai')?.checked ?? true,
      },
    });
    const headers = state.token ? { Authorization: `Bearer ${state.token}` } : {};
    const response = await fetch(data.download_url, { headers });
    if (!response.ok) throw new Error('导出文件下载失败');
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = data.filename || `错题整理.${format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    toast(`已导出 ${data.question_count} 题（${format.toUpperCase()}）。`);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

async function recordExamAttempt(questionId, correct) {
  if (examBankState.attemptsInFlight.has(questionId)) return;
  examBankState.attemptsInFlight.add(questionId);
  const question = examBankState.questions.find((item) => item.id === questionId) || {};
  const errorType = (question.error_types || [])[0] || (correct ? '' : '练习错题');
  try {
    const data = await api('/exam/attempts', {
      method: 'POST',
      body: {
        question_id: questionId,
        is_correct: correct,
        error_type: errorType,
        source: 'bank',
        event_id: `exam-ui-${crypto.randomUUID()}`,
      },
    });
    toast(correct ? '已记录答对，掌握度已刷新。' : '已记录答错，学情已刷新。', correct ? 'success' : 'error');
    if (data.mastery) {
      examBankState.insight = null;
    }
    await loadDueReview();
    renderExamBankBody();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    examBankState.attemptsInFlight.delete(questionId);
  }
}

async function loadExamMatches(questionId, mode = 'match') {
  try {
    const path = mode === 'similar'
      ? `/exam/questions/${encodeURIComponent(questionId)}/similar?limit=5`
      : `/exam/questions/${encodeURIComponent(questionId)}/matches`;
    const data = await api(path);
    const question = examBankState.questions.find((item) => item.id === questionId) || {};
    examBankState.matchPanel = {
      mode: mode === 'similar' ? 'similar' : 'match',
      title: question.question_text || '',
      items: data.items || data.matches || [],
    };
    renderExamBankBody();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function examInsightShellHTML() {
  return `
    <div class="exam-insight" id="exam-insight">
      <div class="exam-bank-head">
        <div>
          <span class="eyebrow">LEARNING INSIGHT</span>
          <h2>学情看板</h2>
          <p>按知识点聚合作答事件，显示掌握度、薄弱点与错因分布。</p>
        </div>
        <button type="button" class="ghost-btn" data-exam-action="refresh-insight">${icon('refresh')} 刷新</button>
      </div>
      <div id="exam-insight-body"><div class="exam-empty">正在计算学情…</div></div>
    </div>`;
}

function examInsightBodyHTML() {
  const data = examBankState.insight;
  if (!data) return '<div class="exam-empty">还没有作答记录。先在题库里点「答对 / 答错」。</div>';
  const mastery = data.mastery || [];
  const label = { mastered: '已掌握', learning: '学习中', not_mastered: '未掌握', insufficient_data: '样本不足' };
  return `
    <div class="exam-stat-grid">
      <div class="exam-stat"><b>${data.summary.total_attempts || 0}</b><span>作答次数</span></div>
      <div class="exam-stat"><b>${Math.round(Number(data.summary.accuracy || 0) * 100)}%</b><span>正确率</span></div>
      <div class="exam-stat"><b>${data.summary.mastered_count || 0}</b><span>已掌握知识点</span></div>
      <div class="exam-stat"><b>${data.summary.weak_count || 0}</b><span>未掌握知识点</span></div>
    </div>
    <div class="exam-insight-grid">
      <section class="exam-insight-card">
        <h3>知识点掌握度</h3>
        ${mastery.length ? mastery.map((item) => `
          <div class="exam-mastery-row">
            <div><strong>${escapeHtml(item.knowledge_point)}</strong><span class="exam-muted">${item.sample_size} 次</span></div>
            <div class="exam-bar"><i style="width:${Math.round(Number(item.correct_rate || 0) * 100)}%"></i></div>
            <span class="exam-status exam-status-${escapeAttr(item.mastery)}">${label[item.mastery] || item.mastery}</span>
          </div>`).join('') : '<div class="exam-empty">还没有足够作答。</div>'}
      </section>
      <section class="exam-insight-card">
        <h3>错因分布</h3>
        ${(data.summary.error_distribution || []).length ? data.summary.error_distribution.map((item) => `
          <div class="exam-error-row"><span>${escapeHtml(item.error_type)}</span><b>${item.count}</b></div>`).join('') : '<div class="exam-empty">暂无错因标注。</div>'}
        <h3 class="exam-subhead">最近作答</h3>
        ${(data.recent || []).length ? data.recent.map((item) => `
          <div class="exam-recent-row"><span>${escapeHtml(item.question_text || '题目已删除')}</span><b class="${item.is_correct ? 'is-correct' : 'is-wrong'}">${item.is_correct ? '对' : '错'}</b></div>`).join('') : '<div class="exam-empty">暂无记录。</div>'}
      </section>
    </div>`;
}

function startExamInsightPolling() {
  if (examInsightTimer) return;
  examInsightTimer = setInterval(() => {
    if (typeof learningState !== 'undefined' && learningState.tab === 'insight' && $('#exam-insight-body')) {
      loadExamInsight();
    }
  }, 10000);
}

async function loadExamInsight() {
  const body = $('#exam-insight-body');
  if (body) body.innerHTML = '<div class="exam-empty">正在计算学情…</div>';
  startExamInsightPolling();
  try {
    const [mastery, stateData, attempts] = await Promise.all([
      api('/exam/mastery'),
      api('/exam/study-state'),
      api('/exam/attempts?limit=10'),
    ]);
    examBankState.insight = {
      mastery: mastery.items || [],
      summary: stateData,
      recent: (attempts.items || []).map((item) => ({ ...item, question_text: item.question_text || '' })),
    };
    if (body) body.innerHTML = examInsightBodyHTML();
  } catch (error) {
    if (body) body.innerHTML = `<div class="exam-empty exam-empty-error">${escapeHtml(error.message)}</div>`;
  }
}

function examClassifySummary(data) {
  const inline = data.summary?.inline || 0;
  const figures = data.summary?.figures || 0;
  return `AI 已分析：${inline} 张公式图转排版，${figures} 张保留为附图，请核对。`;
}

async function classifyExamItem(itemId, button = null) {
  const batch = examBankState.batch;
  if (!batch || !itemId) return;
  setExamButtonBusy(button, true, '分析中…');
  try {
    toast('正在判断每张图是题干公式还是辅助图，可能需要十几秒…');
    const data = await api(`/exam/imports/${batch.id}/items/${itemId}/classify-media`, { method: 'POST' });
    const index = examBankState.items.findIndex((item) => item.id === itemId);
    if (index >= 0 && data.item) examBankState.items[index] = data.item;
    renderExamBankBody();
    toast(examClassifySummary(data));
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

async function classifyAllExamMedia(button = null) {
  const batch = examBankState.batch;
  if (!batch) return;
  const targets = examBankState.items.filter((item) => (item.payload?.media || []).length && item.payload?.raw_text);
  if (!targets.length) {
    toast('没有需要分析的图片；旧批次请重新导入后再试。', 'error');
    return;
  }
  if (!window.confirm(`将逐题分析 ${targets.length} 道题的图片，可能需要几分钟，页面请保持打开。继续吗？`)) return;
  setExamButtonBusy(button, true, '批量分析中…');
  let done = 0;
  let failed = 0;
  for (const item of targets) {
    try {
      toast(`AI 分析图片 ${done + failed + 1}/${targets.length}…`);
      const data = await api(`/exam/imports/${batch.id}/items/${item.id}/classify-media`, { method: 'POST' });
      const index = examBankState.items.findIndex((row) => row.id === item.id);
      if (index >= 0 && data.item) examBankState.items[index] = data.item;
      done += 1;
      renderExamBankBody();
    } catch (error) {
      failed += 1;
      toast(`${item.row_number || ''} 行分析失败：${error.message}`, 'error');
    }
  }
  toast(`图片分析完成：成功 ${done} 道，失败 ${failed} 道。请逐题校对公式和附图。`);
  setExamButtonBusy(button, false);
}

async function enrichExamItem(itemId, button = null) {
  const batch = examBankState.batch;
  if (!batch || !itemId) return;
  setExamButtonBusy(button, true, '补答案中…');
  try {
    toast('正在让 AI 结合配图分析，可能需要十几秒…');
    const data = await api(`/exam/imports/${batch.id}/items/${itemId}/ai-enrich`, { method: 'POST' });
    const index = examBankState.items.findIndex((item) => item.id === itemId);
    if (index >= 0 && data.item) examBankState.items[index] = data.item;
    renderExamBankBody();
    toast(data.message || 'AI 已补全答案/解析，请核对');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    setExamButtonBusy(button, false);
  }
}

document.addEventListener('click', (event) => {
  const singleTarget = event.target.closest('[data-single-target]');
  if (singleTarget) {
    event.preventDefault();
    setSingleTarget(singleTarget.dataset.singleTarget);
    return;
  }
  if (event.target.closest('[data-clear-single-question-image]')) {
    event.preventDefault();
    clearSingleQuestionImage();
    return;
  }
  const action = event.target.closest('[data-exam-action]');
  if (!action) return;
  event.preventDefault();
  const kind = action.dataset.examAction;
  if (kind === 'single-import') openSingleQuestionImport();
  if (kind === 'single-input-text') setSingleInputMode('text');
  if (kind === 'single-input-image') setSingleInputMode('image');
  if (kind === 'analyze-single-text') analyzeSingleQuestionText();
  if (kind === 'focus-multi-import') {
    examBankState.captureMode = 'multi';
    renderExamBankBody();
  }
  if (kind === 'close-capture') {
    examBankState.captureMode = '';
    renderExamBankBody();
  }
  if (kind === 'new-library') createQuestionLibrary();
  if (kind === 'new-bank-collection') createBankCollection();
  if (kind === 'choose-file') $('#exam-file')?.click();
  if (kind === 'ocr-settings') openExamOcrSettings();
  if (kind === 'ocr-concurrency' || kind === 'ocr-token' || kind === 'ocr-timeout') selectExamOcrPreset(action);
  if (kind === 'save-ocr-settings') saveExamOcrSettings();
  if (kind === 'refresh') loadExamBank();
  if (kind === 'commit') commitExamBatch(action);
  if (kind === 'save-item') saveExamItem(action.dataset.itemId, action);
  if (kind === 'reformat-item') reformatExamItem(action.dataset.itemId, action);
  if (kind === 'ai-repair-item') reformatExamItem(action.dataset.itemId, action);
  if (kind === 'ai-repair-all') aiRepairAll(action);
  if (kind === 'self-check') examSelfCheckAll();
  if (kind === 'toggle-readable') toggleExamReadable();
  if (kind === 'repair-item') {
    const row = action.closest('[data-exam-row]');
    examRepairItem(action.dataset.itemId || row?.dataset.examRow || '');
  }
  if (kind === 'repair-all') examRepairAll();
  if (kind === 'delete-item') deleteExamItem(action.dataset.itemId, action);
  if (kind === 'toggle-trash') toggleExamTrash();
  if (kind === 'restore-question') restoreExamQuestion(action.dataset.id);
  if (kind === 'purge-question') purgeExamQuestion(action.dataset.id);
  if (kind === 'edit-question') openExamEdit(action.dataset.id);
  if (kind === 'practice-bank-question') {
    window.StudyForgePracticeFeature?.startBankQuestion?.(action.dataset.id);
  }
  if (kind === 'close-edit') { examBankState.editQuestion = null; renderExamBankBody(); }
  if (kind === 'save-edit') saveExamEdit(action.dataset.id);
  if (kind === 'delete-question') deleteExamQuestion(action.dataset.id);
  if (kind === 'bulk-delete') deleteSelectedQuestions(action);
  if (kind === 'bulk-restore') restoreSelectedTrash(action);
  if (kind === 'view-media') openExamLightbox(action);
  if (kind === 'close-lightbox') closeExamLightbox();
  if (kind === 'ai-enrich') enrichExamItem(action.dataset.itemId, action);
  if (kind === 'classify-media') classifyExamItem(action.dataset.itemId, action);
  if (kind === 'classify-all') classifyAllExamMedia(action);
  if (kind === 'export') exportExamQuestions(action.dataset.format || 'pdf', action);
  if (kind === 'attempt-correct') recordExamAttempt(action.dataset.id, true);
  if (kind === 'attempt-wrong') recordExamAttempt(action.dataset.id, false);
  if (kind === 'similar') loadExamMatches(action.dataset.id, 'similar');
  if (kind === 'match') loadExamMatches(action.dataset.id, 'match');
  if (kind === 'review') reviewExamQuestion(action.dataset.id, action.dataset.status || 'published');
  if (kind === 'refresh-due') loadDueReview().then(() => renderExamBankBody());
  if (kind === 'apply-ocr') applyExamOcrJob(action);
  if (kind === 'reveal-due') {
    const id = action.dataset.id;
    if (examBankState.revealedDue.has(id)) examBankState.revealedDue.delete(id);
    else examBankState.revealedDue.add(id);
    renderExamBankBody();
  }
  if (kind === 'close-match') {
    examBankState.matchPanel = null;
    renderExamBankBody();
  }
  if (kind === 'refresh-insight') loadExamInsight();
  if (kind === 'search') {
    examBankState.query = $('#exam-search')?.value.trim() || '';
    loadExamBank();
  }
});

document.addEventListener('input', (event) => {
  const field = event.target.closest('[data-exam-field]');
  if (!field) return;
  const row = field.closest('[data-exam-row]');
  if (!row) return;
  if (field.dataset.examField === 'question_text' || field.dataset.examField === 'reference_answer') {
    row.classList.add('is-dirty');
  }
});

document.addEventListener('change', (event) => {
  if (event.target.matches('[data-toggle-single-answer]')) {
    const fields = document.querySelector('[data-single-answer-fields]');
    if (fields) fields.hidden = !event.target.checked;
    if (!event.target.checked) {
      const answer = document.querySelector('#single-question-answer');
      const analysis = document.querySelector('#single-question-analysis');
      if (answer) answer.value = '';
      if (analysis) analysis.value = '';
    }
    return;
  }
  if (event.target.id === 'exam-kind') {
    examBankState.kind = event.target.value;
    renderExamBankBody();
    return;
  }
  if (event.target.id === 'exam-target-library') {
    examBankState.targetLibraryId = event.target.value;
    return;
  }
  if (event.target.id === 'exam-target-bank-collection') {
    examBankState.targetBankCollectionId = event.target.value;
    return;
  }
  if (event.target.id === 'bank-collection-filter') {
    examBankState.bankCollectionFilter = event.target.value;
    renderExamBankBody();
    return;
  }
  if (event.target.id === 'single-question-target') {
    const wrong = event.target.value === 'wrong';
    const panel = $('#single-wrong-library');
    const bankPanel = $('#single-bank-library');
    if (panel) panel.hidden = !wrong;
    if (bankPanel) bankPanel.hidden = wrong;
    return;
  }
  if (event.target.id === 'single-bank-collection') {
    examBankState.targetBankCollectionId = event.target.value;
    return;
  }
  if (event.target.id === 'single-library') {
    examBankState.targetLibraryId = event.target.value;
    return;
  }
  if (event.target.id === 'single-question-image') {
    const [file] = event.target.files || [];
    if (file) showSingleQuestionImagePreview(file);
    return;
  }
  if (event.target.id === 'exam-file') {
    const files = [...(event.target.files || [])];
    event.target.value = '';
    uploadExamFiles(files);
  }
  if (event.target.id === 'exam-select-all') {
    if (event.target.checked) examBankState.questions.forEach((question) => examBankState.selected.add(question.id));
    else examBankState.selected.clear();
    document.querySelectorAll('[data-exam-select]').forEach((box) => {
      box.checked = event.target.checked;
      box.closest('.exam-question-card')?.classList.toggle('is-selected', event.target.checked);
    });
    updateExamSelectionUI();
    return;
  }
  if (event.target.id === 'exam-trash-select-all') {
    if (event.target.checked) examBankState.trash.forEach((item) => examBankState.trashSelected.add(item.id));
    else examBankState.trashSelected.clear();
    document.querySelectorAll('[data-exam-trash-select]').forEach((box) => { box.checked = event.target.checked; });
    updateExamTrashSelectionUI();
    return;
  }
  if (event.target.dataset.examTrashSelect) {
    const id = event.target.dataset.examTrashSelect;
    if (event.target.checked) examBankState.trashSelected.add(id);
    else examBankState.trashSelected.delete(id);
    updateExamTrashSelectionUI();
    return;
  }
  if (event.target.dataset.examSelect) {
    const id = event.target.dataset.examSelect;
    if (event.target.checked) examBankState.selected.add(id);
    else examBankState.selected.delete(id);
    event.target.closest('.exam-question-card')?.classList.toggle('is-selected', event.target.checked);
    updateExamSelectionUI();
  }
});

document.addEventListener('paste', (event) => {
  const imagePanel = document.querySelector('[data-single-input-panel="image"]:not([hidden])');
  if (!imagePanel) return;
  const file = [...(event.clipboardData?.items || [])]
    .find((item) => item.kind === 'file' && item.type.startsWith('image/'))
    ?.getAsFile();
  if (!file) return;
  event.preventDefault();
  setSingleQuestionImage(file);
});

document.addEventListener('dragover', (event) => {
  const dropzone = event.target.closest('.single-question-dropzone');
  if (!dropzone) return;
  event.preventDefault();
  dropzone.classList.add('is-dragging');
});

document.addEventListener('dragleave', (event) => {
  const dropzone = event.target.closest('.single-question-dropzone');
  if (dropzone && !dropzone.contains(event.relatedTarget)) {
    dropzone.classList.remove('is-dragging');
  }
});

document.addEventListener('drop', (event) => {
  const dropzone = event.target.closest('.single-question-dropzone');
  if (!dropzone) return;
  event.preventDefault();
  dropzone.classList.remove('is-dragging');
  const file = [...(event.dataTransfer?.files || [])]
    .find((item) => ['image/png', 'image/jpeg', 'image/webp'].includes(item.type));
  if (file) setSingleQuestionImage(file);
});

document.addEventListener('submit', (event) => {
  if (event.target.id === 'single-question-form') {
    event.preventDefault();
    submitSingleQuestion(event.target);
  }
  if (event.target.id === 'new-question-library-form') {
    event.preventDefault();
    submitQuestionLibrary(event.target);
  }
  if (event.target.id === 'new-bank-collection-form') {
    event.preventDefault();
    submitBankCollection(event.target);
  }
});

document.addEventListener('click', (event) => {
  if (event.target.id === 'exam-lightbox') closeExamLightbox();
});

document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  const box = document.getElementById('exam-lightbox');
  if (box && !box.hidden) closeExamLightbox();
  if (examBankState.editQuestion) {
    examBankState.editQuestion = null;
    renderExamBankBody();
  }
});
