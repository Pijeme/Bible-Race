'use strict';
window.RaceArena = (() => {
  const { $, esc, asset } = Race;
  const motionLayer=document.createElement('div');
  motionLayer.className='arena-motion-layer';motionLayer.id='arena-motion';motionLayer.setAttribute('aria-hidden','true');
  $('arena').parentElement.append(motionLayer);
  const envs = [
    {name:'Green Pastures',min:0,max:5,file:'zone_01_pastures.webp'},
    {name:'The Wilderness',min:6,max:10,file:'zone_02_wilderness.webp'},
    {name:'Mountain Journey',min:11,max:15,file:'zone_03_mountains.webp'},
    {name:'Promised Destination',min:16,max:20,file:'zone_04_destination.webp'},
  ];
  const guides = [[.075,.985,.375,.625,.20,.80],[.075,.985,.37,.635,.215,.785],[.075,.985,.38,.625,.20,.79],[.245,.985,.405,.595,.19,.81]];
  const colors = ['#2257a6','#aa6718','#597c9e','#ad3e58','#487628','#916927','#794ab3','#397560'];
  function effectIcons(player) {
    const effects = [];
    if (player.frozen) effects.push(['freeze', 'Frozen']);
    if (player.backward > 0) effects.push(['backward', 'Hit by Backward']);
    if (player.shield) effects.push(['shield', 'Shield active']);
    return effects.map(([type, label]) => `<img class="effect-icon" data-effect="${type}" src="${Race.icon(type)}" alt="${label}" title="${label}" draggable="false">`).join('');
  }
  const zoneFor = n => envs.findIndex(e => n >= e.min && n <= e.max);
  const bounds = (i,y) => { const g = guides[i], t = Math.max(0,Math.min(1,(y-g[0])/(g[1]-g[0]))); return [g[2]+(g[4]-g[2])*t,g[3]+(g[5]-g[3])*t]; };
  let room = null, lastKey = null, initialized = false, timers = [], confettiFrame = null, movementZones = null;
  const clearTimers = () => { timers.forEach(clearTimeout); timers = []; };
  const later = (fn, delay) => { timers.push(setTimeout(fn, delay)); };
  const nodes = () => [...$('arena').querySelectorAll('.runner'),...motionLayer.querySelectorAll('.runner')];
  const runnerFor = id => $('arena').querySelector(`.runner[data-id="${id}"]`)||motionLayer.querySelector(`.runner[data-id="${id}"]`);

  function layout(players) {
    if (!room) return;
    if(!Array.isArray(players))players=room.players;
    // The transparent dock reserves the same space even when Preparing hides
    // the question. Measure it so question text never moves the track.
    const dockBottom=$('question-dock').getBoundingClientRect().bottom;
    const rail=$('host-leaderboard').getBoundingClientRect();
    $('arena').querySelectorAll('.zone').forEach(zone => {
      const i = +zone.dataset.zone, env = envs[i], g = guides[i], scene = zone.querySelector('.scene');
      // Cover the viewport without stretching the artwork. Place playable bands
      // inside the visible road, below the shared question and beside standings.
      const w = Math.max(zone.clientWidth,zone.clientHeight*1672/941), h = w*941/1672;
      if (!w || !h) return;
      scene.style.width = `${w}px`; scene.style.height = `${h}px`;
      const rect=zone.getBoundingClientRect(), cropX=(w-zone.clientWidth)/2, cropY=(h-zone.clientHeight)/2;
      const title=zone.querySelector('.zone-title');
      const titleTop=Math.max(8,dockBottom-rect.top+6);
      title.style.top=`${titleTop}px`;
      const top=Math.max(g[0],(cropY+titleTop+title.offsetHeight+12)/h);
      const bottom=Math.min(g[1],(cropY+zone.clientHeight-24)/h);
      const rightEdge=rail.width&&rail.left<rect.right&&rail.right>rect.left?Math.min(rect.width-12,rail.left-rect.left-16):rect.width-12;
      const roadBounds=y=>{
        const [l,r]=bounds(i,y);
        return [Math.max(l*w,cropX+32),Math.min(r*w,cropX+rightEdge)];
      };
      const band = Math.max(.01,bottom-top)/(env.max-env.min+1);
      for(let j=0;j<=env.max-env.min;j++) {
        const level = env.max-j, y = top+band*j, center = y+band*.5, bh = band*h;
        const [left,right] = roadBounds(y), [l] = roadBounds(center);
        const line = scene.querySelector(`.level-guide[data-level="${level}"]`), number = scene.querySelector(`.level-number[data-level="${level}"]`);
        Object.assign(line.style,{left:`${left}px`,top:`${y*h}px`,width:`${Math.max(0,right-left)}px`});
        Object.assign(number.style,{left:`${l-6}px`,top:`${center*h}px`});
        number.style.setProperty('--label',`${Math.max(8,Math.min(15,w*.019))}px`);
        number.style.left=`${Math.max(cropX+number.offsetWidth+6,l-6)}px`;
        const group = players.filter(p=>p.level===level), n=group.length;
        if(!n) continue;
        const depth=.62+.38*((center-g[0])/(g[1]-g[0]));
        const [sl,sr]=roadBounds(y+band*.87), singleAvail=Math.max(10,(sr-sl)*.93);
        const preferred=Math.min(w*.090,bh*.97)*depth;
        const singleUnit=Math.min(preferred,singleAvail/(Math.max(1,n)*.86+.14));
        const two=n>=4 && singleUnit<preferred*.84, groupA=two?Math.ceil(n/2):n;
        group.forEach((p,k)=>{
          const el=scene.querySelector(`.runner[data-id="${p.id}"]`);
          if(!el) return;
          const back=two&&k<groupA, count=two?(back?groupA:n-groupA):n, idx=two?(back?k:k-groupA):k;
          const foot=two?(back?.49:.98):.87, py=y+band*foot;
          const [bl,br]=roadBounds(py), avail=Math.max(10,(br-bl)*.93);
          let unit=Math.min(preferred,avail/(Math.max(1,count)*.86+.14));
          if(two) unit=Math.min(unit,bh*.63*depth);
          unit=Math.max(5,unit);
          let step=count>1?Math.min(unit*(two?1.30:1.13),(avail-unit)/(count-1)):0;
          step=Math.max(0,step);
          const groupWidth=unit+step*(count-1), stagger=two?(back?-1:1)*Math.min(unit*.32,Math.max(0,(avail-groupWidth)/2)):0;
          const x=(bl+br)/2+stagger+(idx-(count-1)/2)*step;
          Object.assign(el.style,{left:`${x-unit/2}px`,top:`${py*h-unit*496/512}px`});
          el.style.setProperty('--unit',`${unit}px`);
          const nameSize=Math.max(7,Math.min(14,unit*.20));
          el.style.setProperty('--name-size',`${nameSize}px`);
          el.style.setProperty('--name-top',`${Math.min(unit*.96,cropY+zone.clientHeight-(py*h-unit*496/512)-(nameSize*1.3+8))}px`);
          el.style.setProperty('--depth',Math.round(py*1000)+(back?0:2));
          el.dataset.layout=two?'staggered':'single'; el.dataset.size=unit.toFixed(2);
        });
      }
    });
  }

  function build(players, zones) {
    const arena=$('arena');
    arena.dataset.count=zones.length;
    arena.querySelectorAll('.zone').forEach(z=>{ if(!zones.includes(+z.dataset.zone)) z.remove(); });
    zones.forEach(i=>{
      let zone=arena.querySelector(`.zone[data-zone="${i}"]`);
      if(!zone) {
        zone=document.createElement('section'); zone.className='zone';zone.dataset.zone=i;
        const e=envs[i];
        zone.innerHTML=`<div class="zone-title"><span>${e.name}</span><small></small></div><div class="scene" style="background-image:url('/static/assets/backgrounds/${e.file}')">${Array.from({length:e.max-e.min+1},(_,j)=>{const n=e.max-j;return `<div class="level-guide" data-level="${n}"></div><div class="level-number ${n===20?'finish':''}" data-level="${n}">${n===0?'START':n===20?'20 ★':n}</div>`;}).join('')}</div>`;
      }
      if(zone.parentElement!==arena){
        const next=[...arena.children].find(z=>+z.dataset.zone>i);
        arena.insertBefore(zone,next||null);
      }
      zone.querySelector('.zone-title small').textContent=['effects','movement'].includes(room.match.phase)?`Movement · ${envs[i].min}–${envs[i].max}`:`${players.filter(p=>zoneFor(p.level)===i).length} racer(s) · ${envs[i].min}–${envs[i].max}`;
    });
    nodes().forEach(n=>{if(!players.some(p=>p.id===n.dataset.id)) n.remove();});
    players.forEach((p,index)=>{
      let el=runnerFor(p.id);
      if(!el){el=document.createElement('div');el.className='runner';el.dataset.id=p.id;el.innerHTML='<img class="runner-sprite" draggable="false"><span class="runner-label"></span><div class="runner-effects"></div>';}
      const scene=arena.querySelector(`.zone[data-zone="${zoneFor(p.level)}"] .scene`);
      if(!el.classList.contains('moving')&&el.parentElement!==scene)scene.append(el);
      el.style.setProperty('--player-color',colors[index]);el.style.setProperty('--delay',`${index*-.38}s`);
      el.querySelector('.runner-label').textContent=p.nickname;
      el.querySelector('.runner-label').classList.toggle('offline',!p.connected);
      el.querySelector('img').alt=`${p.nickname}, ${p.character}, Level ${p.level}`;
      const icons=el.querySelector('.runner-effects');
      const markup=effectIcons(p);
      if(icons.innerHTML!==markup)icons.innerHTML=markup;
      el.classList.toggle('frozen',p.frozen);el.classList.toggle('shielded',p.shield);
      if(p.shield&&!el.querySelector('.shield-bubble')) el.insertAdjacentHTML('beforeend','<div class="shield-bubble"></div>');
      if(!p.shield) el.querySelector('.shield-bubble')?.remove();
      if(p.frozen&&!el.querySelector('.ice-spark')) el.insertAdjacentHTML('beforeend','<span class="ice-spark" style="left:10%;top:10%">❄</span><span class="ice-spark" style="right:5%;top:35%;animation-delay:.5s">❄</span>');
      if(!p.frozen) el.querySelectorAll('.ice-spark').forEach(n=>n.remove());
      const pose=p.frozen?'frozen':'idle';
      if(!el.classList.contains('moving')) el.querySelector('img').src=asset(p.character,pose);
    });
    layout(players);
  }

  function animateMovement(previous,changes,stage) {
    const m=room.match, reduced=matchMedia('(prefers-reduced-motion: reduce)').matches, speed=m.animation_speed;
    const attack=stage==='attack', duration=(attack?1800:2500)/speed;
    nodes().forEach(el=>{
      const p=room.players.find(p=>p.id===el.dataset.id), result=changes.find(r=>r.player_id===p.id), before=previous[p.id], after=el.getBoundingClientRect();
      if(!result||!before) return;
      const image=el.querySelector('.runner-sprite');
      el.classList.add('moving');
      // Cross-environment movement must not be clipped by either scene's bounds.
      const layerRect=motionLayer.getBoundingClientRect();
      el.style.left=`${after.left-layerRect.left}px`;el.style.top=`${after.top-layerRect.top}px`;
      motionLayer.append(el);
      if(!p.frozen){
        if(attack)image.src=asset(p.character,result.backward?'surprised':'idle');
        else if(result.status==='correct'){image.src=asset(p.character,'happy');el.insertAdjacentHTML('beforeend','<span class="sparkles">✦ &nbsp; ✧ &nbsp; ✦</span>');}
        else image.src=asset(p.character,result.status==='wrong'?'sad':'idle');
      }
      const dx=before.left-after.left,dy=before.top-after.top,scale=before.width/Math.max(1,after.width);
      const from=attack?result.from:(m.attacks_applied?result.after_attack:result.from);
      el.dataset.movementPath=JSON.stringify({stage,from,to:result.to});
      if(!reduced&&(from!==result.to||Math.abs(dx)+Math.abs(dy)>1||Math.abs(scale-1)>.02)){
        const base=`translate(${dx}px,${dy}px) scale(${scale})`;
        el.style.transformOrigin='0 0';
        if(attack){
          el.animate([{transform:base,offset:0},{transform:base,offset:.45},{transform:'translate(0,0) scale(1)',offset:1}],{duration,easing:'ease-in-out'});
        }else{
          const bounce=result.status==='correct'?-10:0;
          el.animate([{transform:base,offset:0},{transform:`translate(${dx}px,${dy+bounce}px) scale(${scale})`,offset:.16},{transform:base,offset:.3},{transform:'translate(0,0) scale(1)',offset:1}],{duration,easing:'ease-in-out'});
        }
      }
      if(attack&&result.backward&&!p.frozen)later(()=>{image.src=asset(p.character,'sad');},750/speed);
      else if(!attack&&result.status==='correct'&&!p.frozen){later(()=>{image.src=asset(p.character,'turning');},420/speed);later(()=>{image.src=asset(p.character,'running');},700/speed);}
      later(()=>{el.classList.remove('moving');el.style.transformOrigin='';image.src=asset(p.character,p.frozen?'frozen':'idle');el.querySelector('.sparkles')?.remove();},duration+50/speed);
    });
    later(()=>{build(room.players,[...$('arena').querySelectorAll('.zone')].map(z=>+z.dataset.zone));},duration+80/speed);
  }

  function powerEffects() {
    const m=room.match;
    (m.effects||[]).forEach((fx,index)=>{
      const source=runnerFor(fx.source), target=runnerFor(fx.target);
      if(!source||!target||fx.type==='shield')return;
      const a=source.getBoundingClientRect(),b=target.getBoundingClientRect();
      const dot=document.createElement('div');dot.className=`projectile ${fx.type}`;document.body.append(dot);
      Object.assign(dot.style,{left:`${a.left+a.width/2}px`,top:`${a.top+a.height/2}px`});
      const flight=dot.animate([{transform:'translate(0,0) scale(.5)'},{transform:`translate(${b.left-a.left}px,${b.top-a.top}px) scale(1.3)`}],{duration:500/m.animation_speed,easing:'ease-in',delay:index*35/m.animation_speed});
      flight.onfinish=()=>{
        dot.remove();target.classList.toggle('blocked',fx.blocked);target.insertAdjacentHTML('beforeend','<span class="impact-flash"></span>');
        const player=room.players.find(p=>p.id===fx.target),image=target.querySelector('.runner-sprite');
        if(!fx.blocked&&player){image.src=asset(player.character,'surprised');later(()=>{image.src=asset(player.character,player.frozen?'frozen':player.backward?'sad':'idle');},250/m.animation_speed);}
        later(()=>{target.querySelectorAll('.impact-flash').forEach(e=>e.remove());},700);
      };
      later(()=>dot.remove(),1500);
    });
  }

  function update(nextRoom, replay=false) {
    const m=nextRoom.match,key=`${m.id}:${m.round_id}:${m.phase}`;
    const changed=key!==lastKey, oldRects=Object.fromEntries(nodes().map(el=>[el.dataset.id,el.getBoundingClientRect()]));
    room=nextRoom;
    if(changed){
      clearTimers();
      document.querySelectorAll('.projectile').forEach(el=>{el.getAnimations().forEach(a=>a.cancel());el.remove();});
      nodes().forEach(el=>{el.getAnimations().forEach(a=>a.cancel());el.classList.remove('moving','blocked');el.style.transformOrigin='';el.querySelectorAll('.sparkles,.impact-flash').forEach(e=>e.remove());});
    }
    const finalZones=envs.map((_,i)=>i).filter(i=>room.players.some(p=>zoneFor(p.level)===i));
    const attackPhase=m.phase==='effects'&&m.attacks_applied;
    const moving=attackPhase||m.phase==='movement', changes=attackPhase?(m.attack_movements||[]):(m.results||[]);
    const fromLevel=item=>attackPhase?item.from:(m.attacks_applied?item.after_attack:item.from);
    if(!moving||replay)movementZones=null;
    if(moving&&changed&&initialized&&!replay)movementZones=[...new Set([...finalZones,...changes.map(r=>zoneFor(fromLevel(r)))])].sort();
    const zones=moving&&movementZones?movementZones:finalZones;
    build(room.players,zones);
    if(changed&&initialized&&!replay){
      if(moving){
        animateMovement(oldRects,changes,attackPhase?'attack':'answer');
        const phase=m.phase;
        later(()=>{if(room.match.phase===phase){movementZones=finalZones;build(room.players,finalZones);}},(attackPhase?2000:2650)/m.animation_speed);
      }
      if(m.phase==='effects') powerEffects();
    }
    initialized=true;lastKey=key;
  }

  function confetti() {
    cancelAnimationFrame(confettiFrame);
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const canvas=$('confetti'),ctx=canvas.getContext('2d');
    canvas.width=innerWidth;canvas.height=innerHeight;
    const bits=Array.from({length:130},()=>({x:Math.random()*canvas.width,y:Math.random()*-canvas.height,v:1+Math.random()*3,r:Math.random()*6,a:Math.random()*6,c:['#ffdc54','#87e9ff','#ee8aff','#78eea2','#ff8c86'][Math.floor(Math.random()*5)]}));
    let start=performance.now(),last=start;
    const frame=t=>{
      if($('results-screen').hidden){ctx.clearRect(0,0,canvas.width,canvas.height);return;}
      const dt=Math.min(3,(t-last)/16.7);last=t;ctx.clearRect(0,0,canvas.width,canvas.height);
      bits.forEach(b=>{b.y+=b.v*dt;b.x+=Math.sin(b.a+=.02*dt)*dt;if(b.y>canvas.height)b.y=-20;ctx.save();ctx.translate(b.x,b.y);ctx.rotate(b.a);ctx.fillStyle=b.c;ctx.fillRect(-3,-3,6,b.r+5);ctx.restore();});
      if(t-start<25000)confettiFrame=requestAnimationFrame(frame);else ctx.clearRect(0,0,canvas.width,canvas.height);
    };confettiFrame=requestAnimationFrame(frame);
  }
  const observer=new ResizeObserver(()=>requestAnimationFrame(layout));observer.observe($('arena'));observer.observe($('question-dock'));
  document.addEventListener('fullscreenchange',()=>requestAnimationFrame(layout));
  return {update,layout,confetti,colors,zoneFor,bounds,effectIcons,reset(){clearTimers();motionLayer.replaceChildren();initialized=false;lastKey=null;movementZones=null;}};
})();
