(function () {
  const practiceState = {
    libraries: [],
    booksLoaded: false,
    booksLoading: false,
    activeLibraryId: '',
    questions: [],
    questionsLoading: false,
    activeQuestionId: '',
    answers: {},
    creatingBook: false,
    lastMessage: '',
    reviewItems: [],
    attempts: [],
    activityLoaded: false,
    activityLoading: false,
    sourceMode: 'wrong',
    bankQuestions: [],
    bankLoaded: false,
    bankLoading: false,
    activeBankQuestionId: '',
    bankAnswers: {},
  };

  const weekdayNames = ['一', '二', '三', '四', '五', '六', '日'];

  function tabs(practice) {
    const authenticated = Boolean(state.user && !state.user.anonymous);
    const mode = state.practiceMode;
    const stage = mode === 'bank' ? 'capture'
      : ['books', 'questionBank', 'trash'].includes(mode) ? 'manage'
        : mode === 'practice' ? 'practice' : 'review';
    const stages = [
      ['capture', '收题', 'bank'],
      ['manage', '管理', 'books'],
      ['practice', '练习', 'practice'],
      ['review', '复习', 'review'],
    ];
    const subviews = stage === 'manage'
      ? [['books', `错题本 ${practiceState.libraries.length}`], ['questionBank', `题库 ${typeof examBankState !== 'undefined' ? examBankState.total : 0}`], ['trash', `回收站 ${typeof examBankState !== 'undefined' ? examBankState.trash.length : 0}`]]
      : stage === 'review'
        ? [['review', `复习队列 ${authenticated ? practiceState.reviewItems.length : practice.review_queue.length}`], ['history', `作答记录 ${authenticated ? practiceState.attempts.length : practice.attempt_history.length}`]]
        : [];
    return `<div class="practice-stage-navigation">
      <nav class="practice-stage-switch" aria-label="练习流程">
        ${stages.map(([key, label, target]) => `<button type="button" class="${stage === key ? 'is-active' : ''}" data-practice-mode="${target}" aria-current="${stage === key ? 'step' : 'false'}">${label}</button>`).join('')}
      </nav>
      ${subviews.length ? `<nav class="practice-subnav" aria-label="${stage === 'manage' ? '题目管理' : '复习记录'}">${subviews.map(([key, label]) => `<button type="button" class="${mode === key ? 'is-active' : ''}" data-practice-mode="${key}" aria-current="${mode === key ? 'page' : 'false'}">${label}</button>`).join('')}</nav>` : ''}
    </div>`;
  }

  function renderPracticeFeature() {
    const practice = state.data.practice;
    const mode = state.practiceMode;
    const authenticated = Boolean(state.user && !state.user.anonymous);
    schedulePracticeActivity();
    const head = mode === 'bank'
      ? pageHead('先把题目收进来，再决定放进哪个错题本。', '单题和多题导入现在分开显示；导入前可选择训练题库或具体错题本。')
      : mode === 'books'
        ? pageHead('错题不是一堆散题，而是按学习问题归档。', '新建错题本，查看每题来源，并从任意一本开始针对性练习。')
        : mode === 'questionBank'
          ? pageHead('统一查看已经进入题库的题目。', '搜索、筛选、修改和导出；错题本负责个人归类，这里是全部题库资产。')
          : mode === 'trash'
            ? pageHead('删除不是永久消失。', '回收站保留 7 天，可恢复或彻底删除。')
        : mode === 'review'
          ? pageHead('今天要复习什么，由过去的作答决定。', authenticated ? '错题本作答会按间隔进入下一次复习。' : '系统示例题和错题本作答都会进入下一次复习安排。')
          : mode === 'history'
            ? pageHead('不是只看对错，要看见学习轨迹。', '每次作答都保留题目、结果、时间和下一次复习日期。')
            : pageHead('练习不是判分，是把看过的内容变成会做。', authenticated ? '从你的错题本选择一组题开始真实作答。' : '系统示例题用于演示完整流程；导入到错题本的题可以选择后真实作答。');

    if (mode === 'bank') {
      if (typeof examBankState !== 'undefined') {
        if (examBankState.pageMode !== 'import') examBankState.captureMode = '';
        examBankState.pageMode = 'import';
      }
      const mounted = typeof examBankShellHTML === 'function'
        ? examBankShellHTML()
        : '<div class="empty-state-large">错题导入模块加载中…</div>';
      return `${head}${tabs(practice)}<div id="exam-bank-mount">${mounted}</div>`;
    }
    if (mode === 'books') return `${head}${tabs(practice)}${renderBooks()}`;
    if (mode === 'questionBank' || mode === 'trash') {
      if (typeof examBankState !== 'undefined') {
        examBankState.pageMode = mode === 'trash' ? 'trash' : 'bank_questions';
      }
      const mounted = typeof examBankShellHTML === 'function'
        ? examBankShellHTML()
        : '<div class="empty-state-large">题库模块加载中…</div>';
      return `${head}${tabs(practice)}<div id="exam-bank-mount">${mounted}</div>`;
    }
    if (mode === 'review') {
      schedulePracticeActivity();
      return `${head}${tabs(practice)}${renderReview(practice)}`;
    }
    if (mode === 'history') {
      schedulePracticeActivity();
      return `${head}${tabs(practice)}${renderHistory(practice)}`;
    }
    return `${head}${tabs(practice)}${renderPractice(practice)}`;
  }

  function scheduleBooksLoad() {
    if (practiceState.booksLoaded || practiceState.booksLoading) return;
    loadBooks();
  }

  async function loadBooks(force = false) {
    if (practiceState.booksLoading || (practiceState.booksLoaded && !force)) return;
    practiceState.booksLoading = true;
    try {
      const data = await api('/api/v1/learning/libraries');
      practiceState.libraries = data.items || [];
      practiceState.booksLoaded = true;
      if (practiceState.activeLibraryId && !practiceState.libraries.some((item) => item.id === practiceState.activeLibraryId)) {
        practiceState.activeLibraryId = '';
        practiceState.questions = [];
      }
      syncExamBankLibraries();
    } catch (error) {
      practiceState.lastMessage = error.message;
    } finally {
      practiceState.booksLoading = false;
      if (state.view === 'practice') renderApp();
    }
  }

  function syncExamBankLibraries() {
    if (typeof examBankState === 'undefined') return;
    examBankState.libraries = practiceState.libraries.map((item) => ({ ...item }));
    if (!examBankState.targetLibraryId || !examBankState.libraries.some((item) => item.id === examBankState.targetLibraryId)) {
      examBankState.targetLibraryId = examBankState.libraries[0]?.id || '';
    }
  }

  function renderBooks() {
    scheduleBooksLoad();
    const active = practiceState.libraries.find((item) => item.id === practiceState.activeLibraryId);
    return `
      <section class="wrong-book-home">
        <div class="wrong-book-toolbar">
          <div>
            <span class="action-kicker">我的错题本</span>
            <h2>${practiceState.libraries.length} 个错题本</h2>
            <p>新建错题本后，单题、多题和图片识别结果都可以直接导入这里。</p>
          </div>
          <button type="button" class="button-primary" data-practice-action="show-create-book">新建错题本</button>
        </div>
        ${practiceState.creatingBook ? renderCreateBookForm() : ''}
        ${practiceState.booksLoading && !practiceState.booksLoaded
          ? '<div class="practice-loading"><span class="inline-loader"></span>正在读取错题本</div>'
          : practiceState.libraries.length
            ? `<div class="wrong-book-grid">${practiceState.libraries.map((book, index) => `
                <article class="wrong-book-card ${book.id === practiceState.activeLibraryId ? 'is-active' : ''}" style="--book-index:${index}">
                  <button type="button" class="wrong-book-main" data-practice-action="open-book" data-library-id="${escapeAttr(book.id)}">
                    <span class="wrong-book-number">${String(index + 1).padStart(2, '0')}</span>
                    <span><strong>${escapeHtml(book.name)}</strong><small>${escapeHtml(book.subject || '未设置学科')} · ${Number(book.question_count || 0)} 道题</small></span>
                  </button>
                  <button type="button" class="button-text" data-practice-action="practice-book" data-library-id="${escapeAttr(book.id)}" ${Number(book.question_count || 0) ? '' : 'disabled'}>开始练习</button>
                </article>`).join('')}</div>`
            : `<div class="empty-state-large">${icon('book')}<strong>还没有错题本</strong><p>先建一个“高数易错题”或“程序设计错题”，再导入题目。</p><button type="button" class="button-primary" data-practice-action="show-create-book">新建第一个错题本</button></div>`}
      </section>
      ${active ? renderBookQuestions(active) : ''}`;
  }

  function renderCreateBookForm() {
    return `
      <form class="wrong-book-create" id="wrong-book-create-form">
        <label><span>错题本名称</span><input id="wrong-book-name" maxlength="60" placeholder="例如：高数第一章易错题" autofocus></label>
        <label><span>学科（可选）</span><input id="wrong-book-subject" maxlength="30" placeholder="例如：高等数学"></label>
        <div><button type="button" class="button-secondary" data-practice-action="cancel-create-book">取消</button><button type="submit" class="button-primary">创建并选择</button></div>
      </form>`;
  }

  function renderBookQuestions(book) {
    return `
      <section class="wrong-book-detail">
        <div class="panel-heading">
          <div><h2>${escapeHtml(book.name)}</h2><p>${escapeHtml(book.subject || '未设置学科')} · ${practiceState.questions.length} 道题</p></div>
          <div class="wrong-book-detail-actions">
            <button type="button" class="button-secondary" data-practice-mode="bank">导入题目</button>
            <button type="button" class="button-primary" data-practice-action="practice-book" data-library-id="${escapeAttr(book.id)}" ${practiceState.questions.length ? '' : 'disabled'}>练习这本</button>
          </div>
        </div>
        ${practiceState.questionsLoading
          ? '<div class="practice-loading"><span class="inline-loader"></span>正在读取题目</div>'
          : practiceState.questions.length
            ? `<div class="wrong-question-list">${practiceState.questions.map((question, index) => `
                <article class="wrong-question-row">
                  <span>${index + 1}</span>
                  <div><strong>${escapeHtml(question.question_text)}</strong><small>${escapeHtml(question.knowledge_points || '未标注知识点')} · ${escapeHtml(question.difficulty || '中等')}</small></div>
                  <button type="button" class="text-btn" data-practice-action="practice-question" data-library-id="${escapeAttr(book.id)}" data-question-id="${escapeAttr(question.id)}">练习</button>
                </article>`).join('')}</div>`
            : '<div class="empty-state-large">这个错题本还是空的。<button type="button" class="button-secondary" data-practice-mode="bank">去导入第一道题</button></div>'}
      </section>`;
  }

  function renderPractice(practice) {
    const authenticated = Boolean(state.user && !state.user.anonymous);
    const selectedBook = practiceState.libraries.find((item) => item.id === practiceState.activeLibraryId);
    if (practiceState.sourceMode === 'bank') {
      scheduleBankQuestions();
      return renderBankPractice();
    }
    scheduleBooksLoad();
    const sourceBar = `
      <section class="practice-source-bar">
        <div><strong>题目来源</strong><span>${authenticated ? '可以从自己的错题本选题，也可以直接练训练题库。' : '系统示例题适合体验流程；错题本和题库里的题才是你自己导入和整理的内容。'}</span></div>
        <div class="practice-source-actions">
          <button type="button" class="is-active" data-practice-action="use-wrong-books">从错题本选题</button>
          <button type="button" data-practice-action="use-question-bank">从训练题库选题 ${practiceState.bankQuestions.length ? `· ${practiceState.bankQuestions.length}` : ''}</button>
          ${authenticated ? '' : `<button type="button" class="${practiceState.activeLibraryId ? '' : 'is-active'}" data-practice-action="use-demo-practice">系统示例题 · ${practice.questions.length}</button>`}
          <select data-practice-action="pick-practice-book">
            <option value="">从错题本选择…</option>
            ${practiceState.libraries.map((book) => `<option value="${escapeAttr(book.id)}" ${book.id === practiceState.activeLibraryId ? 'selected' : ''}>${escapeHtml(book.name)} · ${Number(book.question_count || 0)} 题</option>`).join('')}
          </select>
          <button type="button" class="button-text" data-practice-mode="books">管理错题本</button>
        </div>
      </section>`;
    if (selectedBook) return `${sourceBar}${renderImportedPractice(selectedBook)}`;
    if (authenticated) {
      return `${sourceBar}<div class="empty-state-large">${icon('book')}<strong>选择一本错题本开始练习</strong><p>练习页只展示你真实导入的题目。还没有题目时，先去“错题导入”收入或批量导入。</p><div><button type="button" class="button-secondary" data-practice-mode="books">管理错题本</button><button type="button" class="button-primary" data-practice-mode="bank">导入错题</button></div></div>`;
    }
    return `${sourceBar}${renderDemoPractice(practice)}`;
  }

  async function scheduleBankQuestions(force = false) {
    if (practiceState.bankLoading || (practiceState.bankLoaded && !force)) return;
    practiceState.bankLoading = true;
    try {
      const data = await api('/api/v1/exam/bank/questions?kind=bank&limit=200');
      practiceState.bankQuestions = data.items || [];
      practiceState.bankLoaded = true;
      practiceState.activeBankQuestionId = practiceState.activeBankQuestionId
        || practiceState.bankQuestions[0]?.id
        || '';
    } catch (error) {
      practiceState.lastMessage = error.message;
      toast(error.message);
    } finally {
      practiceState.bankLoading = false;
      if (state.view === 'practice' && state.practiceMode === 'practice') renderApp();
    }
  }

  function renderBankPractice() {
    const question = practiceState.bankQuestions.find(
      (item) => item.id === practiceState.activeBankQuestionId,
    ) || practiceState.bankQuestions[0];
    const answer = question ? practiceState.bankAnswers[question.id] : null;
    const sourceBar = `
      <section class="practice-source-bar">
        <div><strong>题目来源</strong><span>训练题库中的每一道题都可以直接进入练习并记录作答。</span></div>
        <div class="practice-source-actions">
          <button type="button" data-practice-action="use-wrong-books">从错题本选题</button>
          <button type="button" class="is-active" data-practice-action="use-question-bank">从训练题库选题 ${practiceState.bankQuestions.length ? `· ${practiceState.bankQuestions.length}` : ''}</button>
          <button type="button" class="button-text" data-practice-mode="questionBank">管理题库</button>
        </div>
      </section>`;
    if (practiceState.bankLoading) {
      return `${sourceBar}<div class="practice-loading"><span class="inline-loader"></span>正在读取训练题库</div>`;
    }
    if (!question) {
      return `${sourceBar}<div class="empty-state-large">${icon('paper')}<strong>训练题库还没有题目</strong><p>先到“错题导入”中把题目导入训练题库。</p><button type="button" class="button-primary" data-practice-mode="bank">导入训练题</button></div>`;
    }
    setTimeout(hydratePracticeMedia, 0);
    return `
      ${sourceBar}
      <div class="practice-layout imported-practice-layout">
        <aside class="question-list">
          <p class="rail-label">训练题库 · ${practiceState.bankQuestions.length}</p>
          ${practiceState.bankQuestions.map((item, index) => `
            <button type="button" class="q-pill ${item.id === question.id ? 'is-active' : ''} ${practiceState.bankAnswers[item.id] ? 'is-done' : ''}" data-practice-action="select-bank-question" data-question-id="${escapeAttr(item.id)}">
              <span class="q-index">${index + 1}</span>
              <span><strong>${escapeHtml((item.knowledge_points || []).join('、') || '未标注知识点')}</strong><span>${escapeHtml(item.difficulty || '中等')}</span></span>
              <i class="q-status"></i>
            </button>`).join('')}
        </aside>
        <article class="question-sheet imported-question-sheet">
          <div class="question-meta"><span class="tag">训练题库</span><span class="tag is-warm">${escapeHtml(question.difficulty || 'medium')}</span><span class="tag">${escapeHtml((question.knowledge_points || []).join('、') || '未标注知识点')}</span></div>
          <div class="imported-question-text">${renderRichText(question.question_text || '')}</div>
          ${(question.media || []).length ? `<div class="practice-media-list">${question.media.map((item) => `<img data-practice-media="${escapeAttr(item.path || '')}" alt="题目附图">`).join('')}</div>` : ''}
          ${(question.options || []).length ? `<div class="imported-options">${question.options.map((option, index) => `<p>${String.fromCharCode(65 + index)}. ${renderRichText(option)}</p>`).join('')}</div>` : ''}
          <form id="bank-practice-form" data-question-id="${escapeAttr(question.id)}">
            <textarea id="bank-practice-answer" rows="7" placeholder="写下答案或解题过程">${escapeHtml(answer?.text || '')}</textarea>
            <div class="question-actions">
              <button type="button" class="button-secondary" data-practice-action="reveal-bank-answer" data-question-id="${escapeAttr(question.id)}">查看参考答案</button>
              <button type="button" class="button-secondary" data-practice-action="grade-bank-answer" data-correct="0" data-question-id="${escapeAttr(question.id)}">我还没做对</button>
              <button type="button" class="button-primary" data-practice-action="grade-bank-answer" data-correct="1" data-question-id="${escapeAttr(question.id)}">我答对了</button>
            </div>
          </form>
          ${answer?.revealed ? `<div class="answer-status"><strong>参考答案</strong><p>${renderRichText(answer.revealed.reference_answer || question.reference_answer || '暂无参考答案')}</p>${answer.revealed.analysis ? `<small>${renderRichText(answer.revealed.analysis)}</small>` : ''}</div>` : ''}
          ${answer?.recorded ? `<div class="answer-status ${answer.correct ? '' : 'is-wrong'}"><strong>${answer.correct ? '已记录：答对' : '已记录：需要复习'}</strong><p>本次作答已经进入练习记录与复习安排。</p></div>` : ''}
        </article>
        <aside class="mastery-panel"><p class="rail-label">题库练习</p><div class="quality-line"><span>当前题号</span><strong>${practiceState.bankQuestions.findIndex((item) => item.id === question.id) + 1} / ${practiceState.bankQuestions.length}</strong></div><div class="quality-line"><span>已记录</span><strong>${Object.values(practiceState.bankAnswers).filter((item) => item.recorded).length} 道</strong></div><div class="review-note"><strong>怎么记录</strong><p>查看答案后根据自己的实际作答选择“答对”或“还没做对”，结果会保存到练习记录。</p></div></aside>
      </div>`;
  }

  async function hydratePracticeMedia() {
    await Promise.all([...document.querySelectorAll('img[data-practice-media]')].map(async (img) => {
      if (img.dataset.loaded || !img.dataset.practiceMedia) return;
      img.dataset.loaded = '1';
      try {
        const response = await api(`/api/v1/exam/media?path=${encodeURIComponent(img.dataset.practiceMedia)}`);
        img.src = URL.createObjectURL(await response.blob());
      } catch {
        img.remove();
      }
    }));
  }

  function renderDemoPractice(practice) {
    const question = practice.questions.find((item) => item.id === state.activeQuestion) || practice.questions[0];
    const result = state.answers[question.id];
    return `
      <div class="practice-layout">
        <aside class="question-list">
          <p class="rail-label">示例诊断题 · ${practice.questions.length}</p>
          <p class="question-provenance">这 3 道题由 NovaFlow 随附，仅用于演示“作答 → 判分 → 复习”的完整流程。</p>
          ${practice.questions.map((item, index) => `
            <button type="button" class="q-pill ${item.id === question.id ? 'is-active' : ''} ${state.answers[item.id] ? 'is-done' : ''}" data-question-id="${item.id}">
              <span class="q-index">${index + 1}</span>
              <span><strong>${escapeHtml(item.topic)}</strong><span>${escapeHtml(item.difficulty)}</span></span>
              <i class="q-status"></i>
            </button>`).join('')}
        </aside>
        <article class="question-sheet">
          <div class="question-meta"><span class="tag">示例诊断</span><span class="tag is-warm">${escapeHtml(question.difficulty)}</span><span class="tag">系统提供</span></div>
          <h2>${escapeHtml(question.prompt)}</h2>
          <div class="option-list">${question.options.map((option, index) => {
            const letter = String.fromCharCode(65 + index);
            const selected = state.selectedAnswer === letter;
            const correct = result && letter === question.correct;
            const wrong = result && selected && !result.correct;
            return `<button type="button" class="option ${selected ? 'is-selected' : ''} ${correct ? 'is-correct' : ''} ${wrong ? 'is-wrong' : ''}" data-answer="${letter}" ${result ? 'disabled' : ''}><span class="option-letter">${letter}</span><span>${escapeHtml(option)}</span></button>`;
          }).join('')}</div>
          <div class="question-actions"><button type="button" class="button-primary" data-action="submit-answer" ${!state.selectedAnswer || result ? 'disabled' : ''}>检查答案</button><button type="button" class="button-secondary" data-action="next-question">下一题</button></div>
          ${result ? `<div class="answer-status ${result.correct ? '' : 'is-wrong'}"><strong>${result.correct ? '答对了，安排 3 天后确认。' : '这里还没稳，已加入复习。'}</strong><p>${escapeHtml(result.explanation)}</p><small>依据：${escapeHtml(result.citation)}</small></div>` : ''}
        </article>
        ${renderMastery(practice)}
      </div>`;
  }

  function renderMastery(practice) {
    return `
      <aside class="mastery-panel">
        <p class="rail-label">本轮表现</p>
        <div class="mastery-ring" style="--value:${practice.accuracy}"><div><strong>${practice.accuracy}%</strong><span>当前正确率</span></div></div>
        <div class="quality-line"><span>待复习错题</span><strong>${practice.mistake_count} 道</strong></div>
        <div class="quality-line"><span>最薄弱</span><strong>过拟合</strong></div>
        <div class="review-note"><strong>示例题与导入题的区别</strong><p>示例题不能代替你的真实错题；导入到错题本后，可以从“开始练习”进入真实题目。</p></div>
      </aside>`;
  }

  function renderImportedPractice(book) {
    const question = practiceState.questions.find((item) => item.id === practiceState.activeQuestionId) || practiceState.questions[0];
    if (!question) {
      return `<div class="empty-state-large"><strong>${escapeHtml(book.name)}里还没有题</strong><p>先去“错题导入”添加题目。</p><button type="button" class="button-primary" data-practice-mode="bank">导入题目</button></div>`;
    }
    const answer = practiceState.answers[question.id];
    return `
      <div class="practice-layout imported-practice-layout">
        <aside class="question-list">
          <p class="rail-label">${escapeHtml(book.name)} · ${practiceState.questions.length}</p>
          ${practiceState.questions.map((item, index) => `<button type="button" class="q-pill ${item.id === question.id ? 'is-active' : ''} ${practiceState.answers[item.id] ? 'is-done' : ''}" data-practice-action="select-imported-question" data-question-id="${escapeAttr(item.id)}"><span class="q-index">${index + 1}</span><span><strong>${escapeHtml(item.knowledge_points || '未标注知识点')}</strong><span>${escapeHtml(item.difficulty || '中等')}</span></span><i class="q-status"></i></button>`).join('')}
        </aside>
        <article class="question-sheet imported-question-sheet">
          <div class="question-meta"><span class="tag">我的错题</span><span class="tag is-warm">${escapeHtml(question.difficulty || '中等')}</span><span class="tag">${escapeHtml(question.knowledge_points || '未标注知识点')}</span></div>
          ${question.image_url ? `<img class="imported-question-image" src="${escapeAttr(question.image_url)}" alt="错题原图">` : ''}
          <div class="imported-question-text">${renderRichText(question.question_text)}</div>
          ${question.options?.length ? `<div class="imported-options">${question.options.map((option) => `<p>${escapeHtml(option)}</p>`).join('')}</div>` : ''}
          <form id="imported-practice-form" data-question-id="${escapeAttr(question.id)}">
            <textarea id="imported-practice-answer" rows="6" placeholder="写下答案或解题过程">${escapeHtml(answer?.answer || answer?.text || '')}</textarea>
            <div class="question-actions"><button type="button" class="button-secondary" data-practice-action="reveal-answer" data-question-id="${escapeAttr(question.id)}">查看参考答案</button><button type="submit" class="button-primary">提交批改</button></div>
          </form>
          ${answer?.feedback ? `<div class="answer-status ${answer.feedback.correctness === 'correct' ? '' : 'is-wrong'}"><strong>${answer.feedback.correctness === 'correct' ? '答对了' : answer.feedback.correctness === 'partial' ? '部分正确' : '还需要修正'}</strong><p>${escapeHtml(answer.feedback.feedback || '')}</p>${answer.revealed ? `<small>参考答案：${escapeHtml(answer.revealed.reference_answer || '未填写')}</small>` : ''}</div>` : ''}
          ${!answer?.feedback && answer?.revealed ? `<div class="answer-status"><strong>参考答案</strong><p>${renderRichText(answer.revealed.reference_answer || '未填写')}</p>${answer.revealed.analysis ? `<small>${renderRichText(answer.revealed.analysis)}</small>` : ''}</div>` : ''}
        </article>
        <aside class="mastery-panel"><p class="rail-label">这本错题</p><div class="quality-line"><span>题目数量</span><strong>${practiceState.questions.length} 道</strong></div><div class="quality-line"><span>已完成</span><strong>${Object.keys(practiceState.answers).length} 道</strong></div><div class="review-note"><strong>为什么练自己的错题？</strong><p>这里的题目来自你导入的截图、文档或手工录入，批改后会进入复习队列。</p></div></aside>
      </div>`;
  }

  function renderReview(practice) {
    const authenticated = Boolean(state.user && !state.user.anonymous);
    if (authenticated) {
      const items = practiceState.reviewItems;
      return `<div class="review-board">${practiceState.activityLoading && !practiceState.activityLoaded ? '<div class="practice-loading"><span class="inline-loader"></span>正在读取复习队列</div>' : items.length ? items.map((item) => `<article class="review-card"><div><span class="tag is-warm">到期 ${escapeHtml(item.review_due || '今天')}</span><h2>${escapeHtml(item.question_text)}</h2><p>${escapeHtml(item.knowledge_points || '未标注知识点')}</p></div><button type="button" class="button-primary" data-practice-action="practice-question" data-library-id="${escapeAttr(item.library_id)}" data-question-id="${escapeAttr(item.id)}">再练一次</button></article>`).join('') : `<div class="empty-state-large">${icon('check')}<strong>当前没有到期错题</strong><p>完成错题本作答后，系统会按间隔安排下一次复习。</p><button class="button-secondary" type="button" data-practice-mode="books">打开错题本</button></div>`}</div>`;
    }
    return `<div class="review-board">${practice.review_queue.length ? practice.review_queue.map((item) => `<article class="review-card"><div><span class="tag is-warm">到期 ${escapeHtml(item.due_date)}</span><h2>${escapeHtml(item.prompt)}</h2><p>${escapeHtml(item.reason)}</p><small>${escapeHtml(item.citation)}</small></div><button type="button" class="button-primary" data-review-question="${escapeAttr(item.question_id)}">再练一次</button></article>`).join('') : `<div class="empty-state-large">${icon('check')}<strong>当前系统示例题没有到期复习</strong><p>完成系统示例题或错题本练习后，这里会按日期出现。</p><button class="button-secondary" type="button" data-practice-mode="practice">去做诊断题</button></div>`}</div>`;
  }

  function renderHistory(practice) {
    const authenticated = Boolean(state.user && !state.user.anonymous);
    if (authenticated) {
      return `<section class="history-sheet"><div class="history-row history-head"><span>题目</span><span>结果</span><span>作答日期</span><span>下次复习</span></div>${practiceState.attempts.length ? practiceState.attempts.map((item) => `<div class="history-row"><span><strong>${escapeHtml(item.knowledge_points || item.question_text)}</strong><small>${escapeHtml(item.question_text)}</small></span><span class="${item.correctness === 'correct' ? 'result-good' : 'result-bad'}">${item.correctness === 'correct' ? '答对' : item.correctness === 'partial' ? '部分正确' : '答错'}</span><span>${escapeHtml(item.created_at.slice(0, 10))}</span><span>${escapeHtml(item.review_due || '待安排')}</span></div>`).join('') : '<p class="empty-row">还没有真实作答记录。</p>'}</section>`;
    }
    return `<section class="history-sheet"><div class="history-row history-head"><span>题目</span><span>结果</span><span>作答日期</span><span>下次复习</span></div>${practice.attempt_history.length ? practice.attempt_history.map((item) => `<div class="history-row"><span><strong>${escapeHtml(item.topic)}</strong><small>${escapeHtml(item.question_id)}</small></span><span class="${item.correct ? 'result-good' : 'result-bad'}">${item.correct ? '答对' : '答错'}</span><span>${escapeHtml(item.attempted_at)}</span><span>${escapeHtml(item.next_review_date)}</span></div>`).join('') : '<p class="empty-row">还没有作答记录。</p>'}</section>`;
  }

  function schedulePracticeActivity() {
    if (!state.user || state.user.anonymous || practiceState.activityLoaded || practiceState.activityLoading) return;
    loadPracticeActivity();
  }

  async function loadPracticeActivity() {
    if (practiceState.activityLoading || practiceState.activityLoaded) return;
    practiceState.activityLoading = true;
    try {
      const [review, attempts] = await Promise.all([
        api('/api/v1/learning/review'),
        api('/api/v1/learning/attempts?limit=50'),
      ]);
      practiceState.reviewItems = review.items || [];
      practiceState.attempts = attempts.items || [];
      practiceState.activityLoaded = true;
    } catch (error) {
      practiceState.lastMessage = error.message;
    } finally {
      practiceState.activityLoading = false;
      if (state.view === 'practice') renderApp();
    }
  }

  async function openBook(libraryId, practiceNow = false) {
    practiceState.activeLibraryId = libraryId;
    practiceState.questionsLoading = true;
    practiceState.questions = [];
    practiceState.activeQuestionId = '';
    renderApp();
    try {
      const data = await api(`/api/v1/learning/questions?library_id=${encodeURIComponent(libraryId)}`);
      practiceState.questions = data.items || [];
      practiceState.activeQuestionId = practiceState.questions[0]?.id || '';
      if (practiceNow && practiceState.questions.length) state.practiceMode = 'practice';
    } catch (error) {
      toast(error.message);
    } finally {
      practiceState.questionsLoading = false;
      renderApp();
    }
  }

  async function openDeepLink(libraryId, questionId) {
    state.practiceMode = 'practice';
    await openBook(libraryId, true);
    if (!practiceState.questions.some((item) => item.id === questionId)) {
      toast('练习记录不存在、已删除或不属于当前用户。');
      return false;
    }
    practiceState.activeQuestionId = questionId;
    renderApp();
    window.requestAnimationFrame(() => {
      document
        .querySelector(`[data-question-id="${CSS.escape(questionId)}"]`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    return true;
  }

  async function createBook(form) {
    const name = form.querySelector('#wrong-book-name')?.value.trim();
    const subject = form.querySelector('#wrong-book-subject')?.value.trim() || '';
    if (!name) {
      toast('先填写错题本名称。');
      return;
    }
    try {
      const library = await api('/api/v1/learning/libraries', {
        method: 'POST',
        body: JSON.stringify({ name, subject }),
      });
      practiceState.creatingBook = false;
      await loadBooks(true);
      if (typeof examBankState !== 'undefined') examBankState.targetLibraryId = library.id;
      await openBook(library.id);
      toast('错题本已创建并选中。');
    } catch (error) {
      toast(error.message);
    }
  }

  async function revealAnswer(questionId) {
    const storedAnswer = document.querySelector('#imported-practice-answer')?.value || '';
    if (storedAnswer) {
      practiceState.answers[questionId] = {
        ...(practiceState.answers[questionId] || {}),
        text: storedAnswer,
      };
    }
    try {
      const solution = await api(`/api/v1/learning/questions/${encodeURIComponent(questionId)}/solution`);
      practiceState.answers[questionId] = {
        ...(practiceState.answers[questionId] || {}),
        revealed: solution,
      };
      renderApp();
    } catch (error) {
      const fallback = typeof examBankState !== 'undefined'
        ? examBankState.questions.find((item) => item.id === questionId)
        : null;
      if (fallback?.reference_answer) {
        practiceState.answers[questionId] = {
          ...(practiceState.answers[questionId] || {}),
          text: storedAnswer,
          revealed: fallback,
        };
        renderApp();
        return;
      }
      toast(error.message || '参考答案暂时无法读取。');
    }
  }

  async function revealBankAnswer(questionId) {
    try {
      const result = await api(`/api/v1/exam/bank/questions/${encodeURIComponent(questionId)}`);
      practiceState.bankAnswers[questionId] = {
        ...(practiceState.bankAnswers[questionId] || {}),
        revealed: result.question,
      };
      renderApp();
    } catch (error) {
      toast(error.message);
    }
  }

  async function gradeBankAnswer(questionId, correct) {
    const answer = document.querySelector('#bank-practice-answer')?.value.trim() || '';
    if (!answer) {
      toast('先写下答案或解题过程，再记录结果。');
      return;
    }
    try {
      await api('/api/v1/exam/attempts', {
        method: 'POST',
        body: JSON.stringify({
          question_id: questionId,
          answer_text: answer,
          is_correct: correct,
          source: 'bank-practice',
          event_id: `bank-practice-${crypto.randomUUID()}`,
        }),
      });
      practiceState.bankAnswers[questionId] = {
        ...(practiceState.bankAnswers[questionId] || {}),
        text: answer,
        recorded: true,
        correct,
      };
      toast(correct ? '已记录为答对。' : '已记录，后续会安排复习。');
      renderApp();
    } catch (error) {
      toast(error.message);
    }
  }

  async function submitImportedAnswer(form) {
    const questionId = form.dataset.questionId;
    const answer = form.querySelector('textarea')?.value.trim() || '';
    if (!answer) {
      toast('先写下答案或解题过程。');
      return;
    }
    const button = form.querySelector('[type="submit"]');
    if (form.dataset.submitting === 'true') return;
    if (button) button.disabled = true;
    form.dataset.submitting = 'true';
    if (!form.dataset.attemptEventId) {
      form.dataset.attemptEventId = `practice-${crypto.randomUUID()}`;
    }
    try {
      const result = await api(`/api/v1/learning/questions/${encodeURIComponent(questionId)}/attempts`, {
        method: 'POST',
        body: JSON.stringify({
          answer,
          event_id: form.dataset.attemptEventId,
        }),
      });
      practiceState.answers[questionId] = {
        answer,
        feedback: result.feedback,
        review: result.review,
      };
      practiceState.activityLoaded = false;
      delete form.dataset.attemptEventId;
      toast('批改完成，已安排下一次复习。');
      renderApp();
    } catch (error) {
      toast(error.message);
    } finally {
      if (button) button.disabled = false;
      form.dataset.submitting = 'false';
    }
  }

  function renderApp() {
    if (typeof window.render === 'function') window.render();
  }

  document.addEventListener('click', (event) => {
    const action = event.target.closest('[data-practice-action]');
    if (!action) return;
    const kind = action.dataset.practiceAction;
    if (kind === 'show-create-book') {
      practiceState.creatingBook = true;
      renderApp();
    } else if (kind === 'cancel-create-book') {
      practiceState.creatingBook = false;
      renderApp();
    } else if (kind === 'open-book') {
      openBook(action.dataset.libraryId);
    } else if (kind === 'practice-book') {
      openBook(action.dataset.libraryId, true);
    } else if (kind === 'practice-question') {
      openBook(action.dataset.libraryId, true).then(() => {
        practiceState.activeQuestionId = action.dataset.questionId;
        renderApp();
      });
    } else if (kind === 'use-demo-practice') {
      practiceState.sourceMode = 'wrong';
      practiceState.activeLibraryId = '';
      practiceState.questions = [];
      practiceState.activeQuestionId = '';
      renderApp();
    } else if (kind === 'select-imported-question') {
      practiceState.activeQuestionId = action.dataset.questionId;
      renderApp();
    } else if (kind === 'use-wrong-books') {
      practiceState.sourceMode = 'wrong';
      renderApp();
    } else if (kind === 'use-question-bank') {
      practiceState.sourceMode = 'bank';
      renderApp();
      scheduleBankQuestions();
    } else if (kind === 'select-bank-question') {
      practiceState.activeBankQuestionId = action.dataset.questionId;
      renderApp();
    } else if (kind === 'reveal-answer') {
      revealAnswer(action.dataset.questionId);
    } else if (kind === 'reveal-bank-answer') {
      revealBankAnswer(action.dataset.questionId);
    } else if (kind === 'grade-bank-answer') {
      gradeBankAnswer(
        action.dataset.questionId,
        action.dataset.correct === '1',
      );
    }
  });

  document.addEventListener('change', (event) => {
    if (event.target.matches('[data-practice-action="pick-practice-book"]')) {
      const libraryId = event.target.value;
      if (libraryId) openBook(libraryId, true);
    }
  });

  document.addEventListener('submit', (event) => {
    if (event.target.id === 'wrong-book-create-form') {
      event.preventDefault();
      createBook(event.target);
    }
    if (event.target.id === 'imported-practice-form') {
      event.preventDefault();
      submitImportedAnswer(event.target);
    }
  });

  document.addEventListener('input', (event) => {
    if (event.target.id === 'imported-practice-answer') {
      const form = event.target.closest('#imported-practice-form');
      const questionId = form?.dataset.questionId;
      if (questionId) {
        practiceState.answers[questionId] = {
          ...(practiceState.answers[questionId] || {}),
          text: event.target.value,
        };
      }
    }
    if (event.target.id === 'bank-practice-answer') {
      const form = event.target.closest('#bank-practice-form');
      const questionId = form?.dataset.questionId;
      if (questionId) {
        practiceState.bankAnswers[questionId] = {
          ...(practiceState.bankAnswers[questionId] || {}),
          text: event.target.value,
        };
      }
    }
  });

  window.StudyForgePracticeFeature = {
    render: renderPracticeFeature,
    loadBooks,
    refreshBooks: () => loadBooks(true),
    openDeepLink,
    showCreateBook() {
      practiceState.creatingBook = true;
      renderApp();
    },
    get activeLibraryId() {
      return practiceState.activeLibraryId;
    },
    async startBankQuestion(questionId) {
      practiceState.sourceMode = 'bank';
      practiceState.activeBankQuestionId = questionId;
      state.practiceMode = 'practice';
      await scheduleBankQuestions();
      renderApp();
    },
  };
})();
