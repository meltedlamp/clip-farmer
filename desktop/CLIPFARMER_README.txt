==================================================================
           CLIP FARMER 2.0  -  the app  (read this first)
==================================================================
Clip Farmer is now a real app with its own window in your browser.
It runs ONLY on this PC (http://127.0.0.1:8765). Nothing goes online
except the YouTube/Twitch pages it reads and the uploads YOU approve.

FIRST TIME
  1. Double-click  setup.bat  (in uploader\clipfarmer). It installs the
     Python packages, checks/installs ffmpeg, checks the meme library and
     puts a "Clip Farmer" icon on your desktop.
  2. (Optional, for the free local AI chat) setup_clipfarmer.bat once.

START IT
  Double-click the "Clip Farmer" icon on the desktop
  (same as  ClipFarmerApp.bat,  or  clipfarmer.bat --app ).
  A small minimized window "Clip Farmer (close to stop)" runs the app;
  close it to stop. Log in with your profile. First login as "melted":
  you choose your password right there (there is no default password).

HOW IT WORKS (chat first)
  - Paste a YouTube/Twitch link, drop a video file on the box, or type
    "make 3 clips of IShowSpeed". A card shows the cost in credits and
    lets you pick content type (stream, gaming, podcast, IRL, tutorial,
    sports) and style (hype, funny, rage, clutch, storytime). Press Start.
  - You see live steps: Downloading... Finding moments... Editing clip 2/3.
  - Each clip shows up as a card: watch it, Edit title/description/
    hashtags (or trim it), Approve or Reject (quick reasons).
  - NOTHING uploads until you press Approve -> Upload now / Schedule.
    The 3-per-day cap and the YouTube quota (1600 of 10,000 units per
    upload) are still checked every time.
  - Left side: Clip Queue, Stats (views/likes, read-only), What I've
    Learned (lessons + study journal + style guide), Settings, credits.

THE CLIP ENGINE
  Scores every second of the video from loudness spikes, motion/scene
  changes and speech (local faster-whisper with hype words), finds
  "meme beats" (fail, clutch, shock, awkward pause, flex, irony...),
  picks the best 15-60 s moments that don't overlap, lays them out
  1080x1920 (facecam split, active speaker for podcasts, face crop for
  IRL, blur fill for gameplay/tutorials), adds word-by-word animated
  captions, a hook, meme edits (zoom, freeze + BRUH, slow-mo replay,
  stickers, sound effects), your @Melted watermark, and exports under
  20 MB at -14 LUFS. Then it reviews its own output (black/frozen frames,
  silence, size, loudness) and fixes what it can.
  Rules it always follows: no copyrighted music (only self-made/CC0
  sounds or files YOU put in users\<name>\music), never removes other
  creators' watermarks, credits the original creator in the description.

IT LEARNS
  Rejections (with reasons), title edits, trims, failed checks and your
  YouTube views at 48 h / 7 days become lessons. A lesson needs 2+
  signals before it changes anything, fades over time, and can be edited,
  switched off or reset on the "What I've Learned" page.
  Study mode (Settings): watches popular public Shorts when the PC is idle
  (low-res, no login, media deleted right away), writes notes in the
  study journal and updates skills\STYLE_GUIDE.md. Free, max 50/day.

CREDITS
  Each profile gets 100 credits a day (max 150, no rollover above that).
  Chat ~1, analysis ~2 per minute of video, render ~10 per clip, upload 5,
  trend check 1, re-rendering an edited clip 2. Reviewing, changing
  titles and approving are free. The owner "melted"
  is unlimited and can grant credits and change the daily amount in
  Settings -> Admin. No payments, ever.

NEW COMMANDS (the old ones all still work)
  clipfarmer.bat --app                 open the app
  clipfarmer.bat --queue               list the review queue
  clipfarmer.bat --approve STEM        approve a clip (asks y/n)
  clipfarmer.bat --reject STEM --reason boring
  clipfarmer.bat --upload-approved     upload approved clips (asks y/n each)
  clipfarmer.bat --run-scheduled       upload scheduled clips that are due
  clipfarmer.bat --study 5             study 5 popular public Shorts
  clipfarmer.bat --style-study URL...  study channels/Shorts you choose
  clipfarmer.bat --refresh-knowledge   refresh the streamer knowledge base
  clipfarmer.bat --stats               refresh channel stats
  The chat agent also has new tools: make_clips, edit_clip (30 editing
  ops), self_review, list_memes, lookup_streamer, trend_check,
  read_playbook, study_now, review_queue.

FILES
  skills\EDITING_PLAYBOOK.md   how clips are edited (styles, pacing, memes)
  skills\STYLE_GUIDE.md        auto-learned from public Shorts
  knowledge\streamers.json     ~250 streamers (public info, with sources)
  assets\memes\                stickers/sounds (memes.json has the license
                               of each); put your OWN in assets\memes\user\
  users\<name>\                each profile's chats, jobs, settings,
                               lessons, credits (private to that profile)
  *.bak_v2                     the old versions of changed files

==================================================================
                 CLIP FARMER  -  your own clip agent
==================================================================
Clip Farmer is YOUR AI helper. You type what you want, like
   make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted
and it does the steps by itself: finds the most-viewed clips, cuts them
into 9:16 Shorts (game on top, face cam below), adds the villain or
horror look, writes the title / description / hashtags with credit,
and uploads to YouTube ONLY after you type  y  to confirm.

It runs on FREE AI. It tries the free options in order and switches by
itself when one is busy or out of free uses.

------------------------------------------------------------------
0. YOUR PROFILE (login) - NEW
------------------------------------------------------------------
Clip Farmer now has profiles. Everybody who logs in gets their own
private space: their own YouTube channels and sign-ins, their own AI
keys, their own clips and their own history. A brand-new profile starts
completely empty and can never see anybody else's stuff.

Commands (put them after clipfarmer.bat):
   --signup           make a new profile (username + password), logs you in
   --login            log in
   --logout           log out
   --whoami           show who is logged in, channels, folder
   --user NAME        use / switch to that profile (asks its password)
If nobody is logged in, a normal start asks:  1) log in  2) sign up.
A login lasts 7 days, then it asks for the password again.

FIRST TIME FOR AMAN (owner profile "melted"):
   double-click clipfarmer.bat  ->  choose 1 (log in)  ->  type  melted
   There is NO default password: you choose one right then (8+ letters,
   hidden while you type). Everything you had keeps working: channels.json,
   .env, token_youtube.json, uploader\clipper_data, and the phone tools.
   Keep this password to yourself.

A NEW profile (someone else):
   clipfarmer.bat --signup
   Their stuff lives in  clipfarmer\users\NAME\ :
     channels.json  .env (their own keys, empty)  history.jsonl
     token_youtube_<channel>.json  client_secret_<channel>.json
     clipper_data\ (their clips)  data\ (log, uploads list)
   They start with NO YouTube channel. They add one with
     clipfarmer.bat --channel mychannel --auth
   (they need their OWN Google Cloud Desktop-app client file saved as
   users\NAME\client_secret_mychannel.json - a parent does that part).
   Other profiles do not get the phone tools or Aman's keys.
Passwords are stored only as a salted scrypt hash, never in plain text.
Forgot a password? It cannot be recovered. Delete that profile's folder
in users\ and sign up again. For "melted" only: delete the single
file  users\melted\profile.json  and log in again to choose a new password
(your channels, keys and clips are not touched).

------------------------------------------------------------------
1. FIRST TIME ONLY: setup
------------------------------------------------------------------
Double-click  setup_clipfarmer.bat  (in uploader\clipfarmer).
It installs the Python bits, installs Ollama (free AI that runs on this
PC) and downloads the Qwen 2.5 models (about 6.6 GB, so give it time).
You can run it again any time; it skips what is already there.

------------------------------------------------------------------
2. HOW TO RUN IT
------------------------------------------------------------------
Chat mode (keep typing prompts):
   double-click  clipfarmer.bat
   then type, for example:   make 2 NickEh30 GTA 6 horror Shorts, don't post
   type  exit  to quit. Other commands:  /providers  /status  /new

One prompt and done (in a terminal inside the clipfarmer folder):
   clipfarmer.bat "make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted"

Useful extras (put them after clipfarmer.bat):
   --no-post          test run: it can never upload or post anything
   --provider groq    use only this AI (ollama, gemini, groq, openrouter,
                      sambanova, cloudflare, cerebras, mistral)
   --channel ch2      upload to another YouTube channel (see part 6)
   --providers        just show which AIs are ready
   --yes              skip the "Post? y/n" question (be careful!)
   --signup --login --logout --whoami --user NAME   profiles (see part 0)

------------------------------------------------------------------
3. EXAMPLE PROMPTS
------------------------------------------------------------------
   check youtube status and list 3 trending NickEh30 clips, do not post anything
   make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted
   find IShowSpeed clips from the last 24h and make 2 Shorts, don't post yet
   make a horror meme Short from Kai Cenat's most viewed clip this week
   show me the ready clips
   post the ready NickEh30 Shorts as public
   delete the clips we already posted
   check if the phone is connected

------------------------------------------------------------------
4. SAFETY (it does this for you)
------------------------------------------------------------------
 * Before ANY YouTube upload or phone post it shows the title,
   description and file, then asks  Post? y/n . Nothing goes live
   unless you type y.
 * Max 3 YouTube uploads a day per channel, and it watches the free
   YouTube quota (one upload = 1600 of 10,000 units a day; resets
   about 1:30 PM IST).
 * Never posts the same moment twice. Always credits the streamer with
   a link. Never adds music (no copyright problems). Never touches
   Instagram.
 * The AI can only use Clip Farmer's own tools. It cannot run other
   programs or open other files.

------------------------------------------------------------------
5. FASTER / SMARTER AI WITH FREE KEYS (a parent does this part)
------------------------------------------------------------------
Out of the box it uses Ollama on this PC. That is free and private, but
this PC has no AI graphics card, so each "thinking" step takes a while.
Free online AIs are much faster. Most of these sites need you to be 18+,
so ASK A PARENT to make the account and copy the key.

How to add a key:
  1. In the clipfarmer folder, open the file  .env  with Notepad
     (if it is missing, copy  .env.example  and rename it to  .env ).
  2. Paste the key after the = sign, for example  GROQ_API_KEY=abc123
  3. Save. Run  clipfarmer.bat --providers  to see it say READY.
Never paste keys in a chat, Discord, or anywhere else. Clip Farmer never
shows or saves them anywhere except that .env file.

Free options and where to get the key:
  Google Gemini (free tier)  -> GEMINI_API_KEY
     https://aistudio.google.com/apikey
  Groq (free plan, very fast) -> GROQ_API_KEY
     https://console.groq.com/keys
  OpenRouter (free models only, ~50 requests a day) -> OPENROUTER_API_KEY
     https://openrouter.ai/settings/keys
  SambaNova Cloud (free tier, no card, 20 requests a day per model)
     -> SAMBANOVA_API_KEY     https://cloud.sambanova.ai/apis
  Cloudflare Workers AI (free 10,000 "neurons" a day, about 400+ replies)
     -> CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID
     https://dash.cloudflare.com/profile/api-tokens  (token with "Workers AI: Read")
     The account id is on the Workers AI page of the dashboard.
  Cerebras ($5 trial for 30 days, needs a card) -> CEREBRAS_API_KEY
     https://cloud.cerebras.ai
  Mistral (free API use ended Dec 2026, pay-as-you-go only) -> MISTRAL_API_KEY
     https://console.mistral.ai/api-keys
  GitHub Models was retired by GitHub on 30 Jul 2026, so it stays off.
  Ollama (on this PC) needs no key.

Order: Clip Farmer tries Gemini, Groq, OpenRouter, SambaNova, Cloudflare,
Cerebras, Mistral, then Ollama. Any without a key is skipped. To change the order,
open providers.json and move names in the "order" list. If one runs out
of free uses it switches to the next one automatically.

------------------------------------------------------------------
6. A SECOND YOUTUBE CHANNEL (later)
------------------------------------------------------------------
Each channel needs its own Google app file. Put it in the uploader
folder as  client_secret_ch2.json , then sign that channel in with:
   clipfarmer.bat --channel ch2 --auth
(the browser opens; you or a parent approve it there)
After that:   clipfarmer.bat --channel ch2
Channels live in channels.json. Make different clips for each channel,
because YouTube can flag channels that post the same clips.

------------------------------------------------------------------
7. FILES
------------------------------------------------------------------
 clipfarmer.bat        start Clip Farmer
 setup_clipfarmer.bat  one-time setup
 providers.json        which AIs and in what order
 channels.json         YouTube channels of the owner profile (others: users\NAME\channels.json)
 .env                  the owner's secret keys (never share); others: users\NAME\.env
 users\                each profile's private folder (never share or copy it)
 .session.json        who is logged in right now (delete it = logged out)
 data\                 log + list of uploads Clip Farmer made
 Shorts go in  uploader\clipper_data\ready  (deleted after posting
 when you ask it to clean up).
