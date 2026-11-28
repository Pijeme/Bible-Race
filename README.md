# BIBLE RACE

**Those Who Endure Shall Win · Matthew 24:13**

An offline, simultaneous-answer Bible quiz race for **2–8 players**. The Windows laptop runs the server, SQLite database, timers and main race display. Phones on the same local network use their browsers as controllers. No online account is required.

## Start playing

Complete the first-time setup below, then double-click **`start_game.bat`** to open **BIBLE RACE in its own desktop window**. The local server runs with that window. Launching it again focuses the existing game window.

On another Windows installation:

1. Install **Python 3.14** with Python added to PATH. These exact dependency versions were tested with Python 3.14; use that version for the packaged requirements.
2. Run `setup.bat` once while connected to the internet. It installs Python dependencies, prepares local artwork and imports `question bank.json`.
3. Ensure the **Microsoft Edge WebView2 Runtime** is installed. It is already present on the development laptop. [Microsoft's WebView2 page](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) provides the installer for another computer.
4. Run `start_game.bat` for normal play. Normal startup performs **no downloads**.

The operator screen shows the supplied splash artwork immediately after the local server opens. The desktop app starts menu music during splash loading, as soon as the local audio manifest and media are available, and keeps it playing into the home screen. Saved mute and volume settings are respected. The loading bar counts completed tasks: database initialization, four decoded backgrounds, 56 decoded character poses, six power-up images, audio preparation, question-bank preparation, engine initialization, multiplayer setup and readiness. It reaches 100% only after all tasks succeed. Failed tasks show an error and a Retry button. The illustrated loading area is fully covered by an opaque dark-blue panel. The home screen fades in after successful initialization.

The home artwork and splash retain their original 1672:941 proportions, approximately 16:9. The desktop window opens maximized. Use **Fullscreen** or **F11** to toggle native fullscreen. Phones continue to use their mobile browsers as controllers.

## Host a race

1. Select **Host Game**. A pop-up asks whether the phones and laptop are connected to the same Wi-Fi.
2. If **Yes**, select the laptop's current Wi-Fi connection and continue. You can use an existing router or access point; a laptop connected by Ethernet to the same local network also works.
3. If **No**, choose **Open Mobile Hotspot settings**. Windows opens its Mobile Hotspot page. Turn the hotspot on, connect every phone using the hotspot name/password shown there, return to the game and press **Refresh hotspot**. Once the hotspot is detected, continue. This option contains only hotspot setup; connection tests and repair tools appear only in the shared Wi-Fi option. The app opens the settings page; the Windows hotspot switch remains under your control.
4. The waiting room shows a QR code, controller URL and six-character room code. Scan the QR code on each phone, enter a nickname, select an available animal and press **Join the Race**.
5. Players press **I'm Ready!** The host can start once two connected players are ready. If anyone else is unready or disconnected, the host must confirm their removal before starting.
6. Keep the laptop display visible to everyone. The host shows **Preparing** with a countdown before each question. The question and choices then appear in a compact strip below the top bar. Phones show answer choices, the timer, player standings, and power-up controls.

Race artwork fills the window with its original proportions; decorative edges can be cropped to fit. Standings float on the right and show **Level N**. When racers occupy multiple environments, a single question panel stays in the same position above the backgrounds. Racers and level markers fit the visible road below the question and beside standings. Frozen phones retain disabled answer choices and show a notice.

After installing interface updates, close the game window, reopen `start_game.bat`, and refresh the controller page on each phone. CSS and JavaScript URLs include a file revision so refreshed controllers receive the current design.

The question strip and player cards use mint backgrounds with dark green text. The strip uses two rows when long answer choices need more room. During the reveal, the question strip disappears and comic panels show the correct racers, the answer letter, explanation and reference. Wrong answers move back one level, stopping at Level 0. The phone shows both levels.

If a phone cannot open the shared Wi-Fi page, use **Host Game > Yes, use our Wi-Fi > Repair laptop Wi-Fi access**. Approve the Windows administrator prompt. The repair creates or updates only `BibleRace-LAN-TCP-<port>`, allowing TCP on the current game port from `LocalSubnet` on Public/Private profiles. It does not change router settings or disable the firewall. Scan **Phone won't connect? Test the connection** afterward; a laptop self-check alone cannot confirm phone access. If the phone still cannot open the test page, check that it uses the displayed Wi-Fi name (not guest Wi-Fi), and check router/AP device isolation or use **Phone still cannot connect? Use the laptop hotspot**. For hotspot play, keep phones connected even if they report no internet.

The game works on shared Wi-Fi without internet if every device can reach the laptop directly. Guest/public Wi-Fi may isolate devices; if phones cannot reach the laptop, use the hotspot instead. The pop-up helps select a connection; it cannot inspect which Wi-Fi every phone is using before the phones have joined.

The standard port is **8765**. The desktop window connects privately through `127.0.0.1`; phones must use the displayed **LAN address**, not `localhost` or `127.0.0.1`. The connection pop-up selects the existing Wi-Fi adapter for **Yes**, or the active hotspot adapter for **No**, and updates the QR code accordingly. Disconnected adapters are excluded. The active server address is detected rather than hard-coded. Use **Connection setup** in the lobby to change connection, or **Settings → Local multiplayer** for manual correction. Changing the port requires a server restart.

The desktop window retains a private local operator session. Opening the LAN URL never grants host controls. Closing the desktop window asks for confirmation and stops its game server; reopen it with `start_game.bat` to restore saved state. Each phone retains a private reconnect token in browser storage; use the same browser and URL to reconnect.

## Rules

- Everyone starts at **Level 0**; the finish is **Level 20**.
- Correct answer: **+1**. Wrong answer: **−1**. Positions stay between 0 and 20.
- All racers receive the same question and identically shuffled choices. On your phone, tap a different choice to change your answer while the timer is running. The game scores your last saved choice when time runs out, even if everyone answered early.
- A match lasts at most **30 minutes**, followed by the current answer reveal and movement. The standard question timer is **20 seconds**.
- Each round starts with exactly **five seconds** to lock one power-up. To save your power-ups, simply let the countdown finish without selecting anything. There is no Skip button. All choices resolve together, independently of network arrival order.
- Each player starts with one Freeze, one Backward and one Shield. Every five correct answers restores one randomly chosen spent power-up. Players can hold one of each type. The mobile **Next refill: 1/5 correct** counter sits below the power-ups, tracks total correct answers toward the next five-answer milestone and resets to 0/5 after each milestone.
- **Freeze:** the opponent cannot answer one question; no normal answer movement or unanswered penalty for that question.
- **Backward:** when the five-second selection window closes, activate Shields, resolve all attacks simultaneously, and immediately subtract one level for each unblocked Backward hit. Animate this before revealing the question. The upcoming question starts from the penalized level. At answer resolution, apply only the normal answer movement; never subtract the attack again.
- A Backward hit shows a persistent phone warning naming the attacker, plus the attack and answer movement separately. For example, a racer at Level 6 who is attacked and answers correctly follows **6 → 5 → 6**. A hit at Start cannot move below Level 0. Shield blocks the penalty and displays a blocked-attack message.
- **Shield:** blocks **every** incoming Freeze and Backward attack that round. All selected power-ups are consumed, including blocked attacks and an unused Shield.
- Every third eligible unanswered question moves the racer back one level, down to a minimum of Level 0. The phone counter resets after each penalty. Total unanswered questions still count for tie-breaking.
- Final ranking uses **highest level → most correct answers → fewest unanswered eligible questions → shared victory**. Response speed is never a tie-breaker.
- First to Level 20 wins after the full round resolves. If time expires, finalize only accepted answers. A power-up selection window interrupted by the match deadline does not start another question or consume pending choices.
- Questions never repeat within a match. If the selected question pool runs out, the match finishes with final standings and clearly reports that reason.
- In the moderator's waiting room, choose **New Believers** for Beginner questions (Level 1), **Sunday School Teacher** for Beginner through Advanced (Levels 1–3), or **Pastor** for all levels. New rooms default to Pastor. Question order is randomized in balanced blocks across the selected levels. Category filters must include questions from each level in the selected mode.
- Play history persists across matches. Within each difficulty, unseen questions/facts are prioritized, followed by the least recently played when that difficulty's fresh pool is exhausted. The supplied export's repetition keys also prevent differently worded versions of the same supplied fact from appearing in one match. Starting a new match does not erase question history; queued questions that were never drawn are not marked used.

The host can end a match early using **End match** and confirmation. After a race, **Rematch** starts a new race with the same connected players. **Back to Waiting Room** returns players and character selections to the lobby, resets readiness and clears chat so new players can fill available spaces. Starting the next race resets scores, timers and inventories.

## Questions and local data

The active **`question bank.json`** contains **3,382 questions** and is synchronized with the dedicated **`data/bible_race.db`** database. The importer retains the correct answer, explanation, category, stage/difficulty, reference and source/review information. Import validation checks structure and consistency; it does not independently verify biblical/editorial accuracy.

On November 27, 2026, the existing bank was compared with `Pijeme/district4-tool` commit `75b063a51807357ee3d3c396c98810e1d8475eb4`. It already contained the exact result of merging `heavens_millionaire_questions.json` with `heavens_millionaire_niv_replacements.json`. The second file replaces 130 verse questions and does not add 130 more questions. Verified original source files are archived in `data/question_sources/`.

The Bible Race NIV update then adapted **365 translation-sensitive quiz questions** against the user-supplied NIV Thompson Chain-Reference Bible, including correct-answer differences such as charity/love, steel/bronze and wounds/choice morsels. The update changes questions, choices and explanations together, preserves IDs and all five difficulty levels, and uses NIV-based questions and paraphrases rather than presenting every prompt as a verbatim NIV quotation. Independent editorial review remains pending. See `data/question_bank_update_report.json` for the complete before/after audit and backup location.

To replace an edited JSON bank, stop the game, back up the bank and database, then run `tools/manage.py replace-questions "question bank.json"` using the virtual-environment Python. This validates the entire bank before a transactional update, updates existing IDs, and retains disabled historical rows for removed IDs. It refuses to replace an active match's questions. Once registered, a changed bank file is detected at startup; synchronization is deferred if a saved match is still playing. `import-questions` remains an append-only importer for additional banks.

Bible Race does not read or modify the original Millionaire game or its database. All play, history and settings are stored in this project's own SQLite database.

To import an additional JSON or CSV bank, stop the server and run:

```powershell
.\.venv\Scripts\python.exe tools\manage.py import-questions "C:\path\to\questions.json"
```

The import report is `data/question_import_report.json`. Existing IDs or identical normalized question/options are reported as duplicates and skipped; malformed rows are reported and skipped. Reimporting the same bank does not add duplicate questions. Imports add new questions; they do not silently overwrite an existing question by ID.

JSON can be a list or an object containing a `questions` list:

```json
{
  "questions": [
    {
      "id": "your-unique-id",
      "category": "Your category",
      "difficulty": "Your difficulty",
      "question": "Your approved question",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "reference": "Your Bible reference",
      "explanation": "Your approved explanation",
      "enabled": true
    }
  ]
}
```

`correct_index` is zero-based. The supplied Millionaire fields `answer`, `stage`, `source`, `source_book` and `source_detail` are supported. An `answer` must agree with `correct_index` when both are present. CSV supports `id,category,difficulty,question,option_a,option_b,option_c,option_d,correct_answer,reference,explanation,enabled`; `correct_answer` is A/B/C/D or the exact option text.

Question importing is a **local command**, never a public home-menu feature. No test fixtures are loaded into the production question bank.

SQLite uses transactions, foreign keys, indexes, unique character assignments, unique player/round answers, one power-up use per player per round, event history and a complete private active-state snapshot. Browser refreshes do not restart a game. A process restart restores the active match; the real match deadline keeps running while the process is stopped. Keep the laptop clock accurate and do not change it during a match.

To back up the game, stop the server and copy `data/bible_race.db`, `question bank.json`, and any imported source files. Keep `data/.secret-key` and `data/.operator-key` private. Do not share the development folder with its live secrets or session snapshots over a public file server.

## Artwork

- Original supplied artwork stays in **`Images/`** unchanged.
- Archival copies and the splash PNG are in **`Original_Assets/`**.
- Runtime images are in **`static/assets/`**. Characters are transparent 512×512 WebP canvases, proportionally fitted to a shared ground anchor. Backgrounds preserve their original bytes and aspect ratio.
- **`static/assets/manifest.json`** records character URLs, ground anchors, source dimensions and bounds, plus backgrounds and home artwork.
- **`data/asset_report.json`** records prepared artwork, dimensions, hashes and preparation issues. Run the validator to check runtime files:

```powershell
.\.venv\Scripts\python.exe tools\manage.py validate-assets
```

There are **56 character poses, four backgrounds, six power-up images, a home screen and a splash screen**. Camel and Deer use their supplied rear-facing running replacements; Ant includes its rear-facing running pose; frozen Lamb is present. The supplied Donkey, Eagle, Dove, Lion and Lamb side/diagonal running poses are retained with the owner's approval.

The race scene reuses the approved V3 normalized road boundaries, perspective multiplier and width-adaptive crowd calculations. It opens only occupied environments, preserves background proportions, prefers a single row, and staggers crowded groups only when necessary. Actual images replace the prototype's emoji racers. Browser animations display the server's finalized movement; they cannot change positions or determine winners.

Audio is bundled under `static/assets/audio/`: 62 approved effects and four supplied music tracks. Animal reactions and character sad/surprised sounds are excluded. The laptop plays the menu track outside a race and cycles BG Music 1–3 during gameplay at 25% by default. Rounds and environment changes preserve music playback. Important effects temporarily lower the music, with a smooth recovery afterward.

The laptop plays shared lobby notifications, movement, answer celebrations and victory sounds. Controllers play their own character/ready selections, answer taps, results and private power-up selections. Button clicks, preparing countdowns, the last-five-second question timer and time-up cues play on both. Each phone's **Sound → Countdown sounds** switch controls its own countdowns. Resolved attack sounds play on the laptop and on the phones of the attacker and target; uninvolved phones do not play attack effects. Private choices never produce a sound on the laptop before resolution. The public audio manifest records each effect's `host`, `mobile` or `both` audience.

Open **Settings → Sound & music** for separate background music and sound effects volume sliders. Changes apply immediately and save on the laptop. The **♫** shortcut offers the same sliders plus master volume, mute and countdown ticks. Phones have a labeled **Sound** button in the header for phone volume, effects volume and mute; these settings affect only that phone. All controls stay synchronized and preferences survive a reload. The dedicated desktop app enables autoplay during the splash. Normal browsers may require a first tap or click: the splash offers **Enable music** when playback is blocked, and Sound offers **Enable sound**. Controller phones retain tap-based activation and never play background music. Missing audio is optional and does not prevent gameplay. Audio buffers preload locally during startup, use bounded overlapping effects, cancel obsolete countdowns and avoid replaying effects when a state snapshot repeats or a controller reconnects.

Desktop autoplay uses the process-local [WebView2 additional browser arguments](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/webview2-idl?view=webview2-1.0.4258.31) with Chromium's documented [autoplay-policy switch](https://developer.chrome.com/blog/autoplay). Music starts independently of initialization tasks; a blocked resume or missing music file cannot stall the splash progress. Visibility recovery retries playback, and source changes ignore obsolete playback failures.

The phone waiting room shows player readiness, character selection and chat. Music plays on the laptop; phones play personal/attack effects, taps and countdowns. The mobile effects engine is created and resumed from a real tap, including Join and Ready; the Sound control only reports enabled after that engine is running and can recover after a phone interruption.

`RaceAudio` in `static/js/audio.js` owns playback; `Race.audio.play(eventName)` and `stop()` remain available. Rebuild the packaged files from saved review approvals with `.venv\Scripts\python.exe tools/build_audio.py` (requires the optional `imageio-ffmpeg` package and original local sources on the build computer). The playable game uses only packaged MP3s and does not need Mixcraft or FFmpeg. The local review tool remains separate from the game. Distribution rights were confirmed handled by the project owner.

## Firewall and connection troubleshooting

- Approve Windows Firewall's Python network prompt for the network you use. The game never disables the firewall automatically.
- Verify the laptop's adapter address with `ipconfig` and select that address in game settings.
- Confirm that the game window is still open, the phone is on the selected Wi-Fi or laptop hotspot, and the URL includes the current port. Some phones switch to mobile data when Wi-Fi has no internet; choose to stay connected to that Wi-Fi.
- Turn off VPN routing or Wi-Fi client isolation if it prevents devices from reaching the laptop. Follow your network administrator's rules.
- If a firewall rule is needed, an administrator can add a restricted inbound rule for this Python executable and port. For example, in an elevated PowerShell window:

```powershell
New-NetFirewallRule -DisplayName "Bible Race LAN" -Direction Inbound -Action Allow -Program "C:\Users\user\Desktop\Programming\Bible Race - PVP Game\.venv\Scripts\python.exe" -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Profile Private,Public
```

Use the executable path and port for your installation. Remove that specific rule later with `Remove-NetFirewallRule -DisplayName "Bible Race LAN"` if it is no longer needed. No firewall changes were made during development.

- If a player disconnects, their character, position, inventory and accepted answer remain reserved. Reconnect in the same browser; do not clear browser storage mid-match.
- If someone leaves the lobby permanently, cancel and recreate the room. Active-match players are never silently removed.
- If the splash reports missing artwork, repair the file and retry, or rerun setup to recreate optimized copies. Runtime startup does not download missing assets.

If a phone cannot open the join page on shared Wi-Fi, choose **Host Game ? Yes, use our Wi-Fi** and check the Wi-Fi name displayed on the laptop. Connect the phone to that same network. Expand **Phone won?t connect? Test the connection** and scan the test QR with the phone. This is a simple connection page that does not depend on joining a room or opening Socket.IO. When it loads, the laptop confirms that a phone reached it and the phone can open the game controller. Repair and phone testing appear only for shared Wi-Fi; hotspot setup contains only hotspot instructions.

The Mobile Hotspot setup page shows **Hotspot devices: X / capacity connected**, read from Windows and refreshed approximately every four seconds while that page is open. This counts devices connected to the hotspot, including phones that have not joined a race. It does not count stale ARP records or infer the number from game players. If Windows cannot provide a count, the page says Count unavailable. Reading the count does not turn the hotspot on or off.

The test distinguishes the laptop listening on its LAN address from an actual phone reaching it. Opening the test locally on the laptop does not count as a successful phone test. If the laptop responds on its selected address but the phone cannot open the test, check for a different/guest Wi-Fi, VPN routing, or router device isolation. Use the laptop hotspot if that router blocks device-to-device traffic. The game does not change router or firewall settings. Stale or mismatched saved Wi-Fi/hotspot addresses automatically fall back to the currently available matching interface.

## Stop the server

Use **Exit Game** and confirm, or close the desktop window and confirm. The local game server stops with the window and saved match state is retained. **`shutdown_game.bat`** is available as a fallback; it verifies that the recorded process belongs to this project's `app.py` before stopping it. Launcher errors are shown in a Windows message box and recorded in `data/server.log`.

## Development and verification

The established menu layouts are retained, with smaller artwork, margins, text and controls where needed to fit the viewport. The phone waiting room shows the player card, Ready button, inline Change character selector and chat together. Phone results show the personal result and standings together. Settings and instructions show their original cards together. Final standings use naturally sized rows instead of stretching to fill the screen. Chat history and native category lists retain their own scrolling when needed.

Join-screen character cards are square, with four columns in portrait and one row on short landscape screens. They size to the space available without stretching. Mobile text-entry fields use a minimum 16px font to avoid iOS typing zoom; pinch zoom remains available. While typing a room code or nickname, the join page keeps its pre-keyboard height and all avatars remain present; the keyboard can overlay the lower page instead of hiding the picker. The mobile game layout, answer buttons, roster, power-ups and existing responsive behavior are unchanged by the menu restoration.

Freeze and Backward presentation changes apply only to controllers. During a frozen round, the full-body character fills the upper player/power-up area. The timer stays in its existing position in front of the artwork, and the disabled answer area stays clear. Artwork scales to fit its container and leaves room for the timer and active notification. The Freeze notification names the attacker (or attackers). Attack notifications appear near the top, dismiss after four seconds, and do not reopen on later question/reveal snapshots. In landscape they stay over the player controls, clear of answer buttons. The existing blue snow and red Backward backgrounds remain.

Install the optional development tools:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

The browser QA script requires installed Google Chrome and an isolated server/database. It does **not** use the production game database:

```powershell
.\.venv\Scripts\python.exe app.py --no-browser --port 8876 --database test-results/browser.db
# In a second terminal:
.\.venv\Scripts\python.exe tests\browser_check.py http://127.0.0.1:8876
```

Stop that test server after testing. Use a fresh test database for each browser QA run. Screenshots and detailed results are written to `test-results/`. See **`TEST_RESULTS.md`** for the completed checks and the remaining physical-device checks.

`tests/native_host.py` and `tests/native_check.py` verify the actual embedded WebView2 window against a separate database, with two controllers. The QA host alone enables a local debugging port; the normal game does not expose that port.

Run `.venv\Scripts\python.exe tests\layout_browser_check.py` for isolated eight-player viewport checks, including the restored menu layouts, live hotspot count, long answers, timed mobile notifications, and two/eight-player results. It writes its report and actual browser screenshots to `test-results/screen-fit/` and never connects to the production game database.

The only bundled browser library is the local MIT-licensed Socket.IO 4.8.1 client. All images, code and styles are served locally. No CDN is contacted at runtime. Flask-SocketIO runs in threading mode with simple-websocket for this single-laptop LAN application. Backend reference: https://flask-socketio.readthedocs.io/en/latest/ .
