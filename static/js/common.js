'use strict';
window.Race = (() => {
  const animals = ['donkey', 'eagle', 'dove', 'lion', 'lamb', 'camel', 'deer', 'ant'];
  const poses = ['idle', 'turning', 'running', 'happy', 'sad', 'surprised', 'frozen'];
  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const title = str => str ? str.charAt(0).toUpperCase() + str.slice(1) : '';
  const asset = (animal, pose = 'idle') => `/static/assets/characters/${animals.includes(animal) ? animal : 'donkey'}/${animals.includes(animal) ? animal : 'donkey'}_${poses.includes(pose) ? pose : 'idle'}.webp`;
  const icon = kind => `/static/assets/powerups/icons/${kind}_icon.webp`;
  const portrait = (animal, pose = 'idle', cls = '') => `<img class="portrait ${cls}" src="${asset(animal, pose)}" alt="${esc(title(animal))}" draggable="false">`;
  let toastTimer, offset = 0;
  const toast = message => {
    $('toast').textContent = message; $('toast').hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4500);
  };
  const now = () => Date.now() / 1000 + offset;
  const sync = server => { offset = server - Date.now() / 1000; };
  const clock = seconds => { const n = Math.max(0, Math.ceil(seconds)); return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`; };
  const countdown = deadline => Math.max(0, Math.ceil((deadline || 0) - now()));
  const api = async (path, body, timeoutMs=20000) => {
    const options = body === undefined ? {} : { method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]')?.content || ''}, body: JSON.stringify(body) };
    const controller = new AbortController(), timeout = setTimeout(() => controller.abort(),timeoutMs);
    try {
      const response = await fetch(path, {...options, signal: controller.signal});
      let value;
      try { value = await response.json(); } catch { throw new Error(`Could not contact the laptop server (${response.status}).`); }
      if (!response.ok || value.ok === false) throw new Error(value.error || 'The request could not be completed.');
      return value;
    } catch(error) {
      if(error.name==='AbortError')throw new Error('The laptop server did not respond. Check the server and retry.');
      throw error;
    } finally {clearTimeout(timeout);}
  };
  const emit = (socket, event, data = {}) => new Promise((resolve, reject) => {
    if (!socket.connected) return reject(new Error('Reconnecting. Please wait for the connection to return.'));
    socket.timeout(8000).emit(event, data, (err, result) => {
      if (err) return reject(new Error('The server did not confirm this action. Check your connection.'));
      if (!result?.ok) return reject(new Error(result?.error || 'The action could not be completed.'));
      resolve(result);
    });
  });
  const fullscreen = async () => {
    try {
      if(document.querySelector('meta[name="desktop-mode"]')?.content==='true')return await api('/api/desktop/fullscreen',{});
      if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen();
    }
    catch { toast('Use your browser fullscreen control (F11 on Windows).'); }
  };
  const bindConnection = socket => {
    socket.on('connect', () => {
      $('connection-banner').hidden = true;
      const start = Date.now() / 1000;
      socket.emit('sync_time', {}, result => { if (result) offset = result.server_time - (start + Date.now() / 1000) / 2; });
    });
    socket.on('disconnect', () => { $('connection-banner').hidden = false; });
    socket.on('connect_error', () => { $('connection-banner').hidden = false; });
  };
  const preload = url => new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = async () => { try { if (image.decode) await image.decode(); resolve(image); } catch { reject(new Error(`Could not decode ${url.split('/').pop()}`)); } };
    image.onerror = () => reject(new Error(`Could not load ${url.split('/').pop()}. Check the local artwork files.`));
    image.src = url;
  });
  const audio = {play: (...args) => window.RaceAudio?.play(...args), stop: () => window.RaceAudio?.stop()};
  return {animals, poses, $, esc, title, asset, icon, portrait, toast, now, sync, clock, countdown, api, emit, fullscreen, bindConnection, preload, audio};
})();
