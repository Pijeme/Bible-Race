'use strict';
window.RaceLayout = (() => {
  const $ = id => document.getElementById(id);
  let frame = 0;
  let joinTypingViewport = null;
  let lastViewport = {width: window.visualViewport?.width || innerWidth, height: window.visualViewport?.height || innerHeight};
  for (const id of ['settings-screen','tutorial-screen']) {
    const screen = $(id);
    if (!screen) continue;
    const content = document.createElement('div'); content.className = 'menu-content';
    while(screen.firstChild) content.append(screen.firstChild);
    screen.append(content);
  }
  function fitMenu(content, available, widen = true) {
    if (!content || !content.checkVisibility()) return;
    content.style.zoom = '1';
    if (widen) content.style.width = '100%';
    const natural = content.scrollHeight;
    const scale = Math.min(1, Math.max(0,available) / Math.max(1,natural));
    content.style.zoom = String(scale);
  }
  function fitMenus() {
    for (const content of document.querySelectorAll('.menu-content,.results-content')) {
      const screen=content.parentElement, style=getComputedStyle(screen);
      fitMenu(content, screen.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom));
    }
    fitMenu($('network-dialog'), (window.visualViewport?.height || innerHeight) - 20, false);
    const results=$('phone-results');
    if(results)fitMenu(results, results.parentElement.clientHeight, false);
  }
  function viewport() {
    const visual = window.visualViewport;
    const height = visual?.height || innerHeight, width = visual?.width || innerWidth;
    const typingInJoin = $('controller-join')?.checkVisibility() && $('join-form')?.contains(document.activeElement) && document.activeElement.matches('input');
    if (typingInJoin) {
      if (!joinTypingViewport) joinTypingViewport = {width, height: lastViewport.width === width ? lastViewport.height : Math.max(height,innerHeight)};
      else if (Math.abs(joinTypingViewport.width-width)>1) joinTypingViewport = {width, height: Math.max(height,innerHeight)};
    } else { joinTypingViewport = null; lastViewport = {width,height}; }
    // Keep the join page in place: the OS keyboard may cover avatars, but
    // focusing a field must not remove or collapse the character picker.
    document.documentElement.style.setProperty('--app-height', `${joinTypingViewport?.height || height}px`);
    document.documentElement.style.setProperty('--app-width', `${width}px`);
    fitMenus();
    fitPicker();
    fitFrozenAvatar();
    fitAnswers();
  }
  function fitFrozenAvatar() {
    const game=$('controller-game'), hero=game?.querySelector('.phone-freeze-badge');
    if(!hero || !game.checkVisibility())return;
    const area=game.getBoundingClientRect(), roster=$('phone-players').getBoundingClientRect();
    const timer=game.querySelector('.controller-round').getBoundingClientRect();
    const warning=$('phone-attack-warning');
    const notice=warning.hidden?null:warning.getBoundingClientRect();
    const noticeOverlaps=notice&&Math.min(notice.right,roster.right)>Math.max(notice.left,roster.left);
    hero.style.width=`${roster.width}px`;
    hero.style.height=`${Math.max(0,timer.bottom-area.top)}px`;
    hero.style.setProperty('--freeze-image-top',`${noticeOverlaps?Math.max(8,notice.bottom-area.top+6):8}px`);
    hero.style.setProperty('--freeze-image-bottom',`${Math.max(4,timer.height*.22)}px`);
  }
  function fitPicker() {
    const join=$('controller-join'), form=$('join-form'), gallery=$('character-gallery');
    if (!join?.checkVisibility() || !gallery.children.length) return;
    const outerHeight = node => {
      const style=getComputedStyle(node);
      return node.offsetHeight + parseFloat(style.marginTop) + parseFloat(style.marginBottom);
    };
    const occupied = [...join.children].filter(node=>node!==form).reduce((sum,node)=>sum+outerHeight(node),0)
      + [...form.children].filter(node=>node!==gallery).reduce((sum,node)=>sum+outerHeight(node),0)
      + parseFloat(getComputedStyle(join).gap)*(join.children.length-1)
      + parseFloat(getComputedStyle(form).gap)*(form.children.length-1);
    const gap=parseFloat(getComputedStyle(gallery).gap);
    const appHeight=parseFloat(document.documentElement.style.getPropertyValue('--app-height'));
    const columns=form.clientWidth>appHeight && appHeight<=500 ? 8 : 4;
    const rows=Math.ceil(gallery.children.length/columns);
    const size=Math.max(1,Math.floor(Math.min((form.clientWidth-gap*(columns-1))/columns,(join.clientHeight-occupied-gap*(rows-1))/rows)));
    gallery.style.setProperty('--picker-tile',`${size}px`);
    gallery.style.gridTemplateColumns=`repeat(${columns},minmax(0,1fr))`;
    gallery.style.gridTemplateRows=`repeat(${rows},minmax(0,1fr))`;
    gallery.style.width=`${size*columns+gap*(columns-1)}px`;
    gallery.style.height=`${size*rows+gap*(rows-1)}px`;
  }
  function fitAnswers() {
    const content = $('phone-content'), answers = content?.querySelector('.phone-answers');
    if (!answers || !content.clientHeight) return;
    const reveal = content.querySelector('.phone-reveal');
    const available = Math.max(60, content.clientHeight - (reveal?.offsetHeight || 0) - (reveal ? 5 : 0));
    const buttons = [...answers.children];
    const min = (window.visualViewport?.height || innerHeight) < 540 ? 36 : 44;
    const measure = columns => {
      answers.style.gridTemplateColumns = `repeat(${columns}, minmax(0,1fr))`;
      const rows = [];
      for (let i = 0; i < buttons.length; i += columns) {
        rows.push(Math.max(min, ...buttons.slice(i, i + columns).map(button => {
          const text = button.lastElementChild;
          return text.scrollHeight + 14;
        })));
      }
      return {rows, needed: rows.reduce((sum, n) => sum + n, 0) + (rows.length - 1) * 5};
    };
    answers.style.fontSize = ''; answers.style.gridTemplateRows = '';
    let chosen, columns;
    const choose = () => {
      const single = measure(1), pair = measure(2);
      columns = single.needed <= available || single.needed <= pair.needed ? 1 : 2;
      chosen = columns === 1 ? single : pair;
    };
    choose();
    for (let size = 14; chosen.needed > available && size >= 11; size--) {
      answers.style.fontSize = `${size}px`; choose();
    }
    answers.style.gridTemplateColumns = `repeat(${columns}, minmax(0,1fr))`;
    answers.style.gridTemplateRows = chosen.rows.map(n => `minmax(${n}px,1fr)`).join(' ');
  }
  function schedule() { cancelAnimationFrame(frame); frame = requestAnimationFrame(viewport); }
  $('change-character')?.addEventListener('toggle', schedule);
  $('network-test')?.addEventListener('toggle', schedule);
  new ResizeObserver(schedule).observe(document.body);
  window.visualViewport?.addEventListener('resize', schedule);
  window.visualViewport?.addEventListener('scroll', schedule);
  window.addEventListener('resize', schedule);
  document.addEventListener('focusin', schedule); document.addEventListener('focusout', schedule);
  viewport();
  return {schedule, tutorial: schedule, phoneResults: schedule, network: schedule};
})();
