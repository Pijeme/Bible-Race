'use strict';
(() => {
  const { $, esc, title, portrait, api, emit, toast }=Race;
  let socket, state, configuration, current='home', previous='home', overlay=false, lastRoom=null, chatKey='', lastQuestion='', resultKey=null, reconnecting=true;
  const screens=['home','lobby','game','results','settings','tutorial','exit'];
  let gateWalkMatch=null, finishedOnLaunch=null;
  let savingQuestionMode=false;
  const phases={powerups:'Preparing',effects:'Preparing',question:'Answer the question',reveal:'The answer is…',movement:'On the move!',finished:'Race complete'};
  let networkMode=null, networkBusy=false, networkOverlayBefore=false;
  let networkAdapters=[], networkProfiles=[], networkTestTimer=null, networkTestBusy=false;
  let hotspotTimer=null, hotspotBusy=false;
  function screen(name){screens.forEach(n=>$(`${n}-screen`).hidden=n!==name);current=name;RaceAudio.setScene(name);RaceLayout.schedule();if(name==='game')requestAnimationFrame(RaceArena.layout);}
  function updateScale(){document.documentElement.style.setProperty('--scale',configuration.settings.display_scale);document.documentElement.style.fontSize=`${16*configuration.settings.display_scale}px`;}
  const action=(name,data={})=>emit(socket,name,data).catch(error=>toast(error.message));
  const confirm=message=>new Promise(resolve=>{
    $('confirm-title').textContent=message.title;$('confirm-message').textContent=message.text;
    $('confirm-yes').textContent=message.yes||'Confirm';$('confirm-no').textContent=message.no||'Keep playing';
    const dialog=$('confirm-dialog');dialog.showModal();
    const finish=value=>{dialog.close();$('confirm-yes').onclick=null;$('confirm-no').onclick=null;dialog.oncancel=null;resolve(value);};
    $('confirm-yes').onclick=()=>finish(true);$('confirm-no').onclick=()=>finish(false);dialog.oncancel=e=>{e.preventDefault();finish(false);};
  });
  function showChat(room){
    const key=room.chat.map(m=>m.id).join();if(chatKey===key)return;chatKey=key;
    $('host-chat').innerHTML=room.chat.map(m=>`<div class="chat-line">${portrait(m.character)}<p><b>${esc(m.nickname)}</b> ${esc(m.message)}</p></div>`).join('')||'<p class="chat-empty">Messages from your racers will appear here.</p>';
    $('host-chat').scrollTop=$('host-chat').scrollHeight;
  }
  function lobby(room){
    const hotspot=configuration.settings.network_mode==='hotspot';
    $('lobby-network-label').textContent=hotspot?'CONNECT TO THE LAPTOP HOTSPOT':'CONNECT TO THE SAME WI-FI';
    $('lobby-network-help').textContent=hotspot?'Connect phones to the laptop hotspot, then scan this code.':'Keep phones on the same Wi-Fi as this laptop, then scan this code.';
    $('room-code').textContent=room.code;
    const address=configuration.advertised_ip,port=configuration.running_port;
    const url=`http://${address}:${port}/join?room=${room.code}`;
    if($('join-url').href!==url){$('join-url').href=url;$('join-url').textContent=url;$('join-qr').src=`/api/qr?room=${room.code}&ip=${encodeURIComponent(address)}&port=${port}`;}
    $('player-count').textContent=`${room.players.length} / 8 joined`;
    $('player-slots').innerHTML=Race.animals.map(animal=>{
      const p=room.players.find(p=>p.character===animal);
      return `<div class="player-slot ${p?(p.ready&&p.connected?'ready':''):'empty'}">${portrait(animal)}<b>${p?esc(p.nickname):title(animal)}</b><span class="slot-status ${p?.ready&&p.connected?'is-ready':''}">${p?(p.connected?(p.ready?'Ready to race!':'Choosing & getting ready'):'Reconnecting…'):'Available'}</span></div>`;
    }).join('');
    const ready=room.players.filter(p=>p.ready&&p.connected).length;
    const canStart=ready>=2;
    const mode=$('question-mode');
    mode.disabled=savingQuestionMode;
    if(!savingQuestionMode)mode.value=room.question_mode;
    $('question-mode-detail').textContent=mode.selectedOptions[0]?.dataset.detail||'';
    $('start-match').disabled=!canStart||savingQuestionMode;
    $('start-hint').textContent=canStart?`${ready} players ready${ready<room.players.length?' — others will be removed if you start.':' — you can start!'}`:`${ready} ready. At least 2 connected players must be ready.`;
    showChat(room);
  }
  function fitAnswerChoices(){
    const answers=$('host-question').querySelector('.host-answers');
    if(!answers?.clientWidth)return;
    answers.classList.remove('two-columns');
    const choices=[...answers.querySelectorAll('.host-answer-text')];
    const needsMoreRoom=choices.some(choice=>{
      const lineHeight=parseFloat(getComputedStyle(choice).lineHeight);
      return choice.scrollHeight>lineHeight*2+1;
    });
    answers.classList.toggle('two-columns',needsMoreRoom);
  }
  new ResizeObserver(fitAnswerChoices).observe($('question-dock'));

  function question(m){
    const panel=$('host-question');
    const q=m.question;
    panel.hidden=m.phase!=='question'||!q;
    if(panel.hidden)return;

    const key=`${m.id}:${m.round_id}`;
    if(key!==lastQuestion){
      lastQuestion=key;
      panel.innerHTML=`<div class="question-meta"><span>${esc(q.category)} · ${esc(q.difficulty)}</span><span class="question-status"></span></div>
        <h2>${esc(q.question)}</h2>
        <div class="host-answers">${q.options.map((option,i)=>`<div class="host-answer"><span class="answer-letter">${'ABCD'[i]}</span><span class="host-answer-text">${esc(option)}</span></div>`).join('')}</div>`;
      panel.scrollTop=0;
      fitAnswerChoices();
    }

    panel.querySelector('.question-status').textContent=`${m.answered_count} / ${m.eligible_count} answered`;
  }
  function roundReveal(room){
    const panel=$('round-reveal'), m=room.match;
    panel.hidden=m.phase!=='reveal';
    if(panel.hidden||panel.dataset.round===m.round_id)return;
    panel.dataset.round=m.round_id;
    const results=new Map(m.results.map(r=>[r.player_id,r.status]));
    const correct=[], missed=[];
    for(const p of room.players){
      const status=results.get(p.id);
      if(status==='correct'){
        correct.push(`<div class="round-racer">
          <div class="winner-portrait">${portrait(p.character,'happy')}</div>
          <div class="winner-callout"><strong>Correct!</strong><b>${esc(p.nickname)}</b></div>
        </div>`);
      }else if(status==='wrong'||status==='unanswered'){
        missed.push(`<div class="round-racer">${portrait(p.character,'sad')}<b>${esc(p.nickname)}</b><small>${status==='wrong'?'Wrong':'No answer'}</small></div>`);
      }
    }
    const q=m.question;
    const explanation=(q.explanation||'').trim();
    // Imported banks can include several paragraphs. Keep the timed reveal brief.
    const reference=(q.reference||'').trim();
    const brief=explanation.length>240?explanation.match(/^.{1,220}?[.!?](?=\s|$)/u)?.[0]||'':explanation;
    const answer=`${'ABCD'[q.correct_index]}. ${q.options[q.correct_index]}`;
    panel.innerHTML=`<div class="round-winners" data-count="${correct.length}">${correct.join('')||''}</div>
      <section class="round-answer-panel">
        <span class="victory-trophy" role="img" aria-label="Victory trophy">🏆</span>
        <div class="round-answer-copy">
          <span class="round-caption">Correct Answer</span><h2>${esc(answer)}</h2>
          ${brief?`<p>${esc(brief)}</p>`:''}
          ${reference&&!brief.includes(reference)?`<small class="round-reference">${esc(reference)}</small>`:''}
          ${correct.length?'':'<small>No correct answers this round</small>'}
        </div>
      </section>
      ${missed.length?`<div class="round-misses">${missed.join('')}</div>`:''}`;
  }
  function game(room,replay){
    const m=room.match;
    roundReveal(room);
    const walking=m.phase==='gate_walk';
    const gate=$('finish-gate');
    gate.hidden=!walking;
    $('game-screen').classList.toggle('showing-gate',walking);
    if(walking){
      if(gateWalkMatch!==m.id){
        gateWalkMatch=m.id;
        const duration=(m.phase_deadline-m.gate_walk_started_at)*1000;
        const elapsed=Math.min(duration,Math.max(0,(Race.now()-m.gate_walk_started_at)*1000));
        gate.style.setProperty('--walk-duration',`${duration}ms`);
        gate.style.setProperty('--walk-delay',`${-elapsed}ms`);
        const winners=room.players.filter(p=>p.level===20&&p.rank===1);
        gate.classList.toggle('shared-finish',winners.length>1);
        $('finish-gate-art').innerHTML=winners.map((p,i)=>`<div class="gate-walker" style="--walk-lane:${i-(winners.length-1)/2}"><img src="${Race.asset(p.character,'turning')}" alt="${esc(p.nickname)}" draggable="false"></div>`).join('');
      }
      return;
    }
    gateWalkMatch=null;
    $('hud-round').textContent=m.round_number;$('hud-phase').textContent=phases[m.phase]||m.phase;
    question(m);
    RaceArena.update(room,replay);
    $('host-leaderboard').style.setProperty('--players',room.players.length);
    $('host-leaderboard').innerHTML=[...room.players].sort((a,b)=>a.rank-b.rank).map(p=>`<div class="standing ${!p.connected?'is-offline':''}" data-player-id="${esc(p.id)}" style="--player-color:${RaceArena.colors[room.players.findIndex(x=>x.id===p.id)]}">
      <div class="avatar-circle">${portrait(p.character,p.frozen?'frozen':'idle')}</div>
      <div class="standing-info"><b title="${esc(p.nickname)}">${esc(p.nickname)}</b><div class="standing-level"><span>Level ${p.level}</span><div class="standing-effects">${RaceArena.effectIcons(p)}</div></div></div>
    </div>`).join('');
    RaceArena.layout();
    timers();
  }
  function results(room){
    const m=room.match,winners=room.players.filter(p=>m.winners.includes(p.id));
    $('winner-title').textContent=winners.length>2?'Shared victory!':`${winners.map(p=>p.nickname).join(' & ')} ${winners.length>1?'share the victory!':'wins!'}`;
    $('winner-names').textContent=winners.length>2?winners.map(p=>p.nickname).join(' · '):'';
    $('winner-names').hidden=winners.length<=2;
    $('winner-portraits').style.setProperty('--winners',winners.length);
    $('winner-portraits').innerHTML=winners.map(p=>portrait(p.character,'happy')).join('');
    const reasons={finish_line:'The finish line has been reached!',time_limit:'Time is up! Final positions and fair tie-breakers decide the result.',question_bank_exhausted:'All available questions have been played. Final standings decide the result.',host_ended:'The operator ended this match. Here are the final standings.'};
    $('results-reason').textContent=reasons[m.reason]||'';
    $('results-table').innerHTML=[...room.players].sort((a,b)=>a.rank-b.rank).map(p=>`<tr><td>${p.rank}</td><td><div class="table-player">${portrait(p.character)}${esc(p.nickname)}</div></td><td>Level ${p.level}</td><td>${p.correct}</td><td>${p.wrong}</td><td>${p.unanswered}</td><td>${p.powerups_used}</td></tr>`).join('');
    if(resultKey!==m.id){resultKey=m.id;RaceArena.confetti();}
  }
  function render(s,replay=false){
    if(state&&s.version<state.version)return;
    if((!state||state.initializing)&&s.room?.status==='finished')finishedOnLaunch=s.room.match.id;
    state=s;Race.sync(s.server_time);
    RaceAudio.update(s,replay);
    const room=s.room;
    if(!room||room.status==='cancelled'){
      if(!overlay)screen('home');lastRoom=null;return;
    }
    if(lastRoom!==room.id){lastRoom=room.id;chatKey='';lastQuestion='';RaceArena.reset();}
    const target=room.status==='lobby'?'lobby':room.status==='playing'?'game':room.match.id===finishedOnLaunch?'home':'results';
    if(!overlay){screen(target);if(target==='lobby')lobby(room);if(target==='game')game(room,replay);if(target==='results')results(room);}
  }
  function timers(){
    if(!state?.room?.match||current!=='game')return;
    const m=state.room.match,t=Race.countdown(Math.min(m.phase_deadline||m.deadline,m.deadline));
    $('hud-match-time').textContent=Race.clock(m.deadline-Race.now());
    $('hud-countdown').textContent=t;$('hud-countdown').classList.toggle('urgent',t<=5&&m.phase==='question');
    RaceAudio.tick(m,t);
  }
  async function settings(){
    configuration=await api('/api/config');
    const settings=configuration.settings,form=$('settings-form');
    for(const [key,value]of Object.entries(settings)){
      const input=form.elements.namedItem(key);if(!input||Array.isArray(value))continue;
      if(input.type==='checkbox')input.checked=value;else input.value=value;
    }
    for(const [id,key]of [['category-filter','categories']]){
      $(id).innerHTML=configuration[key].map(v=>`<option value="${esc(v)}" ${settings[key].includes(v)?'selected':''}>${esc(v)}</option>`).join('');
    }
    $('detected-addresses').innerHTML='<option value="">Automatic selection</option>'+configuration.addresses.map(a=>`<option value="${esc(a.address)}">${esc(a.address)} · ${esc(a.adapter)}${a.hotspot?' · Hotspot':''}</option>`).join('');
    $('detected-addresses').value=settings.advertised_ip;
    $('question-bank-info').textContent=`${configuration.question_count.toLocaleString()} enabled questions are ready to race.`;
    $('current-address').textContent=`Currently serving on port ${configuration.running_port}. Advertised address: ${configuration.advertised_ip}`;
    $('settings-message').textContent='';screen('settings');
  }
  function tutorial(){
    const cards=[
      ['Answer correctly','Read the question on the laptop and tap an answer on your phone. You can change it until time runs out. A correct answer takes you forward one level.','donkey','happy',null],
      ['Answer incorrectly','A wrong answer moves you back one level. You can never go below Start.','lion','sad',null],
      ['Freeze an opponent','They miss one question. Their phone turns icy blue and shows their frozen racer. A frozen round never counts as unanswered. Answering and power-up selection resume next round.','lamb','frozen','freeze'],
      ['Send someone backward','Push an opponent back one level before their answer movement. Multiple attacks add up.','deer','surprised','backward'],
      ['Protect your racer','Shield blocks every Freeze and Backward attack for one round.','camel','idle','shield'],
      ['Endure to the finish!','Reach Level 20 to win and walk through the gate. After 30 minutes, highest level wins; ties use most correct answers, then fewest unanswered questions, then shared victory.','ant','happy',null],
      ['Join with 2–8 players','Connect phones and laptop to the same Wi-Fi or laptop hotspot. Scan the waiting-room QR, choose a name and animal, then press Ready. The host can start with two ready players; anyone not ready or disconnected is removed after a warning.','eagle','idle',null],
      ['Choose the question level','The moderator chooses in the waiting room: New Believers uses Level 1; Sunday School Teacher uses Levels 1–3; Pastor uses all levels. Questions are shuffled across the chosen difficulties without repeating in a match.','dove','idle',null],
      ['Three missed answers','Every third unanswered question moves you back one level. Your phone shows No answers: 0/3, 1/3 or 2/3. After the penalty, the counter resets. Misses do not have to be consecutive; frozen rounds do not count.','lion','sad',null],
      ['Choose your power-up','You have five seconds while the laptop says Preparing. Tap Freeze or Backward, then tap an opponent’s avatar. Tap Shield to protect yourself. One choice locks in for the round; wait without choosing to save your power-ups.','deer','idle','backward'],
      ['Earn a random refresh','Every five correct answers restores one randomly chosen power-up you have already used. They do not have to be consecutive. Track Next refill: 1/5 correct beside your power-ups. The counter resets after five, and the restored icon shines. If all are available, no extra is added.','camel','happy','shield'],
      ['Play again together','After results, choose Rematch to race again with the same players, or Back to Waiting Room to add players and get ready again. Keep your phone page open.','lamb','happy',null],
      ['Set your sound level','Open Settings for separate background music and effects sliders. Race music starts at 25%. On your phone, open Sound for volume, mute or countdown sounds. Changes save on each device. Tap any game button to enable audio.','ant','idle',null],
    ];
    $('tutorial-cards').innerHTML=cards.map(([heading,text,animal,pose,power],i)=>`<article class="panel tutorial-card"><div class="tutorial-art tutorial-demo-${i}">${portrait(animal,pose)}${power==='shield'?'<div class="tutorial-shield"><div class="shield-bubble"></div></div>':''}${power?`<img class="power-icon" src="${Race.icon(power)}" alt="${title(power)}">`:''}</div><h2>${heading}</h2><p>${text}</p></article>`).join('');
    RaceLayout.tutorial();
    screen('tutorial');
  }
  function networkError(message=''){
    $('network-error').textContent=message;$('network-error').hidden=!message;
  }
  function openNetwork(){
    stopNetworkTest();
    networkMode=null;networkOverlayBefore=overlay;overlay=true;networkError();
    $('network-question').hidden=false;$('network-details').hidden=true;
    $('network-dialog').setAttribute('aria-labelledby','network-title');
    $('network-dialog').showModal();
  }
  function closeNetwork(){
    if(networkBusy)return;
    stopNetworkTest();
    $('network-dialog').close();overlay=networkOverlayBefore;networkMode=null;
  }
  async function refreshNetwork(){
    if(networkBusy||!networkMode)return;
    networkBusy=true;$('network-refresh').disabled=true;$('network-continue').disabled=true;networkError();
    $('network-status').textContent=networkMode==='hotspot'?'Checking the laptop hotspot…':'Checking the laptop’s current connections…';
    try{
      const result=await api(`/api/network?mode=${networkMode}`);
      networkAdapters=result.addresses;networkProfiles=result.profiles||[];
      const candidates=result.addresses.filter(a=>networkMode==='hotspot'?a.hotspot:!a.hotspot);
      const old=$('network-address').value;
      $('network-address').innerHTML=candidates.length?candidates.map(a=>`<option value="${esc(a.address)}">${networkMode==='hotspot'?'Laptop hotspot':esc(a.adapter)} · ${esc(a.address)}</option>`).join(''):`<option value="">${networkMode==='hotspot'?'No hotspot detected yet':'No connection detected yet'}</option>`;
      if(candidates.some(a=>a.address===old))$('network-address').value=old;
      else if(result.selected)$('network-address').value=result.selected.address;
      $('network-continue').disabled=!candidates.length;
      $('network-address').disabled=!candidates.length;
      showNetworkName();
      $('network-status').textContent=candidates.length?(networkMode==='hotspot'?'Laptop hotspot detected. Connect your phones to it, then continue.':'Laptop connection detected. Make sure every phone uses the same Wi-Fi.'):(networkMode==='hotspot'?'No active laptop hotspot detected yet. Turn it on in Windows Settings, then refresh.':'No local Wi-Fi or Ethernet connection detected. Connect the laptop to your Wi-Fi, then refresh.');
    }catch(error){networkError(error.message);}
    finally{networkBusy=false;$('network-refresh').disabled=false;}
  }
  async function chooseNetwork(mode){
    stopNetworkTest();
    networkMode=mode;$('network-question').hidden=true;$('network-details').hidden=false;
    $('network-dialog').setAttribute('aria-labelledby','network-detail-title');
    $('network-detail-title').textContent=mode==='wifi'?'Use your current Wi-Fi':'Connect through the laptop hotspot';
    $('network-wifi-help').hidden=mode!=='wifi';$('network-hotspot-help').hidden=mode!=='hotspot';
    $('hotspot-device-count').hidden=mode!=='hotspot';
    $('network-wifi-tools').hidden=mode!=='wifi';
    $('network-name').hidden=mode!=='wifi';
    $('network-address-label').textContent=mode==='hotspot'?'Hotspot connection for the phones':'Connection for the phones';
    $('network-refresh').textContent=mode==='hotspot'?'Refresh hotspot':'Refresh connections';
    RaceLayout.network(mode);
    $('network-address').innerHTML='';await refreshNetwork();
    if(mode==='hotspot'&&networkMode==='hotspot'&&$('network-dialog').open){checkHotspotDevices();hotspotTimer=setInterval(checkHotspotDevices,4000);}
  }
  $('network-yes').addEventListener('click',async()=>{
    const proceed=await confirm({title:'Connect the laptop to your router',text:'For a more reliable connection, connect the laptop to your router with a LAN cable. Then connect the phones to the same router’s Wi-Fi. You can also try without a cable if your network allows devices to communicate.',yes:'Continue'});
    if(proceed)chooseNetwork('wifi');
  });
  $('network-no').addEventListener('click',()=>chooseNetwork('hotspot'));
  $('network-refresh').addEventListener('click',()=>{refreshNetwork();checkHotspotDevices();});
  $('network-use-hotspot').addEventListener('click',()=>{if(!networkBusy)chooseNetwork('hotspot');});
  $('repair-network').addEventListener('click',async()=>{
    if(networkBusy||networkMode!=='wifi')return;
    networkBusy=true;networkError();
    const controls=['repair-network','network-refresh','network-continue','network-back','network-cancel','network-use-hotspot','network-address'];
    controls.forEach(id=>$(id).disabled=true);
    $('network-repair-status').textContent='Waiting for Windows administrator approval. Choose Yes on the Windows prompt to allow local players.';
    try{
      const result=await api('/api/system/firewall',{},190000);
      $('network-repair-status').textContent=`Local-network access is allowed on game port ${result.port}. Scan the connection test QR on your phone. A successful phone test confirms the Wi-Fi path.`;
      $('network-test').open=true;
      checkPhoneConnection();
    }catch(error){$('network-repair-status').textContent=error.message;}
    finally{
      networkBusy=false;controls.forEach(id=>$(id).disabled=false);
      $('network-continue').disabled=!$('network-address').value;
    }
  });
  $('network-back').addEventListener('click',()=>{
    if(networkBusy)return;stopNetworkTest();networkMode=null;networkError();$('network-question').hidden=false;$('network-details').hidden=true;$('network-dialog').setAttribute('aria-labelledby','network-title');
  });
  $('network-cancel').addEventListener('click',closeNetwork);
  $('network-dialog').addEventListener('cancel',e=>{e.preventDefault();closeNetwork();});
  function showNetworkName(){
    const adapter=networkAdapters.find(a=>a.address===$('network-address').value);
    const profile=networkProfiles.find(p=>p.InterfaceAlias===adapter?.adapter);
    $('network-name').textContent=networkMode==='wifi'&&profile?.Name?`${adapter?.kind==='wifi'?'Connect every phone to Wi-Fi':'Laptop network'}: ${profile.Name}`:'';
  }
  function stopNetworkTest(){clearInterval(networkTestTimer);networkTestTimer=null;clearInterval(hotspotTimer);hotspotTimer=null;$('network-test').open=false;}
  async function checkHotspotDevices(){
    if(networkMode!=='hotspot'||!$('network-dialog').open||hotspotBusy)return;
    hotspotBusy=true;
    const label=$('hotspot-device-count');
    if(!label.textContent)label.textContent='Hotspot devices: Checking…';
    try{
      const status=await api('/api/network/hotspot');
      if(networkMode!=='hotspot'||!$('network-dialog').open)return;
      label.textContent=status.available?(status.enabled?`Hotspot devices: ${status.connected} / ${status.capacity} connected`:'Hotspot is off · 0 devices connected'):'Hotspot devices: Count unavailable. Check Windows Mobile Hotspot settings.';
    }catch(error){if(networkMode==='hotspot')label.textContent='Hotspot devices: Count unavailable. Check Windows Mobile Hotspot settings.';}
    finally{hotspotBusy=false;RaceLayout.schedule();}
  }
  async function checkPhoneConnection(){
    if(networkMode!=='wifi'||networkTestBusy||!$('network-test').open||!$('network-dialog').open||!$('network-address').value)return;
    networkTestBusy=true;
    try{
      const result=await api(`/api/network/check?address=${encodeURIComponent($('network-address').value)}`);
      if(networkMode!=='wifi'||!$('network-test').open||!$('network-dialog').open||result.address!==$('network-address').value)return;
      if($('network-test-qr').getAttribute('src')!==result.test_qr)$('network-test-qr').src=result.test_qr;
      $('network-test-url').textContent=result.test_url;
      $('network-test-status').textContent=result.phone_reached?'Phone connection confirmed! You can continue to the waiting room.':result.listening?'The game is listening at this laptop address. Scan the test QR code with your phone to confirm the Wi-Fi path.':'The game did not respond on this address. Refresh connections and select the current Wi-Fi address.';
      $('network-test-status').classList.toggle('connection-confirmed',result.phone_reached);
    }catch(error){$('network-test-status').textContent=error.message;}
    finally{networkTestBusy=false;}
  }
  $('network-test').addEventListener('toggle',()=>{
    clearInterval(networkTestTimer);networkTestTimer=null;
    if(networkMode==='wifi'&&$('network-test').open){$('network-test-status').textContent='Testing the laptop address…';checkPhoneConnection();networkTestTimer=setInterval(checkPhoneConnection,2500);}
  });
  $('network-address').addEventListener('change',()=>{showNetworkName();checkPhoneConnection();});
  $('open-hotspot-settings').addEventListener('click',async()=>{
    networkError();
    try{await api('/api/system/hotspot',{});$('network-status').textContent='Windows Mobile Hotspot settings opened. Turn it on, connect the phones, then refresh here.';}
    catch(error){networkError(error.message);}
  });
  $('network-continue').addEventListener('click',async()=>{
    if(networkBusy||!networkMode)return;
    networkBusy=true;$('network-continue').disabled=true;networkError();
    try{
      await api('/api/network',{mode:networkMode,address:$('network-address').value});
      configuration=await api('/api/config');
      stopNetworkTest();
      $('network-dialog').close();networkMode=null;overlay=false;
      if(state?.room&&state.room.status==='lobby')render(state);else await action('create_room');
    }catch(error){networkError(error.message);}
    finally{networkBusy=false;$('network-continue').disabled=false;}
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='F11'&&document.querySelector('meta[name="desktop-mode"]')?.content==='true'){e.preventDefault();Race.fullscreen();}
  });
  $('question-mode').addEventListener('change',async e=>{
    if(savingQuestionMode||state?.room?.status!=='lobby')return;
    savingQuestionMode=true;
    lobby(state.room);
    try {
      await action('set_question_mode',{question_mode:e.currentTarget.value});
    } finally {
      savingQuestionMode=false;
      if(current==='lobby'&&state?.room?.status==='lobby')lobby(state.room);
    }
  });
  document.addEventListener('click',async e=>{
    const button=e.target.closest('[data-action]');if(!button)return;
    const name=button.dataset.action;
    try{
      if(name==='fullscreen')return Race.fullscreen();
      if(name==='host'){
        if(state?.room?.status==='playing'){overlay=false;render(state);}else openNetwork();
      }else if(name==='network'){
        openNetwork();
      }else if(name==='start'){
        if(button.disabled)return;
        const excluded=state.room.players.filter(p=>!p.ready||!p.connected);
        if(excluded.length&&!await confirm({title:'Start with ready players?',text:`${excluded.length} player(s) will be removed and cannot join this game: ${excluded.map(p=>p.nickname).join(', ')}.`,yes:'Start game',no:'Go back'}))return;
        if(document.querySelector('meta[name="desktop-mode"]')?.content==='true'){
          try{
            const display=await api('/api/desktop/displays');
            if(display.secondary&&await confirm({title:'Use the second screen?',text:'Move the game window to the connected second screen for display?',yes:'Use second screen',no:'Use this screen'})){
              await api('/api/desktop/display',{});
            }else if(configuration.settings.fullscreen&&!display.fullscreen)await Race.fullscreen();
          }catch(error){toast(error.message);return;}
        }else if(configuration.settings.fullscreen&&!document.fullscreenElement)await Race.fullscreen();
        await action('start_match',{exclude_players:excluded.map(p=>p.id)});
      }else if(name==='cancel'){
        if(await confirm({title:'Close this waiting room?',text:'Players will need to join a new room.'}))await action('cancel_room');
      }else if(name==='restart'){
        if(await confirm({title:'Restart this game?',text:'Start a new race with the same players. Current race progress will be cleared.',yes:'Restart game',no:'Keep playing'}))await action('restart_match');
      }else if(name==='end'){
        if(await confirm({title:'End this match?',text:'Finalize the current answers and show the standings.'}))await action('end_match');
      }else if(name==='rematch')await action('play_again');
      else if(name==='again')await action('return_lobby');
      else if(name==='lobby')await action('return_lobby');
      else if(name==='menu'){overlay=true;screen('home');}
      else if(name==='settings'||name==='tutorial'){
        previous=current;overlay=true;
        if(name==='settings')await settings();else tutorial();
      }else if(name==='back'){
        overlay=false;
        if(previous==='home'){screen('home');overlay=true;}else render(state,true);
      }else if(name==='exit'){
        if(await confirm({title:'Exit Bible Race?',text:'This shuts down the laptop game server and disconnects controllers. Match progress is saved.'})){
          previous='home';overlay=true;screen('exit');
          try{await api('/api/shutdown',{});$('exit-message').textContent='The game server has stopped. You can safely close this tab.';$('exit-return').hidden=true;socket.disconnect();$('connection-banner').hidden=true;}
          catch(error){$('exit-message').textContent=`${error.message} Use shutdown_game.bat or press Ctrl+C in the server window.`;}
        }
      }
    }catch(error){toast(error.message);}
  });
  $('settings-form').addEventListener('submit',async e=>{
    e.preventDefault();const form=e.currentTarget,data={};
    ['question_seconds','reveal_seconds','animation_speed','display_scale','port'].forEach(k=>data[k]=Number(form.elements[k].value));
    data.fullscreen=form.elements.fullscreen.checked;data.advertised_ip=form.elements.advertised_ip.value.trim();
    data.categories=[...form.elements.categories.selectedOptions].map(o=>o.value);
    try{await api('/api/settings',data);configuration=await api('/api/config');updateScale();$('settings-message').textContent=data.port!==configuration.running_port?'Saved. Restart the server to use the new port.':'Saved! Your settings are ready.';}
    catch(error){$('settings-message').textContent=error.message;}
  });
  $('detected-addresses').addEventListener('change',e=>{$('settings-form').elements.advertised_ip.value=e.target.value;});
  window.startHost=async config=>{
    configuration=config;updateScale();
    if(socket){socket.disconnect();socket.removeAllListeners();}
    socket=io({autoConnect:false});
    Race.bindConnection(socket);
    socket.on('disconnect',()=>{reconnecting=true;});
    socket.on('state_snapshot',s=>{render(s,reconnecting);reconnecting=false;});
    await new Promise((resolve,reject)=>{
      const timeout=setTimeout(()=>{socket.disconnect();reject(new Error('Local multiplayer did not connect. Check the server and retry.'));},10000);
      socket.once('connect',()=>{clearTimeout(timeout);resolve();});socket.connect();
    });
    if(!state?.room)screen('home');
  };
  setInterval(timers,100);
})();
