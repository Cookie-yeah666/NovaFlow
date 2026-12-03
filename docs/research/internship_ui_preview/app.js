const jobs = [
  {
    id: "design-ai-app",
    title: "AI 应用开发实习生",
    company: "示例科技",
    city: "上海",
    remote: true,
    pay: "¥250–350 / 天",
    payMin: 250,
    period: "3 个月+",
    days: "每周 4 天",
    cohort: "2027 届本科及以上",
    score: 92,
    requirements: ["Python", "FastAPI", "RAG", "SQL"],
    source: "企业官方 API",
    updated: "8 分钟前",
  },
  {
    id: "design-backend",
    title: "后端开发实习生",
    company: "星河云",
    city: "杭州",
    remote: true,
    pay: "¥200–280 / 天",
    payMin: 200,
    period: "3–6 个月",
    days: "每周 4 天",
    cohort: "本科及以上",
    score: 87,
    requirements: ["Python", "Go", "Redis", "Docker"],
    source: "公开展示页",
    updated: "18 分钟前",
  },
  {
    id: "design-multimodal",
    title: "多模态算法实习生",
    company: "原点智能",
    city: "北京",
    remote: false,
    pay: "¥300–400 / 天",
    payMin: 300,
    period: "4–6 个月",
    days: "每周 5 天",
    cohort: "硕士及以上",
    score: 83,
    requirements: ["PyTorch", "CLIP", "Python"],
    source: "企业官方 API",
    updated: "1 小时前",
  },
  {
    id: "design-data-platform",
    title: "数据平台开发实习生",
    company: "云图数据",
    city: "深圳",
    remote: true,
    pay: "¥180–260 / 天",
    payMin: 180,
    period: "3 个月+",
    days: "每周 4 天",
    cohort: "本科及以上",
    score: 76,
    requirements: ["SQL", "Spark", "Airflow"],
    source: "公开展示页",
    updated: "2 小时前",
  },
  {
    id: "design-frontend",
    title: "前端工程实习生",
    company: "青禾产品",
    city: "广州",
    remote: false,
    pay: "¥150–220 / 天",
    payMin: 150,
    period: "3 个月+",
    days: "每周 5 天",
    cohort: "本科及以上",
    score: 71,
    requirements: ["TypeScript", "Vue", "Vite"],
    source: "校园合作",
    updated: "今天",
  },
  {
    id: "design-qa",
    title: "测试开发实习生",
    company: "明镜安全",
    city: "南京",
    remote: false,
    pay: "¥160–240 / 天",
    payMin: 160,
    period: "6 个月+",
    days: "每周 5 天",
    cohort: "本科及以上",
    score: 68,
    requirements: ["Python", "Playwright", "Linux"],
    source: "企业官方 API",
    updated: "昨天",
  },
];

const state = {
  scheme: "a",
  query: "",
  city: "",
  minPay: 0,
  salaryRange: 0,
  saved: new Set(),
};

function filteredJobs() {
  const query = state.query.trim().toLowerCase();
  return jobs.filter((job) => {
    const haystack = `${job.title} ${job.company} ${job.city} ${job.requirements.join(" ")}`.toLowerCase();
    const cityMatch = !state.city || job.city === state.city || (state.city === "远程" && job.remote);
    const salaryMatch = state.salaryRange === 0 || job.payMin >= state.salaryRange;
    return (!query || haystack.includes(query)) && cityMatch && salaryMatch;
  });
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function jobAction(job, compact = false) {
  const saved = state.saved.has(job.id);
  return `<button type="button" data-save-job="${job.id}" class="${saved ? "is-saved" : ""}">${saved ? "已收藏" : compact ? "☆" : "收藏"}</button>`;
}

function renderSchemeA(list) {
  return list.map((job) => `
    <article class="a-job">
      <div class="a-job-main">
        <div>
          <div class="job-company">${escapeHtml(job.company)} · ${escapeHtml(job.source)}</div>
          <h4 class="job-title">${escapeHtml(job.title)}</h4>
          <ul class="job-req">${job.requirements.map((tag) => `<li>${escapeHtml(tag)}</li>`).join("")}</ul>
        </div>
        <div class="job-facts">
          <strong>${escapeHtml(job.pay)}</strong>
          <span>${escapeHtml(job.city)}${job.remote ? " / 可远程" : ""}</span>
          <span class="job-meta">${escapeHtml(job.period)} · ${escapeHtml(job.days)}</span>
          <span class="job-meta">${escapeHtml(job.cohort)}</span>
        </div>
        <div class="job-actions">
          <button type="button">查看原岗位</button>
          ${jobAction(job)}
        </div>
      </div>
    </article>`).join("") || renderEmpty("没有符合当前条件的岗位");
}

function renderSchemeB(list) {
  return list.map((job) => `
    <article class="b-job">
      <div class="b-score">${job.score}</div>
      <div>
        <h4>${escapeHtml(job.title)}</h4>
        <p>${escapeHtml(job.company)} · ${escapeHtml(job.city)}${job.remote ? " / 可远程" : ""} · ${escapeHtml(job.pay)} · ${escapeHtml(job.period)}</p>
        <div class="b-job-facts">${job.requirements.map((tag) => `<span>${escapeHtml(tag)}</span>`).join("")}</div>
      </div>
      ${jobAction(job, true)}
    </article>`).join("") || renderEmpty("没有符合当前条件的岗位");
}

function renderSchemeC(list) {
  return list.map((job) => `
    <article class="c-job">
      <div>
        <h5 class="c-job-title">${escapeHtml(job.title)}</h5>
        <div class="c-job-sub">${escapeHtml(job.company)} · ${job.requirements.slice(0, 3).map(escapeHtml).join(" / ")}</div>
      </div>
      <div class="c-job-pay">${escapeHtml(job.pay)}<small>${escapeHtml(job.source)}</small></div>
      <div class="c-job-place">${escapeHtml(job.city)}${job.remote ? " / 可远程" : ""}<span>${escapeHtml(job.period)} · ${escapeHtml(job.updated)}</span></div>
      <button type="button" data-save-job="${job.id}">${state.saved.has(job.id) ? "已收藏" : "收藏"}</button>
    </article>`).join("") || renderEmpty("没有符合当前条件的岗位");
}

function renderEmpty(text) {
  return `<div class="render-empty" role="status">${escapeHtml(text)}</div>`;
}

function renderJobs() {
  const list = filteredJobs();
  document.querySelectorAll("[data-job-list]").forEach((mount) => {
    const scheme = mount.dataset.jobList;
    if (scheme === "a") mount.innerHTML = renderSchemeA(list);
    if (scheme === "b") mount.innerHTML = renderSchemeB(list);
    if (scheme === "c") mount.innerHTML = renderSchemeC(list);
  });
  const count = document.querySelector("[data-result-count]");
  if (count) count.textContent = String(list.length);
}

function setScheme(scheme) {
  state.scheme = scheme;
  document.querySelectorAll("[data-scheme-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.schemePanel !== scheme;
  });
  document.querySelectorAll("[data-scheme-target]").forEach((button) => {
    button.setAttribute("aria-selected", String(button.dataset.schemeTarget === scheme));
  });
  const url = new URL(window.location.href);
  url.searchParams.set("scheme", scheme);
  history.replaceState(null, "", url);
}

function resetFilters() {
  state.query = "";
  state.salaryRange = 0;
  document.querySelectorAll("[data-job-search]").forEach((input) => { input.value = ""; });
  document.querySelectorAll("[data-city-filter]").forEach((input) => { input.checked = false; });
  document.querySelectorAll("[data-salary-filter]").forEach((input) => {
    input.value = "0";
    input.nextElementSibling.textContent = "¥0";
  });
  renderJobs();
}

document.addEventListener("click", (event) => {
  const target = event.target;
  const schemeButton = target.closest("[data-scheme-target]");
  if (schemeButton) setScheme(schemeButton.dataset.schemeTarget);

  const saveButton = target.closest("[data-save-job]");
  if (saveButton) {
    const id = saveButton.dataset.saveJob;
    if (state.saved.has(id)) state.saved.delete(id);
    else state.saved.add(id);
    renderJobs();
  }

  if (target.closest("[data-reset-filters]")) resetFilters();

  const aiButton = target.closest("[data-ai-demo]");
  if (aiButton) {
    const panel = aiButton.closest("[data-scheme-panel]");
    panel?.querySelectorAll(".condition-chips, .c-chips").forEach((chips) => {
      chips.animate(
        [{ background: "rgba(104,170,154,.52)" }, { background: "transparent" }],
        { duration: 420, easing: "ease-out" },
      );
    });
    const feedback = document.createElement("p");
    feedback.className = "ai-feedback";
    feedback.textContent = "已按示例需求筛选：上海或远程、AI/后端、¥200+/天、3 个月以上。";
    const host = aiButton.closest(".ai-prompt, .c-ai-chat, .b-query");
    host?.querySelector(".ai-feedback")?.remove();
    host?.appendChild(feedback);
  }
});

document.addEventListener("input", (event) => {
  if (event.target.matches("[data-job-search]")) {
    state.query = event.target.value;
    document.querySelectorAll("[data-job-search]").forEach((input) => {
      if (input !== event.target) input.value = event.target.value;
    });
    renderJobs();
  }
  if (event.target.matches("[data-salary-filter]")) {
    state.salaryRange = Number(event.target.value);
    event.target.nextElementSibling.textContent = `¥${state.salaryRange}`;
    renderJobs();
  }
});

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-city-filter]")) {
    const checked = [...document.querySelectorAll("[data-city-filter]:checked")].at(-1);
    state.city = checked?.value || "";
    document.querySelectorAll("[data-city-filter]").forEach((input) => {
      if (input !== checked) input.checked = false;
    });
    renderJobs();
  }
});

const initial = new URL(window.location.href).searchParams.get("scheme");
setScheme(["a", "b", "c"].includes(initial) ? initial : "a");
renderJobs();
