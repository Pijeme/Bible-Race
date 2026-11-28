'use strict';
// All game audio is local. Snapshot transitions schedule shared effects once;
// personal actions stay on their controller until the server resolves attacks.
window.RaceAudio = (() => {
  const role = document.body.classList.contains('host-body') ? 'host' : 'mobile';
  const defaults = {music: .25, effects: .55, master: 1, muted: false, ticking: true};
  let settings = {...defaults};
  try { settings = {...defaults, ...JSON.parse(localStorage.getItem(`race-audio-${role}`) || '{}')}; } catch {}
  for (const key of ['music','effects','master']) {
    if (typeof settings[key] !== 'number' || !Number.isFinite(settings[key])) settings[key] = defaults[key];
    settings[key] = Math.max(0, Math.min(1, settings[key]));
  }
  let manifest = null, context = null, musicGain = null, musicSource = null;
  let unlocked = false, hasGesture = false, activation = null, audioMessage = '', lobbyTest = false;
  let desired = 'menu', musicMode = null, musicIndex = 0, scene = 'home';
  let snapshot = null, tickKey = '', hovered = null;
  const music = new Audio();
  music.preload = 'auto'; music.id = 'race-music'; music.hidden = true;
  if (role === 'host') document.body.append(music);
  const files = new Map(), buffers = new Map(), active = new Set(), scheduled = new Set(), seen = new Set();
  const countdownSounds = new Set(['timer_tick','timer_urgent','start_countdown','powerup_countdown']);
  const log = []; // Bounded diagnostics, also useful for local offline QA.
  const allowed = effect => effect && (effect.audience === 'both' || effect.audience === role);
  const remember = key => {
    if (!key) return true;
    if (seen.has(key)) return false;
    seen.add(key);
    if (seen.size > 600) seen.delete(seen.values().next().value);
    return true;
  };
  function ensureContext() {
    if (context && context.state !== 'closed') return context;
    try {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (!AudioContext) return null;
      context = new AudioContext();
      // Phones only need buffer effects. Do not attach an empty media element
      // or create their audio device during preload, outside a user gesture.
      if (role === 'host') {
        musicGain = context.createGain();
        musicGain.connect(context.destination);
        musicSource = context.createMediaElementSource(music);
        musicSource.connect(musicGain);
      }
      context.onstatechange = () => {
        unlocked = hasGesture && context.state === 'running';
        updateControls();
      };
    } catch { context = null; musicGain = null; }
    return context;
  }
  function mix() {
    const ducked = [...active].some(item => item.priority >= 3);
    for (const item of active) item.gain.gain.value = Math.min(1, settings.master * settings.effects * item.volume / .55);
    const volume = settings.muted || document.hidden ? 0 : settings.master * settings.music * (ducked ? .35 : 1);
    if (context && musicGain) {
      music.volume = 1;
      const gain = musicGain.gain, now = context.currentTime;
      gain.cancelScheduledValues(now); gain.setValueAtTime(gain.value, now);
      gain.linearRampToValueAtTime(volume, now + .2);
    } else music.volume = volume;
  }
  async function file(name) {
    const effect = manifest?.effects[name];
    if (!allowed(effect)) return null;
    if (!files.has(effect.url)) {
      const pending = fetch(effect.url).then(response => {
        if (!response.ok) throw new Error('Missing local audio');
        return response.arrayBuffer();
      });
      files.set(effect.url, pending);
      pending.catch(() => { if (files.get(effect.url) === pending) files.delete(effect.url); });
    }
    return files.get(effect.url);
  }
  async function buffer(name) {
    const effect = manifest?.effects[name], ctx = context;
    if (!allowed(effect) || !ctx || ctx.state === 'closed') return null;
    if (!buffers.has(effect.url)) {
      const pending = file(name).then(data => ctx.decodeAudioData(data.slice(0)));
      buffers.set(effect.url, pending);
      pending.catch(() => { if (buffers.get(effect.url) === pending) buffers.delete(effect.url); });
    }
    return buffers.get(effect.url);
  }
  const ready = fetch('/static/assets/audio/manifest.json', {cache: 'no-cache'})
    .then(response => response.ok ? response.json() : null)
    .then(value => {
      if (!value?.effects || !value?.music?.menu?.url || !value?.music?.race_1?.url ||
          !value?.music?.race_2?.url || !value?.music?.race_3?.url) return false;
      manifest = value;
      if (role === 'host') setMusic();
      else { music.src = manifest.music.menu.url; music.loop = false; }
      return true;
    })
    .catch(() => false);
  async function preload() {
    if (!await ready) return;
    // Fetching files is safe before interaction; mobile audio construction and
    // decoding follow the first real tap, including taps on Join and Ready.
    if (role === 'host') ensureContext();
    await Promise.allSettled(Object.keys(manifest.effects).filter(name => allowed(manifest.effects[name]))
      .map(name => role === 'host' ? buffer(name) : file(name)));
  }
  function setMusic() {
    if (role !== 'host' || !manifest) return;
    const mode = desired;
    if (musicMode !== mode) {
      musicMode = mode; musicIndex = 0;
      music.src = manifest.music[mode === 'race' ? 'race_1' : 'menu'].url;
      music.loop = mode === 'menu';
    }
    mix();
    if (unlocked && !settings.muted && !document.hidden && scene !== 'exit') music.play().catch(() => { unlocked = false; updateControls(); });
    else music.pause();
  }
  music.addEventListener('ended', () => {
    if (role === 'mobile') { lobbyTest = false; updateControls(); return; }
    if (musicMode !== 'race') return;
    musicIndex = (musicIndex + 1) % 3;
    music.src = manifest.music[`race_${musicIndex + 1}`].url;
    mix();
    if (!settings.muted && unlocked && !document.hidden) music.play().catch(() => { unlocked = false; updateControls(); });
  });
  music.addEventListener('error', () => {
    if (role === 'mobile' && lobbyTest) {
      lobbyTest = false; audioMessage = 'Music could not load. Check the laptop connection, then try again.';
    }
    updateControls();
  });
  function unlock() {
    hasGesture = true;
    // Supported iOS browsers can use the media playback session for effects,
    // rather than silently assigning Web Audio to the ambient category.
    try { if (role === 'mobile' && navigator.audioSession) navigator.audioSession.type = 'playback'; } catch {}
    const ctx = ensureContext();
    if (!ctx) {
      unlocked = false; audioMessage = 'Sound effects are unavailable in this browser. Try Safari or Chrome.';
      updateControls(); return Promise.resolve(false);
    }
    // Both resume and the one-frame warm-up run inside the trusted gesture.
    // Resume interrupted contexts too (for example after locking an iPhone).
    try {
      const resumed = ctx.state === 'running' ? Promise.resolve() : ctx.resume();
      const warmup = ctx.createBufferSource();
      warmup.buffer = ctx.createBuffer(1, 1, ctx.sampleRate);
      warmup.connect(ctx.destination); warmup.onended = () => warmup.disconnect(); warmup.start();
      activation = Promise.resolve(resumed).then(() => {
        unlocked = ctx === context && ctx.state === 'running';
        audioMessage = unlocked ? '' : 'Tap Enable sound to resume audio.';
        if (unlocked) setMusic();
        updateControls(); return unlocked;
      }).catch(() => {
        unlocked = false; audioMessage = 'Audio is blocked. Tap Enable sound, then try the music check.';
        updateControls(); return false;
      });
      unlocked = ctx.state === 'running';
    } catch {
      unlocked = false; activation = Promise.resolve(false);
      audioMessage = 'Audio could not start. Tap Enable sound to retry.';
    }
    setMusic(); updateControls();
    return activation;
  }
  function stopLobbyTest() {
    if (role !== 'mobile') return;
    music.pause(); lobbyTest = false; updateControls();
  }
  function testLaptopMusic() {
    if (role !== 'mobile' || snapshot?.room?.status !== 'lobby') return;
    if (lobbyTest) { stopLobbyTest(); return; }
    if (!manifest) { audioMessage = 'Music is still loading. Try again in a moment.'; updateControls(); return; }
    settings.muted = false; saveSettings();
    unlock();
    music.currentTime = 0; lobbyTest = true; mix(); updateControls();
    // Native media playback is also started in this same button gesture, so
    // this check does not depend on the effects engine having resumed yet.
    music.play().catch(() => {
      lobbyTest = false; audioMessage = 'Playback was blocked. Tap Play laptop music again and check your phone media volume.';
      updateControls();
    });
  }
  function stopEffects() {
    for (const timer of scheduled) clearTimeout(timer);
    scheduled.clear();
    for (const item of [...active]) {
      try { item.source.stop(); } catch {}
      active.delete(item);
    }
    mix();
  }
  async function play(name, options = {}) {
    options = {scope: scope(), ...options};
    const effect = manifest?.effects[name];
    if (!allowed(effect) || (!unlocked && !activation) || settings.muted || document.hidden) return false;
    if (!settings.ticking && countdownSounds.has(name)) return false;
    if (options.scope && options.scope !== scope()) return false;
    if (options.deadline && Race.now() >= options.deadline) return false;
    if (options.key && seen.has(options.key)) return false;
    try {
      if (activation) await activation;
      const decoded = await buffer(name);
      if (!decoded || !unlocked || settings.muted || document.hidden || context.state !== 'running') return false;
      if (options.scope && options.scope !== scope()) return false;
      if (options.deadline && Race.now() >= options.deadline) return false;
      const priority = effect.priority;
      if ([...active].some(item => item.name === name)) return false;
      if (priority === 1 && [...active].some(item => item.priority > 1)) return false;
      if (active.size >= 3) {
        const lowest = [...active].sort((a,b) => a.priority - b.priority)[0];
        if (lowest.priority >= priority) return false;
        lowest.source.stop(); active.delete(lowest);
      }
      if (!remember(options.key)) return false;
      const source = context.createBufferSource(), gain = context.createGain();
      source.buffer = decoded; source.loop = Boolean(options.loop);
      gain.gain.value = Math.min(1, settings.master * settings.effects * (effect.volume / .55));
      source.connect(gain); gain.connect(context.destination);
      const item = {name, priority, source, gain, volume: effect.volume}; active.add(item); mix();
      source.onended = () => { active.delete(item); source.disconnect(); gain.disconnect(); mix(); };
      source.start();
      if (options.deadline) source.stop(context.currentTime + Math.max(0, options.deadline - Race.now()));
      log.push({name, at: Race.now(), role}); if (log.length > 100) log.shift();
      return true;
    } catch {
      audioMessage = 'A sound could not load. Check the laptop connection and try the waiting-room music check.';
      updateControls(); return false;
    } // Audio failure never interrupts the race.
  }
  function later(name, seconds, options = {}) {
    const current = scope();
    const timer = setTimeout(() => { scheduled.delete(timer); play(name, {...options, scope: current}); }, Math.max(0, seconds * 1000));
    scheduled.add(timer);
  }
  const scope = () => {
    const room = snapshot?.room, match = room?.match;
    return `${room?.id}:${room?.status}:${match?.id}:${match?.round_id}:${match?.phase}`;
  };
  function setScene(name) {
    const previous = scene; scene = name;
    const playing = snapshot?.room?.status === 'playing';
    desired = playing ? 'race' : 'menu';
    setMusic();
    if (previous !== name && !['home','game','lobby','results'].includes(name)) play('menu_open');
    else if (previous !== name && ['settings','tutorial'].includes(previous)) play('menu_close');
    if (name === 'exit') { stopEffects(); music.pause(); }
  }
  function attacks(room, me, key) {
    const m = room.match, speed = m.animation_speed || 1;
    const effects = (m.effects || []).filter(effect => role === 'host' || effect.source === me?.id || effect.target === me?.id);
    const kinds = new Set(effects.filter(effect => effect.type !== 'shield').map(effect => effect.type));
    for (const kind of kinds) play(`${kind}_launch`, {key: key + kind});
    // The host projectile's flight is 500 ms / animation speed.
    const impact = .5 / speed;
    const relevant = effects.filter(effect => effect.type !== 'shield');
    if (relevant.some(effect => effect.blocked)) later('shield_block', impact);
    if (effects.some(effect => effect.type === 'shield')) play('shield_activate', {key: key + 'shield'});
    if (relevant.some(effect => effect.type === 'freeze' && !effect.blocked)) {
      later('freeze_impact', impact); later('freeze_forming', impact + .15 / speed);
    }
    if (relevant.some(effect => effect.type === 'backward' && !effect.blocked)) {
      later('backward_impact', impact); later('backward_slide', .8 / speed);
    }
  }
  function update(next, reconnect = false) {
    const old = snapshot, oldScope = scope();
    snapshot = next;
    const room = next.room, m = room?.match, me = next.me;
    if (role === 'mobile' && room?.status !== 'lobby') stopLobbyTest();
    if (scope() !== oldScope) { stopEffects(); tickKey = ''; }
    desired = room?.status === 'playing' ? 'race' : 'menu'; setMusic();
    if (!old || reconnect || old.initializing || room?.id !== old.room?.id) return;
    if (room?.status === 'lobby' && old.room?.status === 'lobby') {
      if (role === 'host') {
        if (room.players.some(p => !old.room.players.some(q => q.id === p.id))) play('player_joined');
        if (old.room.players.some(p => !room.players.some(q => q.id === p.id))) play('player_left');
        const allReady = players => players.length >= 2 && players.every(p => p.ready && p.connected);
        if (allReady(room.players) && !allReady(old.room.players)) play('all_players_ready');
      }
      const lastChat = room.chat?.at(-1);
      if (lastChat && lastChat.id !== old.room.chat?.at(-1)?.id && lastChat.nickname !== me?.nickname) play('chat_message', {key: lastChat.id});
    }
    if (!m || scope() === oldScope) return;
    const key = scope();
    if (room.status === 'finished') {
      if (role === 'host') { play('victory', {key}); later('crowd_cheering', .35); later('trophy_appear', .8); }
      else if (me) play(m.winners.includes(me.id) ? 'correct_answer' : 'defeat', {key});
      return;
    }
    if (room.status !== 'playing') return;
    if (m.phase === 'powerups') {
      if (role === 'host') {
        if (m.round_number === 1 && old.room.status === 'lobby') {
          play('game_start', {key}); later('enter_pastures', 1);
        }
        else play('powerup_window_open', {key});
      }
      later(m.round_number === 1 ? 'start_countdown' : 'powerup_countdown', m.round_number === 1 ? 2 : .25,
        {loop: true, deadline: Math.min(m.phase_deadline, m.deadline)});
      const priorPlayers = role === 'host' ? old.room.players : old.me ? [old.me] : [];
      if (priorPlayers.some(p => p.frozen)) play('freeze_release', {key: key + 'thaw'});
      if (priorPlayers.some(p => p.shield)) play('shield_expire', {key: key + 'shield'});
    } else if (m.phase === 'effects') {
      if (role === 'host') play('powerup_window_closed', {key});
      attacks(room, me, key);
    } else if (m.phase === 'question') {
      if (m.round_number === 1) play('race_go', {key});
      else play('question_appear', {key});
    } else if (m.phase === 'reveal') {
      play('time_up', {key: key + 'timeup'});
      if (role === 'host') {
        play('comic_panel_appear', {key});
        const correct = m.results?.some(result => result.status === 'correct');
        const wrong = m.results?.some(result => result.status === 'wrong');
        later(correct ? 'correct_celebration' : wrong ? 'wrong_celebration' : 'comic_answer_reveal', .15);
      } else {
        const result = m.results?.find(result => result.player_id === me?.id);
        if (['correct','wrong'].includes(result?.status)) play(result.status === 'correct' ? 'correct_answer' : 'wrong_answer', {key});
      }
    } else if (m.phase === 'movement' && role === 'host') {
      const forward = m.results?.some(result => result.to > result.after_attack);
      const backward = m.results?.some(result => result.to < result.after_attack);
      play('comic_panel_transition', {key});
      if (forward) { later('character_turn', .42 / m.animation_speed); later('move_forward', .7 / m.animation_speed); }
      if (backward) later('move_backward', .3 / m.animation_speed);
      if (forward || backward) later('character_land', 2.5 / m.animation_speed);
      const zones = players => new Set(players.map(p => p.level <= 5 ? 0 : p.level <= 10 ? 1 : p.level <= 15 ? 2 : 3));
      const prior = zones(old.room.players), current = zones(room.players);
      const entered = [...current].filter(zone => !prior.has(zone)).sort((a,b) => b-a)[0];
      if (entered !== undefined) later(['enter_pastures','enter_wilderness','enter_mountains','enter_destination'][entered], 1.5 / m.animation_speed);
    } else if (m.phase === 'gate_walk') {
      play('finish_line', {key});
    }
    if (role === 'host' && m.phase === 'movement' && room.players.some(p => p.level >= 19) &&
        !old.room.players.some(p => p.level >= 19)) later('final_level', .4);
  }
  function tick(match, seconds) {
    if (!settings.ticking || match?.phase !== 'question' || seconds <= 0 || seconds > 5) return;
    const key = `${match.id}:${match.round_id}:${seconds}`;
    if (key === tickKey) return;
    if ([...active].some(item => item.name === 'timer_urgent')) return;
    const urgent = Boolean(manifest?.effects.timer_urgent);
    play(urgent ? 'timer_urgent' : 'timer_tick', {key, loop: urgent, scope: scope(), deadline: Math.min(match.phase_deadline, match.deadline)})
      .then(played => { if (played) tickKey = key; });
  }
  function updateControls() {
    for (const button of document.querySelectorAll('[data-audio-toggle]')) {
      button.textContent = settings.muted ? 'Sound off' : !unlocked ? 'Enable sound' : 'Sound on';
      button.setAttribute('aria-pressed', String(!settings.muted && unlocked));
    }
    for (const input of document.querySelectorAll('[data-audio-volume]')) input.value = settings[input.dataset.audioVolume];
    for (const output of document.querySelectorAll('[data-audio-output]')) output.textContent = Math.round(settings[output.dataset.audioOutput]*100)+'%';
    const ticking = document.getElementById('audio-ticking');
    if (ticking) ticking.checked = settings.ticking;
    const check = document.getElementById('phone-sound-check');
    if (check) {
      check.textContent = lobbyTest ? 'Stop music check' : 'Play laptop music';
      check.setAttribute('aria-pressed', String(lobbyTest));
    }
    const status = document.getElementById('phone-sound-status');
    if (status) status.textContent = audioMessage || (lobbyTest ? 'Playing the laptop’s waiting-room music. Can you hear it? Use your phone’s media volume buttons.' : 'Check your sound before the race. Music stops when the game starts.');
  }
  function controls() {
    const details = document.createElement('details'); details.className = 'audio-controls';
    const labels = {master: role === 'mobile' ? 'Phone volume' : 'Master volume', music: 'Background music volume', effects: 'Sound effects volume'};
    details.innerHTML = `<summary aria-label="Sound settings">${role === 'mobile' ? '<span aria-hidden="true">♫</span> Sound' : '♫'}</summary><div class="audio-settings"><b>${role === 'mobile' ? 'Phone sound' : 'Sound settings'}</b>
      <button id="audio-toggle" data-audio-toggle type="button"></button>
      ${['master', ...(role === 'host' ? ['music'] : []), 'effects'].map(key => `<label>${labels[key]} <output data-audio-output="${key}">${Math.round(settings[key]*100)}%</output><input data-audio-volume="${key}" aria-label="${labels[key]}" type="range" min="0" max="1" step=".01" value="${settings[key]}"></label>`).join('')}
      <label class="audio-check"><input id="audio-ticking" type="checkbox" ${settings.ticking ? 'checked' : ''}> Countdown sounds</label>
      <button id="audio-reset" data-audio-reset type="button">Reset sound settings</button></div>`;
    (role === 'mobile' ? document.querySelector('.controller-brand') : document.body).append(details);
    updateControls();
  }
  function saveSettings() {
    try { localStorage.setItem(`race-audio-${role}`, JSON.stringify(settings)); } catch {}
    mix(); updateControls();
  }
  document.addEventListener('click', event => {
    if (event.target.closest('#phone-sound-check')) {
      testLaptopMusic();
    } else if (event.target.closest('[data-audio-toggle]')) {
      settings.muted = unlocked ? !settings.muted : false;
      unlock(); if (settings.muted) { stopEffects(); music.pause(); lobbyTest = false; } else setMusic(); saveSettings();
    } else if (event.target.closest('[data-audio-reset]')) {
      settings = {...defaults}; saveSettings(); setMusic();
    }
  });
  document.addEventListener('input', event => {
    const key = event.target.dataset.audioVolume;
    if (['master','music','effects'].includes(key)) {
      const value = Number(event.target.value);
      if (!Number.isFinite(value)) return;
      settings[key] = Math.min(1, Math.max(0, value));
    } else if (event.target.id === 'audio-ticking') {
      settings.ticking = event.target.checked;
      if (!settings.ticking) {
        for (const item of [...active]) if (countdownSounds.has(item.name)) { item.source.stop(); active.delete(item); }
      }
    } else return;
    saveSettings();
  });
  document.addEventListener('click', event => {
    // Every trusted click can resume audio after an OS interruption, but we do
    // not queue obsolete game effects while waiting for the first gesture.
    if (event.isTrusted && !event.target.closest('[data-audio-toggle],#audio-ticking,#phone-sound-check')) unlock();
    const button = event.target.closest('button');
    if (button && !button.disabled && !button.closest('.audio-controls,.audio-preferences') && !button.matches('#phone-sound-check') &&
        (role === 'mobile' || !button.matches('[data-answer],[data-powerup],[data-target],[data-character],#ready-button'))) play('button_click');
  }, true);
  document.addEventListener('pointerover', event => {
    if (role !== 'host' || event.pointerType === 'touch') return;
    const button = event.target.closest('button');
    if (button !== hovered) { hovered = button; if (button && !button.disabled) play('button_hover'); }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { stopEffects(); music.pause(); lobbyTest = false; }
    else if (hasGesture && context && !settings.muted) unlock();
    updateControls();
    mix();
  });
  controls();
  return Object.freeze({ready, preload, play, stop: stopEffects, update, tick, setScene, unlock,
    inspect: () => ({role, settings: {...settings}, scene, musicMode, musicIndex,
      musicTime: music.currentTime, musicPaused: music.paused, unlocked,
      contextState: context?.state || 'not-created', audioMessage, lobbyTest,
      active: [...active].map(item => item.name), log: [...log]})});
})();
