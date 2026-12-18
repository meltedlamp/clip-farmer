# Clip Farmer 2.0 progress (resume file)
Code on PC: the clipfarmer folder (mirror on box: /workspace/clipfarmer_v2/app/clipfarmer, identical by MD5 at 10 Dec 00:25 IST)
Workflow: edit on box in app/clipfarmer -> copy changed file to PC (CopyFromBox) -> restart webapp on PC -> test.
Launch: desktop icon "Clip Farmer" (or ClipFarmerApp.bat) -> http://127.0.0.1:8765 . First time: setup.bat.
Test profile: cfdemo (password in v2_test\.cfdemo_pw, never print it). Tests never upload.

Legend: [x] done+tested  [~] partial  [ ] not started

## Phase 1  Core chat app
- [x] webapp.py local server (127.0.0.1:8765), login/signup via existing profiles, sessions, CSRF header
- [x] Sidebar: new chat, past chats, Clip Queue, Stats, What I've Learned, Settings, profile/logout, credits meter
- [x] Chat: streaming replies, progress steps, clip cards (Approve/Edit/Reject), confirm/question cards, chips, light/dark, mobile
- [x] Re-verified on PC 10 Dec: Edge screenshots light+dark in /workspace/clipfarmer_v2/screens (v2_test\screens on PC); API smoke test 18/18 (v2_test\api_pc.py)

## Phase 2  Clip engine + queue + stats + setup
- [x] engine.py scoring (audio spikes, scene changes, faster-whisper + hype keywords), 15-60s non-overlapping, facecam crop, captions, hook, 1080x1920 <20MB
- [x] Review queue, approve -> upload now/schedule, 3/day cap (no uploads done in tests)
- [x] stats.py read-only YT stats page
- [x] setup.bat / setup_v2.py, desktop shortcut created, README updated
- [x] Fixed 10 Dec (backups *.bak_v2_1210): AI titles (JSON mode + tolerant parser; local qwen2.5:3b now gives titles), profanity starred in titles/hooks/descriptions when censor is on, export re-measures loudness and corrects gain (forced test -5 -> -14.0 LUFS), {S} hooks only for stream/gaming/irl/sports
- [x] E2E 10 Dec: 2-min local sample (v2_test\short_sample.mp4) -> upload -> cost card -> job done in 165 s -> 2 clips in queue (30.7 s/14.0 MB, 32.0 s/15.8 MB, split layout, AI titles, self-review ok, -14.6 LUFS). Nothing uploaded. Demo: /workspace/clipfarmer_v2/demo/cf2_local_short_sample_42.mp4

## Phase 3  Editing toolkit
- [x] editkit.py ops: 35/35 pass on the PC 10 Dec (v2_test\ops_pc.log) + copyrighted-music refusal works; EDITING_PLAYBOOK.md; plan/edit/self-review/fix loop in engine
## Phase 4  Memes + style study + content types
- [x] memes.json (68 self-made/CC0 assets), meme_insert, beats; content types tested on PC (gaming no-cam, tutorial, sports, irl, podcast) v2_test\ct_*.log
- [x] Meme library audited: 68 assets (48 images, 14 sounds, 6 cards), all CC0 self-made or OFL Noto emoji, none missing; user folder README warns against copyrighted media
- [x] Meme sense tuned: no repeating the same meme twice in one Short (unless meme level 3), no silence/'pause' meme in the first 3 s (protects the hook), flex = sticker + ding (was 2 overlapping stickers), pause = moai + crickets
- [x] Style study: study.py crashed when run directly (fixed). First run (9 Shorts) filed everything as 'study' and listed channel names as 'common words' -> fixed (category per clipper channel, words counted across channels, hashtags ignored, stricter freeze detection). Real run: 8 clipper channels, 24 Shorts + 4 from study mode -> skills\STYLE_GUIDE.md (28 Shorts; sections Podcast/Gaming/IRL/Streamer) + 2 shared study lessons (hook text on, captions on). Media deleted.
- [x] Content types: run-0 logs (gaming no-cam, tutorial, sports, irl, podcast) all made clips; re-ran stream type with new meme rules on the PC (3 clips, 275 s): one 'pause' meme per clip, none in the first 3 s, crickets SFX. Picker for type/style/count is on the confirm card.
## Phase 5  Self-learning
- [x] Re-verified on PC 10 Dec (v2_test\learn_pc.py, throwaway profile, lessons not shared, removed after): job 1 -> 1 reject = lessons 'waiting' (2+ guard) -> 2nd reject + 2 title edits = ACTIVE -> job 2 on same video: avg length 31.4 -> 23.6 s, caption words/chunk 3 -> 2, emoji in titles gone. Forbidden lesson ('auto upload without approval') refused (400).
- [x] Removed a shared lesson ('keep SFX lower') that only existed because of the loudness bug fixed in run 1.
## Phase 6  Streamer KB
- [x] Re-verified on PC 10 Dec (v2_test\kb_pc.py): 236 streamers (213 verified, 28 regions, 17 languages, all with sources, unknown fields null); alias/fuzzy lookups (speed, ishowsped, carryminati, ibai); unknown -> None offline
- [x] Live lookup of an unknown creator (Kenji Explains) found the channel in 4 s and cached it
- [x] Fixed trend_check: both YouTube searches returned 0 results (yt-dlp has no 'ytsearchdate'; the sort-by-views URL returns nothing; double-encoded filter). Now 45 items -> boost terms + moods
- [x] KB now drops unsafe/sexual clip titles stored by older refreshes (sanitised on load)
## Phase 7  Study mode
- [x] Re-verified on PC 10 Dec (v2_test\study_pc.py): session of 4 Shorts in 119 s (6-14 s polite pauses, 1 MB/s download cap, low-res first 60 s only), journal entries written, next session blocked by the daily cap, no temp folders/media left, public reads only (no login/cookies/API quota).
## Phase 8  Credits
- [x] Re-verified on PC 10 Dec: 14/14 (v2_test\credits_pc.py, throwaway profile deleted after): welcome 100, estimate (2 clips/2 min = 25), spend, refund, out-of-credits block, daily refill capped at 150, hand-edited balance -> reset to 0, deleted file -> restored from signed ledger, deleted file+ledger -> no new welcome, clock rollback detected, owner 'melted' unlimited, non-owner grant refused, server mode off. website_credits.sql not applied to Supabase.

## Fixes in run 2 (10 Dec)
- Confirm card text matches the chosen clip count (webapp.py/worker.py)
- study.py / knowledge.py import fix (isolated Python)
- trend_check searches fixed (were returning 0 results)
- KB sanitises unsafe stored clip titles
- Meme sense: no repeated meme per clip, no pause meme in first 3 s, better flex/pause recipes (engine.py)
- Style guide: per-category sections, cross-channel title words, no hashtags, stricter freeze detection (study.py)
- Deleted lessons no longer come back on the next feedback (learn.py)
- Backups: *.bak_v2_1210 / *.bak_v2_1210b

## Known limits / next run
- Local AI (qwen2.5:3b) titles are sometimes off (e.g. invented "KSI" from a misheard word). Adding a free Gemini/Groq key in .env gives better titles.
- YouTube test sources deleted from v2_test and cfdemo\uploads (10 Dec). Next E2E needs a new sample: one of Aman's own recordings (best) or a fresh short download that gets deleted after.
- cfdemo still holds 3 finished test clips (from the IShowSpeed sample) for screenshots; delete when the website screenshots are final.
- Style guide is from 28 Shorts; titles vary too much per channel to show common words. More study sessions (cap 50/day) will sharpen it.
- Website copy: /workspace/clipfarmer_v2/WEBSITE_COPY.md. Distribution zip for download not built yet.
- Next: build the download zip + put WEBSITE_COPY.md and the screenshots into the website's 2.0 sections.

## Log
- 10 Dec 00:25 IST: inventory done, progress file created.
- 10 Dec 00:45 IST: fixes copied to PC, webapp restarted (python webapp.py --no-browser), E2E + screenshots + API + ops suite passed. Clean checkpoint.
- 10 Dec 00:50 IST (run 2): confirm-card text now says the chosen count (worker.py/webapp.py). study.py + knowledge.py failed when run directly (this Python runs in isolated mode, no script dir on sys.path) -> fixed. Credits 14/14.
- 10 Dec 00:55 IST: KB/trend fixes copied to PC (knowledge.py.bak_v2_1210). Learning test running.
- 10 Dec 01:00 IST: cfdemo cleanup done (8 pre-fix clips + 6 old test chats deleted; kept the 2 short_sample clips). Full style study (8 clipper channels, 24 Shorts) running.
- 10 Dec 01:14 IST: run 2 done. Phases 1-8 all [x]. Cleanup done; screenshots retaken (screens/); WEBSITE_COPY.md written. Clean checkpoint.
