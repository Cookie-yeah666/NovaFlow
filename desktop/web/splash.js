(() => {
  'use strict';

  const { invoke } = window.__TAURI__.core;
  const status = document.querySelector('#status');
  const errorBox = document.querySelector('#error');
  const retry = document.querySelector('#retry');
  const progress = document.querySelector('.progress');
  let polling = false;

  function showError(error) {
    polling = false;
    progress.hidden = true;
    status.textContent = '本地服务没有成功启动。';
    errorBox.textContent = [
      String(error || 'Desktop Runtime 启动失败。'),
      '日志：应用兼容数据目录中的 logs/runtime.log',
    ].join('\n');
    retry.classList.add('is-visible');
    retry.disabled = false;
    retry.textContent = '重启本地服务';
  }

  async function poll() {
    if (polling) return;
    polling = true;
    try {
      await invoke('desktop_session');
      status.textContent = '本地服务已就绪，正在打开工作空间…';
      polling = false;
      window.setTimeout(poll, 350);
      return;
    } catch {
      const startupError = await invoke('desktop_startup_error');
      if (startupError) {
        showError(startupError);
        return;
      }
      status.textContent = '正在初始化资料库与本地工作区…';
      polling = false;
      window.setTimeout(poll, 300);
    }
  }

  retry.addEventListener('click', async () => {
    retry.disabled = true;
    retry.textContent = '正在重启…';
    errorBox.textContent = '';
    status.textContent = '正在重新启动本地服务…';
    progress.hidden = false;
    try {
      await invoke('desktop_restart');
      polling = false;
      window.setTimeout(poll, 350);
    } catch (error) {
      showError(error);
    }
  });

  poll();
})();
