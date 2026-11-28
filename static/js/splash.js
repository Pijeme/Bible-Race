'use strict';
(() => {
  const { $, api, preload } = Race;
  const retainedImages = [];
  let running = false;
  const startup = async () => {
    if (running) return;
    running = true;
    RaceAudio.startSplashMusic();
    $('loading-retry').hidden = true;
    $('splash').classList.remove('failed');
    $('loading-detail').textContent = 'Starting your adventure';
    const backgrounds = ['zone_01_pastures', 'zone_02_wilderness', 'zone_03_mountains', 'zone_04_destination'];
    const total = 1 + 4 + 56 + 6 + 1 + 1 + 1 + 1 + 1;
    let done = 0;
    const progress = () => {
      const percent = Math.floor(done / total * 100);
      $('loading-fill').style.width = percent + '%';
      $('loading-percent').textContent = percent + '%';
      $('loading-track').setAttribute('aria-valuenow', percent);
    };
    const status = text => { $('loading-status').textContent = text; };
    const task = async (label, work) => { status(label); $('loading-detail').textContent = 'Preparing your local game'; await work(); done++; progress(); };
    const images = async (urls, label) => {
      let count = 0;
      status(label);
      // Four bounded workers keep older laptops responsive and avoid request floods.
      let cursor = 0;
      const results = await Promise.allSettled(Array.from({length: Math.min(4, urls.length)}, async () => {
        while (cursor < urls.length) {
          const url = urls[cursor++];
          retainedImages.push(await preload(url));
          done++; count++; progress();
          $('loading-detail').textContent = `${count} of ${urls.length} images decoded`;
        }
      }));
      const failed = results.find(result => result.status === 'rejected');
      if(failed)throw failed.reason;
    };
    progress();
    try {
      await task('Initializing local database…', () => api('/api/init/database', {}));
      await images(backgrounds.map(n => `/static/assets/backgrounds/${n}.webp`), 'Loading four race backgrounds…');
      await images(Race.animals.flatMap(a => Race.poses.map(p => Race.asset(a, p))), 'Loading all 56 character images…');
      await images(['freeze','backward','shield'].flatMap(k => [`/static/assets/powerups/icons/${k}_icon.webp`, `/static/assets/powerups/cards/${k}_card.webp`]), 'Loading power-up artwork…');
      await task('Preparing music and sound effects…', () => RaceAudio.preload());
      await task('Preparing the Bible question bank…', () => api('/api/init/questions', {}));
      await task('Initializing the game engine…', () => api('/api/init/engine', {}));
      await task('Preparing local multiplayer…', () => api('/api/init/multiplayer', {}));
      await task('Ready to play!', async () => {
        retainedImages.push(await preload('/static/assets/ui/home_screen.webp'));
        await api('/api/init/ready', {});
        const config = await api('/api/config');
        await window.startHost(config);
      });
      $('loading-detail').textContent = 'Your adventure is ready';
      $('host-app').hidden = false;
      // Wait for the real bar's CSS transition, not a simulated loading delay.
      const animations = $('loading-fill').getAnimations();
      await Promise.allSettled(animations.map(a => a.finished));
      $('splash').classList.add('splash-fade');
      await Promise.allSettled($('splash').getAnimations().map(a => a.finished));
      $('splash').hidden = true;
      RaceAudio.play('loading_complete');
    } catch (error) {
      $('splash').classList.add('failed');
      status('The adventure could not start');
      $('loading-detail').textContent = error.message;
      $('loading-retry').hidden = false;
    } finally { running = false; }
  };
  $('loading-retry').addEventListener('click', startup);
  document.addEventListener('DOMContentLoaded', startup);
})();
