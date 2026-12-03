(() => {
  'use strict';

  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const nav = document.querySelector('#site-nav');
  const navToggle = document.querySelector('.nav-toggle');
  const revealItems = [...document.querySelectorAll('.reveal')];
  const toast = document.querySelector('#portal-toast');
  const stageSlides = [...document.querySelectorAll('[data-stage-slide]')];
  const stageTabs = [...document.querySelectorAll('[data-stage-target]')];
  const stageAddress = document.querySelector('[data-stage-address]');
  const downloadSplit = document.querySelector('[data-download-split]');
  const downloadToggle = document.querySelector('[data-download-toggle]');
  const downloadMenu = document.querySelector('[data-download-menu]');
  const stageAddresses = {
    today: '工作台 / 今天',
    agent: 'AI 对话 / Coding Agent',
    literature: '文献研究 / 检索与阅读',
    growth: '成长档案 / 记录与成果',
  };

  function updateNavigation() {
    nav?.classList.toggle('is-scrolled', window.scrollY > 120);
  }

  function closeMobileMenu() {
    nav?.classList.remove('is-open');
    navToggle?.setAttribute('aria-expanded', 'false');
  }

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('is-visible');
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(
      () => toast.classList.remove('is-visible'),
      2600,
    );
  }

  function setDownloadMenu(open) {
    if (!downloadToggle || !downloadMenu) return;
    downloadMenu.hidden = !open;
    downloadToggle.setAttribute('aria-expanded', String(open));
    downloadSplit?.classList.toggle('is-open', open);
  }

  function activateStage(name, focus = false) {
    stageTabs.forEach((button) => {
      const active = button.dataset.stageTarget === name;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
      if (active && focus) button.focus();
    });
    stageSlides.forEach((slide) => {
      slide.classList.toggle('is-active', slide.dataset.stageSlide === name);
    });
    if (stageAddress) stageAddress.textContent = stageAddresses[name] || 'NovaFlow';
  }

  function activatePlatform(name, focus = false) {
    const switcher = document.querySelector('[data-platform-switcher]');
    if (!switcher) return;
    switcher.querySelectorAll('[data-platform-target]').forEach((button) => {
      const active = button.dataset.platformTarget === name;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
      if (active && focus) button.focus();
    });
    switcher.querySelectorAll('[data-platform-panel]').forEach((panel) => {
      const active = panel.dataset.platformPanel === name;
      panel.hidden = !active;
      if (active && !prefersReducedMotion.matches) {
        panel.animate(
          [
            { opacity: 0, transform: 'translateY(8px)' },
            { opacity: 1, transform: 'translateY(0)' },
          ],
          {
            duration: 220,
            easing: 'cubic-bezier(0.23, 1, 0.32, 1)',
          },
        );
      }
    });
  }

  function activatePlatformGallery(name, focus = false) {
    const button = document.querySelector(
      `[data-platform-gallery-target="${name}"]`,
    );
    const gallery = button?.closest('[data-platform-gallery]');
    if (!button || !gallery) return;
    gallery.querySelectorAll('[data-platform-gallery-target]').forEach((item) => {
      const active = item === button;
      item.classList.toggle('is-active', active);
      item.setAttribute('aria-selected', String(active));
      item.tabIndex = active ? 0 : -1;
      if (active && focus) item.focus();
    });
    gallery.querySelectorAll('[data-platform-slide]').forEach((slide) => {
      slide.classList.toggle('is-active', slide.dataset.platformSlide === name);
    });
  }

  function setupLearningStack() {
    const stack = document.querySelector('[data-learning-stack]');
    if (!stack) return;
    const main = stack.querySelector('.app-shot-main');
    const float = stack.querySelector('.app-shot-float');
    if (!main || !float) return;
    const canHover = window.matchMedia('(hover: hover) and (pointer: fine)');

    function setFront(target) {
      stack.dataset.front = target;
    }

    stack.addEventListener('pointermove', (event) => {
      if (!canHover.matches) return;
      const candidates = [
        { name: 'main', element: main },
        { name: 'float', element: float },
      ]
        .map((item) => {
          const rect = item.element.getBoundingClientRect();
          const inside = (
            event.clientX >= rect.left
            && event.clientX <= rect.right
            && event.clientY >= rect.top
            && event.clientY <= rect.bottom
          );
          if (!inside) return null;
          const dx = event.clientX - (rect.left + rect.width / 2);
          const dy = event.clientY - (rect.top + rect.height / 2);
          return { ...item, distance: dx * dx + dy * dy };
        })
        .filter(Boolean)
        .sort((left, right) => left.distance - right.distance);
      if (candidates[0]) setFront(candidates[0].name);
    });

    stack.addEventListener('pointerleave', () => setFront('float'));
  }

  function bindTabKeyboard(buttons, activate) {
    buttons.forEach((button, index) => {
      button.addEventListener('keydown', (event) => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === 'ArrowLeft') next = (index - 1 + buttons.length) % buttons.length;
        if (event.key === 'ArrowRight') next = (index + 1) % buttons.length;
        if (event.key === 'Home') next = 0;
        if (event.key === 'End') next = buttons.length - 1;
        activate(
          buttons[next].dataset.stageTarget
            || buttons[next].dataset.platformTarget
            || buttons[next].dataset.platformGalleryTarget,
          true,
        );
      });
    });
  }

  navToggle?.addEventListener('click', () => {
    const open = nav.classList.toggle('is-open');
    navToggle.setAttribute('aria-expanded', String(open));
  });

  document.querySelectorAll('.mobile-menu a').forEach((link) => {
    link.addEventListener('click', closeMobileMenu);
  });

  document.querySelectorAll('[data-coming-soon]').forEach((button) => {
    button.addEventListener('click', () => {
      showToast(
        button.dataset.comingSoon
        || '这个入口正在准备中，不会提交任何内容。',
      );
    });
  });

  downloadToggle?.addEventListener('click', () => {
    setDownloadMenu(downloadToggle.getAttribute('aria-expanded') !== 'true');
  });

  document.addEventListener('pointerdown', (event) => {
    if (!downloadSplit?.contains(event.target)) setDownloadMenu(false);
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    setDownloadMenu(false);
    if (downloadToggle?.getAttribute('aria-expanded') === 'false') return;
  });

  document.querySelectorAll('a[href^="#"]').forEach((link) => {
    link.addEventListener('click', (event) => {
      const hash = link.getAttribute('href');
      if (!hash || hash === '#') return;
      const target = document.querySelector(hash);
      if (!target) return;
      event.preventDefault();
      closeMobileMenu();
      const gsap = window.gsap;
      const canAnimate = (
        gsap
        && window.ScrollToPlugin
        && !prefersReducedMotion.matches
      );
      if (canAnimate) {
        gsap.registerPlugin(window.ScrollToPlugin);
        const current = window.scrollY;
        const targetY = target.getBoundingClientRect().top + current - 86;
        const distance = Math.abs(targetY - current);
        gsap.to(window, {
          scrollTo: targetY,
          duration: Math.min(.72, Math.max(.38, distance / 9000)),
          ease: 'power2.inOut',
          overwrite: 'auto',
        });
      } else {
        target.scrollIntoView({ block: 'start', behavior: 'auto' });
      }
      history.pushState(null, '', hash);
    });
  });

  stageTabs.forEach((button) => {
    button.addEventListener('click', () => activateStage(button.dataset.stageTarget));
  });
  bindTabKeyboard(stageTabs, activateStage);

  const platformTabs = [...document.querySelectorAll('[data-platform-target]')];
  platformTabs.forEach((button) => {
    button.addEventListener('click', () => activatePlatform(button.dataset.platformTarget));
  });
  bindTabKeyboard(platformTabs, activatePlatform);

  const galleryTabs = [...document.querySelectorAll('[data-platform-gallery-target]')];
  galleryTabs.forEach((button) => {
    button.addEventListener('click', () => {
      activatePlatformGallery(button.dataset.platformGalleryTarget);
    });
  });
  document.querySelectorAll('[data-platform-gallery]').forEach((gallery) => {
    bindTabKeyboard(
      [...gallery.querySelectorAll('[data-platform-gallery-target]')],
      activatePlatformGallery,
    );
  });

  setupLearningStack();

  window.addEventListener('scroll', updateNavigation, { passive: true });
  updateNavigation();

  if (prefersReducedMotion.matches || !('IntersectionObserver' in window)) {
    revealItems.forEach((item) => item.classList.add('is-visible'));
  } else {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        });
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.1 },
    );
    revealItems.forEach((item) => observer.observe(item));
  }

  const navLinks = [...document.querySelectorAll('[data-nav-section]')];
  const sections = navLinks
    .map((link) => document.getElementById(link.dataset.navSection))
    .filter(Boolean);
  let sectionFrame = 0;

  function updateCurrentSection() {
    sectionFrame = 0;
    if (!sections.length) return;
    const probe = window.scrollY + (nav?.offsetHeight || 68) + 72;
    let current = sections[0].id;
    sections.forEach((section) => {
      if (section.offsetTop <= probe) current = section.id;
    });
    navLinks.forEach((link) => {
      link.classList.toggle('is-current', link.dataset.navSection === current);
    });
  }

  function requestSectionUpdate() {
    if (sectionFrame) return;
    sectionFrame = window.requestAnimationFrame(updateCurrentSection);
  }

  window.addEventListener('scroll', requestSectionUpdate, { passive: true });
  window.addEventListener('resize', requestSectionUpdate, { passive: true });
  updateCurrentSection();

})();

