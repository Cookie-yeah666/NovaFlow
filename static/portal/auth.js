(() => {
  'use strict';

  const auth = window.StudyForgeAuth;
  const mode = document.body.dataset.mode || 'login';
  const loginForm = document.querySelector('#cloud-login-form');
  const registerForm = document.querySelector('#cloud-register-form');
  const message = document.querySelector('#auth-message');
  const loading = document.querySelector('#auth-loading');
  const next = auth.safeNext(new URLSearchParams(window.location.search).get('next'));
  let cooldownTimer = 0;
  let inviteRegistrationEnabled = false;

  function showMessage(text, kind = 'error') {
    if (!message) return;
    message.textContent = text;
    message.className = `auth-message is-visible${kind === 'info' ? ' is-info' : kind === 'blocked' ? ' is-blocked' : ''}`;
  }

  function clearMessage() {
    if (!message) return;
    message.textContent = '';
    message.className = 'auth-message';
  }

  function setBusy(form, busy, label = '请稍候') {
    const button = form?.querySelector('[type="submit"]');
    if (!button) return;
    button.disabled = busy;
    const text = button.querySelector('span');
    if (text) {
      if (!text.dataset.label) text.dataset.label = text.textContent;
      text.textContent = busy ? label : text.dataset.label;
    }
  }

  function switchLoginMode(target) {
    const passwordPanel = document.querySelector('[data-login-panel="password"]');
    const codePanel = document.querySelector('[data-login-panel="code"]');
    if (!passwordPanel || !codePanel) return;
    passwordPanel.hidden = target !== 'password';
    codePanel.hidden = target !== 'code';
    document.querySelectorAll('[data-login-mode]').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.loginMode === target);
    });
    clearMessage();
  }

  function startCooldown(button, seconds = 60) {
    window.clearInterval(cooldownTimer);
    let remaining = seconds;
    button.disabled = true;
    button.textContent = `${remaining}s 后重试`;
    cooldownTimer = window.setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        window.clearInterval(cooldownTimer);
        button.disabled = false;
        button.textContent = '重新发送';
      } else {
        button.textContent = `${remaining}s 后重试`;
      }
    }, 1000);
  }

  async function sendLoginCode() {
    const button = document.querySelector('#send-login-code');
    const email = document.querySelector('#login-code-email')?.value.trim() || '';
    if (!email || !email.includes('@')) {
      showMessage('请输入邮箱地址。');
      return;
    }
    button.disabled = true;
    button.textContent = '正在发送';
    clearMessage();
    try {
      await auth.request('/api/v1/auth/verification/send', {
        method: 'POST',
        body: JSON.stringify({ purpose: 'login', channel: 'email', identifier: email }),
      });
      showMessage('验证码已发送，请检查邮箱。', 'info');
      startCooldown(button);
    } catch (error) {
      button.disabled = false;
      button.textContent = '发送验证码';
      showMessage(
        error.code === 'email_delivery_not_configured'
          ? '当前部署尚未配置真实邮箱验证服务，暂不能使用验证码登录。'
          : error.message || '验证码发送失败，请稍后再试。',
        error.code === 'email_delivery_not_configured' ? 'blocked' : 'error',
      );
    }
  }

  function friendlyError(error) {
    const mapping = {
      invalid_credentials: '账号或密码不正确。',
      account_locked: '登录尝试过多，请稍后再试。',
      account_not_active: '该账号当前不可登录。',
      verification_code_invalid: '验证码不正确。',
      verification_code_expired: '验证码已过期，请重新获取。',
      verification_attempts_exceeded: '验证码尝试次数过多，请重新获取。',
      identity_already_registered: '该邮箱已经注册，请直接登录。',
      username_taken: '这个用户名已被使用。',
      invite_code_malformed: '邀请码格式不正确，请检查后重新输入。',
      invite_code_invalid: '邀请码无效，请确认是否输入正确。',
      invite_code_used: '这个邀请码已经被使用。',
      invite_code_disabled: '这个邀请码已停用。',
      invite_registration_disabled: '邀请码注册暂未开放。',
      invite_rate_limited: '尝试次数过多，请稍后再试。',
      password_policy_failed: '密码长度必须为 8 至 256 个字符。',
      csrf_invalid: '安全校验失效，请刷新页面后重试。',
      cloud_session_invalid: '登录状态已失效，请重新登录。',
    };
    return mapping[error.code] || error.message || '请求失败，请稍后再试。';
  }

  function validateRegisterForm() {
    const email = document.querySelector('#register-email')?.value.trim() || '';
    const password = document.querySelector('#register-password')?.value || '';
    const confirm = document.querySelector('#register-password-confirm')?.value || '';
    const inviteCode = document.querySelector('#register-invite-code')?.value.trim().toUpperCase() || '';
    const accepted = document.querySelector('#register-terms')?.checked;
    if (!inviteRegistrationEnabled) return '当前没有可用的内测邀请名额，请联系管理员。';
    if (!/^SF-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$/.test(inviteCode)) {
      return '请输入格式正确的邀请码，例如 SF-ABCD-2345。';
    }
    if (!email || !email.includes('@')) return '请输入有效邮箱。';
    if (!document.querySelector('#register-display-name')?.value.trim()) return '请输入显示名称。';
    if (password.length < 8) return '密码至少需要 8 个字符。';
    if (password !== confirm) return '两次输入的密码不一致。';
    if (!accepted) return '请先确认服务条款与隐私说明。';
    return '';
  }

  loginForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    clearMessage();
    const identifier = document.querySelector('#login-identifier')?.value.trim() || '';
    const password = document.querySelector('#login-password')?.value || '';
    if (!identifier || !password) {
      showMessage('请输入账号和密码。');
      return;
    }
    setBusy(loginForm, true, '正在登录');
    try {
      if (auth.state.enabled) {
        await auth.request('/api/v1/auth/login/password', {
          method: 'POST',
          body: JSON.stringify({
            identifier,
            password,
            device_name: 'Web browser',
            platform: 'web',
          }),
        });
      } else {
        await auth.request('/api/v1/experience/login', {
          method: 'POST',
          body: JSON.stringify({
            student_id: identifier,
            password,
          }),
        });
      }
      window.location.replace(next);
    } catch (error) {
      showMessage(friendlyError(error));
      setBusy(loginForm, false);
    }
  });

  document.querySelector('#login-code-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    clearMessage();
    const email = document.querySelector('#login-code-email')?.value.trim() || '';
    const code = document.querySelector('#login-code')?.value.trim() || '';
    if (!email || !/^\d{6}$/.test(code)) {
      showMessage('请输入邮箱和 6 位验证码。');
      return;
    }
    const form = event.currentTarget;
    setBusy(form, true, '正在登录');
    try {
      await auth.request('/api/v1/auth/login/code', {
        method: 'POST',
        body: JSON.stringify({
          channel: 'email',
          identifier: email,
          code,
          device_name: 'Web browser',
          platform: 'web',
        }),
      });
      window.location.replace(next);
    } catch (error) {
      showMessage(friendlyError(error));
      setBusy(form, false);
    }
  });

  registerForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    clearMessage();
    const validation = validateRegisterForm();
    if (validation) {
      showMessage(validation);
      return;
    }
    const form = event.currentTarget;
    setBusy(form, true, '正在创建账号');
    try {
      await auth.request('/api/v1/auth/register/invite', {
        method: 'POST',
        body: JSON.stringify({
          invite_code: document.querySelector('#register-invite-code').value.trim().toUpperCase(),
          email: document.querySelector('#register-email').value.trim(),
          password: document.querySelector('#register-password').value,
          display_name: document.querySelector('#register-display-name').value.trim(),
          username: document.querySelector('#register-username').value.trim() || null,
          school_code: document.querySelector('#register-school-code').value.trim(),
          student_id: document.querySelector('#register-student-id').value.trim() || null,
          device_name: 'Web browser',
          platform: 'web',
        }),
      });
      window.location.replace(next);
    } catch (error) {
      showMessage(friendlyError(error));
      setBusy(form, false);
    }
  });

  document.querySelectorAll('[data-password-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = document.querySelector(button.dataset.passwordToggle);
      if (!input) return;
      const visible = input.type === 'text';
      input.type = visible ? 'password' : 'text';
      button.textContent = visible ? '显示' : '隐藏';
    });
  });

  document.querySelectorAll('[data-login-mode]').forEach((button) => {
    button.addEventListener('click', () => switchLoginMode(button.dataset.loginMode));
  });
  document.querySelector('#send-login-code')?.addEventListener('click', sendLoginCode);

  auth.ready.then(async (authState) => {
    loading?.classList.add('is-hidden');
    const codeTabs = document.querySelectorAll('[data-code-enabled]');
    codeTabs.forEach((item) => {
      item.hidden = !authState.capabilities?.code_login?.email;
    });
    if (!authState.enabled) {
      inviteRegistrationEnabled = false;
      showMessage('当前为内测体验登录，可直接使用下方演示账号。', 'info');
      if (mode === 'register') {
        const submit = registerForm?.querySelector('[type="submit"]');
        if (submit) submit.disabled = true;
        const invite = document.querySelector('#register-invite-code');
        if (invite) invite.disabled = true;
        showMessage('当前部署暂未开放在线注册，请使用评委演示账号。', 'blocked');
      }
      return;
    }
    if (authState.user) {
      window.location.replace(next);
      return;
    }
    inviteRegistrationEnabled = Boolean(authState.capabilities?.registration?.invite);
    if (mode === 'register' && !inviteRegistrationEnabled) {
      const submit = registerForm?.querySelector('[type="submit"]');
      if (submit) {
        submit.disabled = true;
        const label = submit.querySelector('span');
        if (label) label.textContent = '暂无可用邀请名额';
      }
      const invite = document.querySelector('#register-invite-code');
      if (invite) invite.disabled = true;
      showMessage('当前没有可用的内测邀请名额，或邀请码注册暂未开放。请联系管理员。', 'blocked');
    }
  }).catch((error) => {
    loading?.classList.add('is-hidden');
    showMessage(error.message || '无法读取账号服务状态。');
  });
})();
