'use strict';
(() => {
  const {$,esc,title,portrait,emit,toast}=Race;
  RaceAudio.preload();
  let token='';try{token=localStorage.getItem('bible-race-token')||'';}catch{}
  const socket=io({auth:cb=>cb({token}),autoConnect:false});
  Race.bindConnection(socket);
  let state=null,selected=null,targeting=null,viewKey='',sending=false,lastChat='',lastRoom=null,attackKey='',phoneResultsKey='';
  const show=id=>{['controller-join','controller-lobby','controller-game','controller-results'].forEach(n=>$(n).hidden=n!==id);RaceLayout.schedule();};
  const roundTimeLeft=match=>Race.countdown(match.phase==='gate_walk'?match.phase_deadline:Math.min(match.phase_deadline||match.deadline,match.deadline));
  const action=async(name,data={})=>{
    const m=state?.room?.match;
    return emit(socket,name,{...(m?{match_id:m.id,round_id:m.round_id}:{}),...data});
  };
  const playerCard=p=>`${portrait(p.character,p.frozen?'frozen':'idle')}<div><h2>${esc(p.nickname)}</h2><p>${title(p.character)} · Level ${p.level}${state.room.status==='playing'?` · Rank ${p.rank}`:''}</p></div>`;
  function gallery(id,change=false){
    const room=state?.room,me=state?.me;
    $(id).innerHTML=Race.animals.map(a=>{
      const owner=room?.players.find(p=>p.character===a&&p.id!==me?.id),active=change?me?.character===a:selected===a;
      return `<button type="button" class="character-option ${active?'selected':''}" data-character="${a}" data-change="${change}" aria-label="${title(a)}${owner?' taken by '+esc(owner.nickname):''}" aria-pressed="${active}" ${owner?'disabled':''}>${portrait(a)}${title(a)}${owner?`<small>${esc(owner.nickname)}</small>`:''}</button>`;
    }).join('');
  }
  function join(){
    show('controller-join');gallery('character-gallery');
    const room=state?.room;
    if(room?.status==='lobby'&&!$('join-form').elements.room_code.value.trim())$('join-form').elements.room_code.value=room.code;
    $('join-button').disabled=!selected||!socket.connected||room?.status!=='lobby'||sending;
    $('join-help').textContent=!room||room.status==='cancelled'?'Waiting for the laptop host to open a room.':room.status==='playing'?'A race is in progress. You can join when the next waiting room opens.':room.status==='finished'?'This race has finished. Waiting for the host to open a room.':'Each animal can be chosen by one player.';
  }
  function lobby(){
    show('controller-lobby');const p=state.me,room=state.room;
    $('lobby-player').innerHTML=playerCard(p);
    $('waiting-title').textContent=p.ready?'You’re ready!':'Ready for the race?';
    $('waiting-detail').textContent=p.ready?'Waiting for the host to start. Keep this page open.':`${room.players.length} adventurer(s) joined room ${room.code}.`;
    $('ready-button').textContent=p.ready?'Not Ready':'I’m Ready!';$('ready-button').classList.toggle('blue',p.ready);
    $('change-character').hidden=p.ready;gallery('change-gallery',true);
    const key=room.chat.map(m=>m.id).join();
    if(lastChat!==key){lastChat=key;$('controller-chat-messages').innerHTML=room.chat.map(m=>`<div class="chat-line">${portrait(m.character)}<p><b>${esc(m.nickname)}</b> ${esc(m.message)}</p></div>`).join('')||'<p class="chat-empty">Say hello to your fellow racers!</p>';$('controller-chat-messages').scrollTop=$('controller-chat-messages').scrollHeight;}
  }
  let submittingPower=false, rosterMarkup='', inventoryMarkup='';
  function inventory(){
    const {me,room}=state, m=room.match;
    const can=m.phase==='powerups'&&!me.choice&&!submittingPower&&socket.connected&&roundTimeLeft(m)>0;
    const armed=can?targeting:null;
    const effect=m.effects.find(e=>e.source===me.id&&e.type!=='shield');
    const opponents=room.players.filter(p=>p.id!==me.id).sort((a,b)=>b.level-a.level||a.rank-b.rank);
    const cards=[me,...opponents].map(p=>{
      const self=p.id===me.id, available=armed&&!self;
      const targeted=!self&&me.choice?.target===p.id;
      const outcome=targeted?(effect?(effect.blocked?'Blocked':'Hit'):'Targeted'):'';
      const label=outcome||`Level ${p.level}`;
      return `<button type="button" class="phone-player ${self?'is-me':''} ${p.connected?'':'is-offline'}" data-outcome="${outcome}"
        ${available?`data-target="${p.id}" aria-label="${title(armed)} ${esc(p.nickname)}"`:'disabled'} ${self?'aria-current="true"':''}>
        <span class="avatar-circle">${portrait(p.character,p.frozen?'frozen':'idle')}</span>
        <b>${esc(p.nickname)}</b><span>${outcome?`${label} · L${p.level}`:label}</span></button>`;
    }).join('');
    if(cards!==rosterMarkup){$('phone-players').innerHTML=cards;rosterMarkup=cards;}
    const powerups=['freeze','backward','shield'].map(k=>{
      const selected=armed===k||me.choice?.type===k;
      const refreshed=me.refreshed_powerup===k&&me.inventory[k];
      const label=me.choice?.type===k?'Locked in':refreshed?'Refreshed!':me.inventory[k]?'1 available':'Used';
      return `<button class="powerup-button ${selected?'selected':''} ${refreshed?'refreshed':''}" data-powerup="${k}" aria-pressed="${selected}" ${!can||!me.inventory[k]?'disabled':''}>
        <img src="${Race.icon(k)}" alt=""><span>${title(k)}</span><small>${label}</small></button>`;
    }).join('');
    if(powerups!==inventoryMarkup){$('powerup-inventory').innerHTML=powerups;inventoryMarkup=powerups;}
    const progress=`${me.correct%5}/5 correct`;
    if($('powerup-refill-count').textContent!==progress)$('powerup-refill-count').textContent=progress;
    if(armed)$('phone-status').textContent=`Tap a racer to use ${title(armed)}`;
  }
  function questionContent(m,me){
    if(m.phase==='gate_walk')return '';
    const q=m.question,revealed=q&&Number.isInteger(q.correct_index),result=m.results?.find(r=>r.player_id===me.id);
    const from=result?.after_attack??result?.from;
    let answerOutcome='No answer this round.';
    if(result?.miss_penalty)answerOutcome=from>0?'Third missed answer. Back one level.':'Third missed answer. You are at Start.';
    else if(result?.status==='wrong')answerOutcome=result.to<from?'Wrong answer. Back one level.':'Wrong answer. You are at Start.';
    else if(result?.status==='correct')answerOutcome='Correct! Forward one level.';
    else if(me.frozen)answerOutcome='You can answer next round.';
    const answerStep=result?`<p class="answer-step">Level ${from} &rarr; Level ${result.to}</p>`:'';
    if(m.phase==='powerups')return '';
    if(m.phase==='effects'){
      if(me.frozen||me.backward)return '';
      const incoming=m.effects.filter(e=>e.target===me.id&&e.type!=='shield'),blocked=incoming.filter(e=>e.blocked).length;
      return `<div class="panel powerup-help">${portrait(me.character)}<h2>${blocked?'Your Shield blocked the attacks!':'Get ready for the question!'}</h2><p>${me.shield?'Your Shield protects you for this round.':'The same question is coming to every racer.'}</p></div>`;
    }

    if(m.phase==='movement')return `<div class="panel powerup-help">${portrait(me.character,result?.status==='correct'?'happy':me.frozen?'frozen':'sad')}<h2>${answerOutcome}</h2>${answerStep}<p>Watch your racer on the main screen.</p>${result?.status==='wrong'&&result.to===from?'<p>You cannot move below Level 0.</p>':''}</div>`;
    if(!q)return '';
    const choices=q.options.map((option,i)=>{
      const picked=me.answer?.choice===i;
      const outcome=revealed?(i===q.correct_index?'correct':picked?'wrong':''):'';
      return `<button class="phone-answer ${picked?'selected':''} ${outcome}" data-answer="${i}" aria-pressed="${picked}" ${m.phase!=='question'?'disabled':''}><span class="answer-letter">${'ABCD'[i]}</span><span>${esc(option)}</span></button>`;
    }).join('');
    return `<div class="phone-answers">${choices}</div>${revealed?`<div class="panel phone-reveal"><h2>${answerOutcome}</h2>${answerStep}</div>`:''}`;
  }
  let attackDismissTimer=null;
  function attackWarning(){
    const me=state.me,m=state.room.match,warning=$('phone-attack-warning');
    const incoming=(m.effects||[]).filter(e=>e.target===me.id&&e.type!=='shield');
    if(m.phase==='powerups'||m.phase==='gate_walk'||!incoming.length){warning.hidden=true;attackKey='';clearTimeout(attackDismissTimer);return;}
    // Announce activation once. A later question/reveal snapshot must never
    // reopen a notification that has already dismissed itself.
    const key=`${m.id}:${m.round_id}:${incoming.map(e=>`${e.source}:${e.type}:${e.blocked}`).join('|')}`;
    if(key===attackKey||m.phase!=='effects')return;attackKey=key;
    const movement=m.attack_movements?.find(r=>r.player_id===me.id);
    const backward=incoming.filter(e=>e.type==='backward'&&!e.blocked),blocked=incoming.filter(e=>e.blocked);
    const attackers=backward.map(e=>state.room.players.find(p=>p.id===e.source)?.nickname||'An opponent');
    const freezers=incoming.filter(e=>e.type==='freeze'&&!e.blocked).map(e=>state.room.players.find(p=>p.id===e.source)?.nickname||'An opponent');
    const freezerNames=freezers.length>2?`${freezers.slice(0,2).join(', ')} +${freezers.length-2} more`:freezers.join(' and ');
    const freezeDetail=`${freezerNames||'An opponent'} used Freeze. Answer next round; no missed-answer penalty.`;
    let heading='You’ve been frozen!',detail=freezeDetail;
    if(backward.length){
      heading='Backward attack!';
      const names=attackers.length>2?`${attackers.slice(0,2).join(', ')} +${attackers.length-2}`:attackers.join(', ');
      detail=`${names} used Backward. `;
      if(movement)detail+=movement.from===movement.to?'Already at Start.':`Level ${movement.from} → ${movement.to}.`;
    }else if(blocked.length){
      heading='Your Shield blocked the attack!';
      detail=blocked.some(e=>e.type==='backward')?'A Backward attack was blocked. No backward penalty will apply.':'The Freeze attack was blocked. You can answer normally.';
    }
    if(me.frozen&&backward.length)detail=`${freezeDetail} ${detail}`;
    if(me.frozen)heading='You’ve been frozen!';
    warning.classList.toggle('protected',!me.frozen&&!backward.length&&blocked.length>0);
    warning.classList.toggle('freeze-notice',me.frozen);
    const icon=me.frozen?'freeze':backward.length?'backward':'shield';
    warning.innerHTML=`<strong><img src="${Race.icon(icon)}" alt="">${heading}</strong><p></p>`;
    warning.querySelector('p').textContent=detail;warning.title=detail;warning.hidden=false;
    clearTimeout(attackDismissTimer);
    attackDismissTimer=setTimeout(()=>{warning.hidden=true;RaceLayout.schedule();},4000);
  }
  function game(){
    show('controller-game');const me=state.me,m=state.room.match;
    $('game-player').innerHTML=`<strong>${esc(me.nickname)}</strong>${me.frozen?`<span class="phone-freeze-badge" role="img" aria-label="Frozen this round"><img src="${Race.asset(me.character,'frozen')}" alt=""></span>`:''}<span>Level ${me.level}</span>`;
    const unanswered=`No answers: ${me.unanswered%3}/3`;
    if($('phone-no-answer-count').textContent!==unanswered)$('phone-no-answer-count').textContent=unanswered;
    $('phone-round').textContent=`Round ${m.round_number}`;
    if(m.phase!=='question'){
      const status=m.phase==='powerups'?(me.choice?'Choice locked — waiting for the question':'Choose a power-up or wait'):m.phase==='effects'?'Power-ups are resolving':m.phase==='reveal'?'Answer reveal':m.phase==='gate_walk'?'Watch the finish on the main screen':'Your racer is on the move';
      $('phone-status').textContent=status;
    }
    attackWarning();
    const key=`${m.round_id}:${m.phase}:${me.answer?.choice}:${me.choice?.type}:${me.level}:${me.frozen}:${me.backward}`;
    if(viewKey!==key){viewKey=key;$('phone-content').innerHTML=questionContent(m,me);}
    inventory();timers();
  }
  function results(){
    show('controller-results');const me=state.me,room=state.room,winner=room.match.winners.includes(me.id);
    const key=`${room.match.id}:${me.id}`;
    if(phoneResultsKey===key)return;phoneResultsKey=key;
    $('phone-results').innerHTML=`<div class="panel phone-result-card">${portrait(me.character,winner?'happy':'idle')}<h1>${winner?'You won!':'What an adventure!'}</h1><p>Rank ${me.rank} · Level ${me.level}</p><div class="result-stats"><div><b>${me.correct}</b>Correct</div><div><b>${me.wrong}</b>Wrong</div><div><b>${me.unanswered}</b>Unanswered</div></div><p class="muted">${me.powerups_used} power-ups used</p><strong>Those Who Endure Shall Win</strong><p class="muted">Matthew 24:13</p></div><div class="panel phone-standings">${[...room.players].sort((a,b)=>a.rank-b.rank).map(p=>`<div class="phone-ranking"><span>${p.rank}</span>${portrait(p.character)}<b>${esc(p.nickname)}</b><span>Level ${p.level}</span></div>`).join('')}</div><p class="powerup-help">Keep this page open. The host can start another race with the same players.</p>`;
    RaceLayout.phoneResults();
  }
  function render(s){
    if(state&&s.version<state.version)return;
    const previousMatch=state?.room?.match;
    const oldRound=previousMatch?.round_id;
    state=s;Race.sync(s.server_time);
    RaceAudio.update(s,reconnectingAudio);reconnectingAudio=false;
    const playing=s.room?.status==='playing'&&s.room.match.phase!=='gate_walk';
    const frozen=Boolean(playing&&s.me?.frozen), backward=Boolean(playing&&s.me?.backward);
    document.body.classList.toggle('under-freeze',frozen);
    document.body.classList.toggle('under-backward',backward&&!frozen);
    if((frozen||backward)&&previousMatch?.phase==='powerups'&&oldRound===s.room.match.round_id){
      navigator.vibrate?.(frozen?[80,50,80]:150);
    }
    if(s.room?.id!==lastRoom){lastRoom=s.room?.id;lastChat='';viewKey='';targeting=null;attackKey='';}
    if(oldRound!==s.room?.match?.round_id){targeting=null;submittingPower=false;}
    if(!s.me||!s.room||s.room.status==='cancelled'){
      if(token&&!s.me&&!s.initializing){token='';try{localStorage.removeItem('bible-race-token');}catch{}}
      join();return;
    }
    if(s.room.status==='lobby')lobby();else if(s.room.status==='playing')game();else results();
  }
  function timers(){
    if(!state?.me||state.room.status!=='playing')return;
    const m=state.room.match,t=roundTimeLeft(m);
    RaceAudio.tick(m,t);
    $('phone-timer').textContent=t;$('phone-timer').classList.toggle('urgent',t<=5&&m.phase==='question');
    $('phone-match-time').textContent=Race.clock(m.deadline-Race.now())+' match left';
    if(m.phase==='question'){
      const me=state.me;
      const disabled=t===0||me.frozen||sending||!socket.connected;
      for(const button of $('phone-content').querySelectorAll('[data-answer]')){
        if(button.disabled!==disabled)button.disabled=disabled;
      }
      let status=me.answer?'Answer saved. You can change it until time runs out.':'Choose an answer';
      if(me.frozen)status='Frozen this round';
      else if(t===0)status='Time’s up';
      else if(sending)status='Saving answer…';
      if($('phone-status').textContent!==status)$('phone-status').textContent=status;
    }
  }
  document.addEventListener('click',async e=>{
    const character=e.target.closest('[data-character]');
    try{
      if(character){
        if(character.dataset.change==='true'){await action('select_character',{character:character.dataset.character});$('change-character').open=false;}
        else{selected=character.dataset.character;gallery('character-gallery');$('join-button').disabled=state?.room?.status!=='lobby';}
        RaceAudio.play('character_selected');
        return;
      }
      const answer=e.target.closest('[data-answer]');
      if(answer){
        const m=state?.room?.match;
        const choice=Number(answer.dataset.answer);
        if(answer.disabled||sending||m?.phase!=='question'||roundTimeLeft(m)===0||state.me?.answer?.choice===choice)return;
        sending=true;
        timers();
        try{await action('submit_answer',{choice});RaceAudio.play('answer_selected');}
        finally{sending=false;timers();}
        return;
      }
      const power=e.target.closest('[data-powerup]');
      const target=e.target.closest('[data-target]');
      if(power||target){
        if(submittingPower||state.room.match.phase!=='powerups'||state.me.choice)return;
        const kind=power?.dataset.powerup||targeting;
        if(power&&kind!=='shield'){
          targeting=targeting===kind?null:kind;
          RaceAudio.play('powerup_selected');
          game();
          return;
        }
        if(!kind)return;
        submittingPower=true;
        inventory();
        try{await action('powerup_selected',{type:kind,target:target?.dataset.target});targeting=null;RaceAudio.play('powerup_selected');}
        finally{submittingPower=false;if(state?.room?.status==='playing')game();}
      }
    }catch(error){toast(error.message);}
  });
  $('join-form').elements.room_code.value=new URLSearchParams(location.search).get('room')||'';
  $('join-form').addEventListener('submit',async e=>{
    e.preventDefault();if(sending)return;sending=true;$('join-button').disabled=true;
    try{
      const result=await action('join_room',{nickname:e.target.elements.nickname.value,room_code:e.target.elements.room_code.value,character:selected});
      token=result.token;try{localStorage.setItem('bible-race-token',token);}catch{toast('Keep this tab open; this browser cannot save a reconnect token.');}
      socket.auth={token};
    }catch(error){toast(error.message);}finally{sending=false;if(!state?.me)join();}
  });
  $('ready-button').addEventListener('click',()=>action('player_ready',{ready:!state.me.ready}).then(()=>RaceAudio.play('player_ready')).catch(e=>toast(e.message)));
  $('chat-form').addEventListener('submit',async e=>{
    e.preventDefault();const input=e.target.elements.message;
    try{await action('lobby_message',{message:input.value});input.value='';}catch(error){toast(error.message);}
  });
  let reconnectingAudio=true;
  socket.on('connect',()=>{reconnectingAudio=true;$('controller-connection').textContent='Connected';socket.emit('request_snapshot',{});});
  socket.on('disconnect',()=>{$('controller-connection').textContent='Reconnecting…';});
  socket.on('state_snapshot',render);socket.connect();setInterval(timers,100);
})();
