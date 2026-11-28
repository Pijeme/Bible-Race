# Bible Race verification

## Completed on November 27, 2026

### GitHub bank comparison and NIV adaptation

- Retrieved both question files at GitHub commit `75b063a51807357ee3d3c396c98810e1d8475eb4` and verified their Git blob SHA-1 values. The current game's 3,382 questions already exactly matched the upstream base plus its 130 NIV replacements; there was no missing second-bank content.
- Reviewed translation-sensitive wording and choices against the active NIV Thompson Bible in the user's read-only Bible Study database and cross-checked the supplied NIV Thompson EPUB. Adapted **365 questions**, including NIV answer differences and older English in distractors. All revised Scripture references resolved in the supplied NIV text. Questions use NIV-based wording/paraphrases; existing independent-review flags remain explicit.
- Replaced the active JSON and transactionally updated the corresponding SQLite rows: **365 updated, 3,017 unchanged, zero invalid questions and zero duplicate fingerprints**. The 3,382 IDs, stage/category allocations and all five difficulty levels were preserved. Before/after counts for matches, rounds, answers, players and power-ups were identical, and the saved game snapshot was unchanged. SQLite integrity and foreign-key checks passed.
- Backed up the original bank and database to `data/backups/question-bank-20261127-181905/`. The full comparison, source provenance, per-question edits, hashes and migration results are in `data/question_bank_update_report.json`.
- Added transactional replacement, registered-bank change detection, active-match protection, and isolated initialization reports. Automated tests cover these paths plus specific NIV answer regressions. The controlled-clock browser test also loads the actual NIV 1 Corinthians 13:1 question and shows Love rather than Charity while retaining correct wrong-answer movement.
- Final verification: **95 automated tests passed** and the controlled-clock browser suite completed with no JavaScript errors. A final read-only check confirmed that the production database's registered bank hash matches `question bank.json`, all 3,382 questions are enabled, and 365 SQLite source records contain the NIV adaptation provenance.

### Mint interface, wrong-answer movement and Wi-Fi repair

- Applied soft mint question panels (`#DDF5E8`) and player cards (`#BFE8D5`) with dark green text on the host and phone standings. Test-player nicknames now use Ant, Donkey and Lion without QA prefixes.
- Confirmed the saved real match history still deducted levels for wrong answers. Reproduced the visual bug separately: replacing a tall reveal panel with a short movement card shifted the track and made Level 5 -> 4 appear to move upward (about 100 px in the regression). Keeping the revealed question and explanation visible throughout movement stabilizes the road. The regression now verifies downward movement, the 5 -> 4 destination, and unchanged question-panel height. Phones explicitly report the wrong-answer step, including the Level 0 minimum.
- **85 automated tests passed**, including wrong-answer deductions at Start, Level 1, all environment boundaries, and Level 19; firewall repair authorization, CSRF, running-port selection and Windows cancellation/failure handling were checked.
- Controlled-clock browser checks passed for Backward activation, Shield, Freeze, wrong-answer movement, persistent phone warnings and mixed questions. Repair button completion/cancellation were mocked in browser QA to avoid repeated elevation prompts.
- The eight-controller browser suite passed again with mint styling at 1024, 1366, 1440 and 1920 pixel widths, with no external requests, JavaScript errors or unexpected HTTP failures.
- Applied and independently read back the real Windows rule `BibleRace-LAN-TCP-8765`: enabled inbound Allow, TCP 8765, RemoteAddress LocalSubnet, Public/Private profiles. No router settings, existing Python rules or global firewall profiles were changed. The scoped rule does not prove that a physical phone can reach the laptop; router isolation and the phone's selected network remain outside the automated verification.
- Added the operator-only **Repair laptop Wi-Fi access** action with Windows administrator approval, phone-test feedback, and a direct hotspot fallback. It always uses the running server port and does not accept a port or command from a client request.

### Applied race interface redesign

- Implemented the top question overlay and right-side circular avatar/name/Level N standings in the running interface. The earlier `designs/ui-concept.png` remains a concept, not an application screenshot.
- Backgrounds fill each environment panel proportionally. One shared question stays above all panels. Browser geometry checks verified that racers, name labels and level markers remain visible outside the question and standings.
- Phone controllers show all joined racers and answer choices without the question or explanation. Frozen players see disabled choices and a notice. Backward warnings remain visible.
- Re-ran the 71 automated tests, controlled-clock power-up browser checks and eight-controller browser suite successfully. Tested Start, Levels 1/5/19 and one through four environments at 1440x900; crowded/split layouts also passed at 1024x768, 1366x768 and 1920x1080. No external requests or JavaScript errors were recorded.
- Actual application captures: `test-results/game-question.png`, `test-results/ui-phone-answers.png`, and `test-results/layout-split.png`. Reports: `test-results/browser_report.json` and `test-results/powerup_report.json`.
- Tests used isolated databases; the player's match history was preserved. Physical phone Wi-Fi access remains unverified. This redesign run tested Chrome; the existing native-window test report predates the redesign.
- Restart the desktop application and refresh controller pages to load this update. Versioned CSS/JS URLs and revalidated responses prevent refreshed clients from retaining an older interface.

### Engine, server and assets

- Python 3.14 / Windows: **71 automated tests passed** in the final engine/server/artwork/network/question-order run.
- Both two-player and eight-player engine matches played through 20 correct rounds and reached shared victory at Level 20.
- Correct/wrong movement, minimum position, unanswered policy, unique nonrepeating questions and exhausted-pool completion were exercised.
- Shield blocked several simultaneous attacks; Freeze and cumulative Backward stacked; frozen players could not answer and were not penalized as unanswered; all-frozen rounds advanced.
- Repeated, stale, invalid and late actions were rejected. Concurrent character claims admitted only one winner. Concurrent timer ticks resolved a round once.
- Timeout finalization and each tie-breaking level were tested. Replay reset inventories and positions.
- Restored SQLite snapshots retained accepted answers, position, inventory and player identity. Simulated persistence failure rolled back in-memory state.
- Local operator authorization, CSRF protection, controller reconnection, host refresh and chat rate limiting were tested.
- JSON and CSV import validation, contradictory correct-answer fields, and duplicate reporting were tested.
- The supplied bank imported **3,382 questions; zero invalid rows and zero duplicates**.
- All **68 runtime WebP images** were generated/retained and loaded: 56 poses, four backgrounds, six power-up images, home and splash. Original artwork was preserved.

## Browser checks

The installed Google Chrome browser ran headlessly against a separate test database, using eight isolated mobile-sized browser contexts.

- Splash initialization failure was injected; the error displayed, Retry worked, measured progress advanced, and the home screen appeared only after 100% and a fade.
- The opaque dark-blue panel covered the original illustrated loading section.
- Home artwork and transparent buttons retained correct proportions at 1920×1080, 1366×768 and 1024×768.
- Eight controllers joined, selected exclusive animals, became ready and started a match.
- Chat containing HTML rendered as text without executing markup.
- A live round exercised Shield against simultaneous Freeze/Backward attacks, a different player's Freeze plus two Backward attacks, answer locking, reveal and movement.
- Phone refresh retained the player's identity and inventory. Host refresh retained the room.
- Results displayed eight players.
- Play Again reset the existing players, Return to Waiting Room reset readiness, all six tutorial cards opened, and cancel/exit confirmations worked. Shared-victory portraits were checked to stay inside the viewport.
- Scene geometry was checked with eight racers at Start, Level 1, Level 5 and Level 19, plus two, three and four occupied environments. Every scene retained the background ratio.
- No uncaught JavaScript exceptions, unexpected HTTP failures or application requests to external hosts occurred in that run.
- Browser screenshots revealed repeated environment fades and clipped bottom-row names; these were corrected and are included in final regression verification.
- The verified-process shutdown utility successfully stopped the isolated QA server. Dependency validation (`pip check`) found no broken requirements.

Screenshots and the machine-readable browser report are in `test-results/`.

## Desktop window and connection setup update

- The normal launcher opens a dedicated pywebview / Microsoft Edge WebView2 desktop window. Phones retain their browser controllers. No browser tab or address bar is used for the host.
- A real embedded WebView2 QA instance completed initialization, the new Host Game network prompt, adapter selection, a two-player start with six empty character slots, native fullscreen toggling, gameplay/results, and Exit Game closure. Native renderer control ran through a separate local QA-only debugging port; the normal game does not enable it. No uncaught JavaScript errors occurred.
- The eight-controller browser regression also passed with the new Wi-Fi/hotspot prompt. Dialog screenshots are `test-results/network-wifi.png` and `test-results/network-hotspot.png`; the native test report is `test-results/native_report.json`.
- Adapter tests verified that existing Wi-Fi is selected even when a hotspot is active, disconnected/loopback interfaces are ignored, and missing hotspots do not produce a usable join address.
- Network configuration requires the local operator session and CSRF token. Arbitrary remote addresses and mismatched adapter/mode selections are rejected. The selected address persists and updates the join URL/QR code.
- The fixed Windows Mobile Hotspot settings URI was verified with a mocked operating-system launcher. No automated test changed the laptop's hotspot switch or firewall settings.
- The two-player minimum was checked through the socket server and the native interface; one player cannot start, and eight slots need not be filled. Joined players still press Ready.

## Backward power-up and question selection update

- Existing saved match history confirmed that Backward penalties were being applied by the server. The presentation merged attacks with answer movement, hiding a backward step when a correct answer cancelled it out; brief attack warnings also disappeared before the player answered.
- Phone warnings now identify the Backward attacker and stay visible through effects, question answering, reveal and movement. Freeze plus Backward shows both statuses. Shield shows an explicit blocked-attack message with no penalty. Warnings clear in the next round.
- Backward positions update and animate during activation, immediately after the five-second selection window and before the question. The later movement stage applies only the answer. A motion overlay prevents clipping across environment boundaries. Reconnects and phase transitions do not replay attacks.
- A real Socket.IO browser regression with three isolated controllers verified **6 → 5 during activation**, followed by **5 → 6 for a correct answer**, persistent warnings, Shield blocking, Freeze plus Backward, and five distinct questions covering all five difficulties. It also verified there is no Skip button and leaving a choice empty preserves power-ups. No uncaught browser JavaScript errors occurred. Report: `test-results/powerup_report.json`; screenshots: `backward-warning.png`, `backward-and-freeze-warning.png`, `backward-activation-movement.png`, `backward-answer-movement.png`.
- Ordering tests cover ten randomized seeds, all-difficulty blocks, unique IDs, repeated-wording/fact suppression, unseen/least-recent priority, persistent history after restore, and category-filter validation. Existing restricted difficulty settings cannot restrict the new mixed-difficulty matches.
- The production question bank and match history were preserved. Browser tests used a separate timestamped database and a controlled server clock; they were not physical-phone tests.

## Shared Wi-Fi diagnostics

- Read-only inspection found the laptop on shared Wi-Fi with enabled Public-profile Allow rules for its actual Python and Pythonw executables. No firewall or router settings were changed.
- The in-game setup now displays the actual Windows Wi-Fi network name. Saved stale or mismatched hotspot/Wi-Fi addresses no longer override the currently available matching interface.
- The connection test QR opens a simple phone page independently of room entry and Socket.IO. Operator-only polling distinguishes laptop-side listening from a genuine remote phone visit. Local laptop visits do not count, probes are separate for each adapter, and arbitrary probe target addresses are rejected.
- Unit tests simulate a remote phone visit and verify confirmation, authorization, and per-adapter separation. The real browser test verified that the server responds on the laptop’s selected Wi-Fi LAN address and the test QR PNG loads. **Physical phone access on the household Wi-Fi remains unconfirmed.**

## Physical checks still needed

No physical Android/iPhone or eight-phone Mobile Hotspot test has been performed. Mobile viewport emulation is not a substitute for those devices. No projector/LED-wall hardware or actual upstream-internet disconnection was tested. The complete end-to-end game should be tried on the intended laptop, hotspot and phones before an event.

Known presentation choices: the owner approved retaining five side/diagonal running poses; the operator enables Mobile Hotspot in Windows Settings when using that mode. The dedicated desktop window supports native fullscreen. The supplied question bank's editorial accuracy was not independently reviewed.

## Approved audio integration — 28 November 2026

- Exported 62 approved effects and four supplied music tracks to the runtime asset directory. Removed animal reactions and character sad/surprised sounds. Originals and review decisions are preserved.
- The full Python regression suite passed: **108 tests**. Audio checks cover offline paths, missing removed reactions, audience routing, 25% music defaults, bundled files and HTTP range streaming to controllers.
- Chrome with three isolated mobile controllers verified first-gesture activation, personal answer/selection sounds, private power-up selection staying off the host, attack audio on affected devices, silence on uninvolved phones, and repeated snapshots producing no duplicate attack/celebration sounds.
- Music continued across rounds; seeking to actual track ends verified BG Music 1 → 2 → 3 → 1. Mute/unmute and freeze release were checked. Network interception allowed only the local server; no external requests or uncaught JavaScript errors occurred.
- Extended browser checks verified Shield blocks use the blocked cue without the Backward impact, a successful Backward attack plays impact/slide, countdowns cancel on phase changes, final victory plays once, reconnecting does not replay old results, and a failed audio asset does not block startup.
- Settings now includes separate background music/effects sliders, synchronized with the quick sound panel. Browser checks verified immediate updates, persistence after reload, reset to defaults, and independent phone/effects volume through the labeled mobile Sound button. How to Play was checked for the three-miss penalty, nonconsecutive five-correct refresh, question modes, five-second power-up choices and sound controls.
- `tests/audio_browser_check.py` uses an isolated timestamped database and controlled clock. Physical iPhone/iPad audio, OS silent-mode behavior and speaker balance still need listening on the intended devices.

## Field fixes — 28 November 2026

- The latest recorded game contained the Daniel lions-den fact in rounds 3 and 16 under different IDs. Linked the quiz-book question to the existing study variants' fact key. No question wording, answer, reference or match history was changed. Added regression tests for those three variants, duplicate/stale saved queues, and safe exhaustion when only repeated facts remain.
- Added repeat protection at question draw time as well as match-order construction, including restored queues created before updated equivalence metadata. The full Python suite passed **111 tests**; the final audio/question-focused run passed **27 tests**.
- Mobile preloading fetches files without constructing an audio device. Context creation, resume and warm-up occur from a tap; the enabled indicator follows actual context state. Suspended/interrupted audio can resume, and supported mobile audio-session APIs use media playback. Phones no longer attach an empty media element to their effects graph.
- Added **Play laptop music / Stop music check** to the phone waiting room. It plays the same menu track as the host, stops on game start, and reports playback failures. Mobile tap, preparing countdown, question countdown and time-up cues are enabled; countdowns can be muted per phone.
- Three controller contexts were tested through the laptop's LAN HTTP origin with a strict gesture-only AudioContext wrapper. Verified no phone context is created during preload, true-gesture activation, suspended-context recovery, native music-check playback, automatic stop at start, phone click/timer/time-up effects, independent countdown settings, attacks, results, reloads and missing files. These remain browser tests rather than physical phone speaker checks.
- The second-screen move now uses consistent Windows monitor rectangles and an atomic native GUI-thread placement, fitting the restored window entirely inside the target before fullscreen. An isolated hidden Edge WebView2 window was tested against the two actual connected displays: it filled the external **1600 × 900** display and remained there when selected again. The production game window was not touched. Reproduce using `tests/display_check.py` with a connected extended display.
- Added a compact mobile **Next refill — X/5 correct** counter directly below the power-ups. Browser checks verified 0/5, 1/5 and 4/5 progress, followed by 0/5 plus a restored power-up on the fifth correct answer. Inventory DOM updates only when its state changes, so repeated snapshots do not restart the existing icon shine.
- Removed the mobile waiting-room music check after successful device use. Browser QA verifies that the panel is absent, phones do not preload the menu track, and ordinary Ready taps still resume suspended audio. Effects, taps, timers, volume and mute controls continue to work.
- Hotspot setup now contains only hotspot-specific instructions and controls. Wi-Fi repair, connection tests, network-name display and Wi-Fi troubleshooting appear only under shared Wi-Fi; polling and repair handlers also require that mode. Browser QA verified no Wi-Fi wording is visible in the hotspot details, the refresh action reads Refresh hotspot, and shared Wi-Fi diagnostics remain available. Screenshots: `network-hotspot-clean.png` and `phone-lobby-clean.png` in `test-results/`.

## Splash music activation — 28 November 2026

- Menu music is requested when splash initialization begins, independently of artwork/database tasks. The native launcher enables autoplay for its WebView2 process, preserving unrelated browser options. Music continues across splash/home, and saved mute/volume settings remain effective.
- `tests/splash_audio_check.py` verified the actual isolated WebView2 app playing music at **0% loading progress**, with the database task held and no host click sent. It verified playback continued through initialization and saved mute prevented autoplay. CDP evaluations explicitly disable injected user gestures; the app's gesture-received flag remained false. Report: `test-results/splash_audio_report.json`.
- The browser regression uses gesture-required Chromium, verifies the splash Enable music fallback starts playback while initialization is held, then completes the existing three-controller LAN checks for timers, attacks, audio settings, refill progress, results and reconnects.
- **112 Python tests passed**, including preservation of unrelated WebView2 arguments and idempotent autoplay configuration. A separate hidden test database/profile was used; the production game was not restarted or changed during verification.

## Restored menus, screen fitting and hotspot count ? 28 November 2026

- Restored the established results, waiting-room and menu layouts. Phone waiting room contains the player card, Ready button, inline character selection and chat on the same page; phone results contains the result card and all standings together. Settings and instructions retain their card layouts. Fit adjustments use dimensions and spacing, with proportional shrinking for overflowing menus. No new tabs or instruction pages remain.
- Final standings have natural row heights and a larger celebration portrait. A dedicated two-player check verifies rows stay below 70px, preventing the stretched table in the reported screenshot. Mobile game layout, roster, answer arrangement, power-ups, timers and attack presentation were preserved from the preceding change.
- Mobile editable fields have a 16px font and retain user pinch zoom. Browser checks verify the nickname field's computed size and a scale of 1 when focused. Physical iOS keyboard/toolbar behavior still needs confirmation on an intended phone.
- Added an operator-only, uncached HTTP endpoint backed by a three-second Windows status cache. Mobile Hotspot setup polls it every four seconds, displays the actual OS client count/capacity, hides it in shared Wi-Fi mode, and stops polling on close/back/continue. Windows' read-only tethering ClientCount API includes devices that have not joined the game. Unknown/errors/timeouts remain distinct from zero connected devices. A real read on this laptop returned hotspot On, 1 connected device and capacity 8; no network setting was changed.
- `tests/layout_browser_check.py` passed **98 viewport checks** using an isolated database and controlled clock. Desktop sizes: 1024?600, 1366?640 and 1920?1080; the final two-player screenshot is 1536?864. Mobile sizes: 320?480, 360?600, 390?650, 430?800 and 720?360. Covered original menus, inline character selection, all standings, normal/frozen long answers, notification dismissal and answer overlap, live hotspot 0?3 updates, unknown-count feedback and Wi-Fi hiding. No uncaught JavaScript errors. Report: `test-results/screen-fit/report.json`.
- **122 Python tests passed**, including hotspot read validation, unavailable/timeout handling, operator access and cache refresh. Used `--basetemp=test-results/pytest-hotspot-layout -p no:cacheprovider` to avoid the sandbox account's inaccessible shared pytest temporary/cache folders.
- Actual rendered screenshots: `test-results/screen-fit/mobile-waiting-original.png`, `mobile-join-original.png`, `host-results-two-players.png` and `hotspot-connected-count.png`. No production match or question data was changed during testing.

## Square join cards and keyboard overlay ? 28 November 2026

- Join-screen character cards now maintain a 1:1 aspect ratio. Sizing considers both remaining height and width; portrait uses four columns and short landscape uses one row of eight. Portrait sizes and name labels fit inside the cards, including space for taken-character labels. Mobile game and waiting-room layouts were not changed.
- Removed the keyboard-triggered rules that hid the character grid and headings. Room-code/nickname focus preserves the join page's pre-keyboard height while the OS keyboard overlays the lower area. Input font size remains at least 16px and pinch zoom stays enabled.
- Extended the existing isolated browser layout check to verify square card bounds/content across five phone sizes. A controlled VisualViewport shrink from 650px to 330px while the nickname field is focused verifies that all eight avatars remain visible in the DOM, their geometry remains unchanged, and the page retains its 650px height. This tests layout behavior; a physical iPhone keyboard remains a device check.

## Full-body frozen avatar and attacker notification ? 28 November 2026

- Only frozen mobile controllers show a large icy character panel covering the upper player/power-up area. The timer retains its original layout coordinates and paints in front. The artwork is absolutely constrained within that area with contain sizing, reserving space above the timer for the character's feet. An active notification gets its own space; when it dismisses, the image expands within the same fixed panel.
- Freeze notifications identify the successful attacker by name, including multiple attackers. Names are inserted as text, preserving safe rendering of player-supplied nicknames. Existing four-second dismissal, no reopening on later snapshots, disabled answers and thaw behavior remain.
- Browser checks cover two- and eight-player frozen layouts, unchanged timer bounds, full-body image bounds/contain sizing, notification attacker name, and no overlap with answers in portrait or landscape. Normal mobile game, join/waiting screens, Backward presentation and laptop layouts are unchanged by this update. Screenshots: `test-results/screen-fit/mobile-2-frozen-large.png` and `mobile-8-frozen-large.png`.
