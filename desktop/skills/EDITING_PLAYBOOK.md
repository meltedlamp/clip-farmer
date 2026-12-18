# Clip Farmer EDITING PLAYBOOK

This is the playbook the clip agent works from. Each edit is a whitelisted tool call (`edit_clip` with an `op`); you can't run
raw ffmpeg. Follow the loop **plan → edit → self-review → fix**. Hard rules always win over style.

## 0. Hard rules (never break)
- Never upload or post. Clips go to the **review queue**, and only the user's Approve button (or `--approve`) can release them.
- Don't remove or cover other creators' watermarks. Don't add copyrighted music. For sound, use only the `sfx` library (self-made/CC0) or the
  user's own files in their music folder (`background_music`).
- Censor slurs and hard swears if `censor` is on. Never put personal info (addresses, phone numbers, faces of bystanders in IRL) in focus.
  Blur them with `censor.blur`.
- Final file: 1080x1920, 30 fps, 5–61 s, at most 20 MB, with audio, loudness about −14 LUFS. Always finish with `export` and pass `export_check`.

## 1. The loop
1. **Plan:** read the analysis (moments, beats, transcript, content type, facecam). Pick the window and write a 1-line *story*
   ("chat dares him → he fails → BRUH freeze"). Choose a style (section 4) and a layout (section 3).
2. **Edit:** apply the ops in this order (order matters because timeline ops shift time):
   `trim` → `jumpcut`/`cut` → layout (`split_screen`/`picture_in_picture`/`blur_fill`) → timeline effects
   (`speed_ramp`, `freeze_frame`, `replay`, `reverse_replay`; **at most one** per clip) → visual punches
   (`zoom_punch`, `dynamic_zoom`, `shake`, `flash`, `glitch`, `transition`) → `color_grade` → `captions` (with the hook) →
   `sticker`/`meme_insert`/`callout`/`text_overlay` → `censor` → `sfx` → `audio normalize` → `watermark` → `end_card` → `export`.
3. **Self-review:** run `self_review`, which checks for black frames, frozen video you didn't ask for, long silences, size, loudness and resolution. Look at the
   contact sheet. Ask yourself: does the first second hook? Is any caption unreadable? Is any effect late compared with its beat?
4. **Fix:** fix every issue that `self_review` lists (re-export smaller, trim the dead tail, drop an effect that lands on nothing), then
   review again. Stop after 2 fix rounds and flag the clip in the queue note instead of shipping something broken.

## 2. Pacing rules
- **Hook in under 1.0 s.** Start on the action or the line, never on a lead-in ("so, um, anyway…"). If the start is slow, trim it or add
  a `text_overlay` hook (style `hook`) for the first 2.5 s.
- **Something changes every 2–4 s** (a cut, punch-in, sticker, caption emphasis). Studied top Shorts average roughly 1–3 hard cuts per 10 s.
  Talk clips can rely on caption motion plus occasional punch-ins.
- **Effects follow beats.** An effect has to land on a moment (a word, an impact, a reaction). Effects with no beat are noise.
- **Don't stack.** No more than 2 effects within any 1.5 s. Use one timeline effect (freeze/replay/slow-mo) per clip.
- **End on the payoff or the loop.** Cut 0.3–0.8 s after the punchline. An end card is optional (1.5 s) and comes *after* the payoff.
- Length: gaming/sports 15–30 s, stream 20–45 s, podcast/tutorial 30–58 s. Shorter wins when unsure.

## 3. Layout by content type
| Type | Layout | Notes |
|---|---|---|
| stream (facecam + game) | `split_screen` facecam=auto, gameplay top / cam bottom | `top_ratio` 0.6; if no face is found, use `blur_fill` zoom 1.25 |
| gaming, no cam | `blur_fill` zoom 1.3–1.5 or engine `fill_zoom` | `dynamic_zoom` toward the action (crosshair centre cx .5 cy .5) |
| podcast (2+ speakers) | engine `speaker` (active-speaker switching) | jumpcut on; switch on speaker change, never faster than 1.5 s |
| IRL / vlog | engine `face_crop` | Follow the face, blur bystanders and plates if visible |
| tutorial | `blur_fill` zoom 1.0–1.15 (keep UI readable) | `callout` box/arrow on what's being clicked; captions `clean` |
| sports | `blur_fill` zoom 1.4 or `fill_zoom` | `replay` slow-mo on the big play; `flash` on the hit |
| local / unknown | auto-detect, else `blur_fill` | |

## 4. Styles

### Hype
Caption style `bold_pop` or `beast`, grade `pop`. Punch in (`zoom_punch` 1.25) on every shout. `shake` + `boom` on impacts, `flash` on kills.
`air_horn` only once and only on the peak. Hook: "HE DID NOT JUST…" / "{streamer} LOST IT 😭".

### Funny
Caption style `comic`. Let the joke breathe: no effect *before* the punchline. After it: `freeze_frame` (bw, text "BRUH") **or**
`sticker` skull/crying_laugh, plus `record_scratch` for irony. An awkward pause becomes `crickets` + `moai`. Use `card_meanwhile`/`card_hours_later` cutaways
for time jumps.

### Rage
Grade `villain`/`horror` briefly (0.5–1.5 s) on the explosion. `shake` intensity 20–30, `glitch` on the slam, `censor` swears (beep).
Captions `beast` with red emphasis. Hook: "HE WAS SO CLOSE…". End on the silence after the rage.

### Clutch
Build tension: `heartbeat` or `tick_tock` sfx under the last seconds, `color_grade` cinematic. Payoff: `replay` (speed 0.5, label
REPLAY) **or** `speed_ramp` 0.4 on the final shot, `clutch_text` sticker, `flash` on the win. Hook: "1 HP. 1v4. WATCH."

### Storytime
Caption style `clean` or `bold_pop`, `jumpcut` on, `ken_burns` in 0.08 if the shot is static. `dynamic_zoom` slowly toward the face
over each story beat. Use `plot_twist` + `record_scratch` only on the twist. Hook: put the most shocking line up front as text.

## 5. Content-type sections
- **Stream:** chat reactions and donations are beats. Moments with loud audio *and* a face reaction score highest. Keep the facecam visible.
- **Gaming (no cam):** score motion + game audio spikes. Punch in on kills, `replay` for clutches, `sfx` sparingly.
- **Podcast:** score speech: hot takes, numbers, "the craziest thing", disagreement. Start mid-sentence on the claim. Use 1–2 emphasis
  words per caption chunk, no memes except one `sticker` on the laugh.
- **IRL:** strangers, reactions, chaos. Protect bystanders (blur). `dynamic_zoom` on reactions.
- **Tutorial:** clarity over hype. Show the result first (hook = end result), then the steps. Use `callout` + `text_overlay label`.
  No shake or glitch.
- **Sports:** the play is the hook. Slow-mo replay, `flash` on contact, crowd audio up (`audio gain` +3 dB on the peak).

## 6. Meme sense
A meme edit is a joke about the moment, so it has to *fit* the beat. The engine tags beats from the transcript and audio:
fail · clutch · flex · shock · scared · irony · cringe · laugh · roast · pause (awkward silence) · impact (loud spike).

| Beat | First choice | Extra (meme level ≥2) |
|---|---|---|
| fail | `freeze_frame` bw + "BRUH" | `sad_trombone` sfx, `l_text` |
| clutch | `replay` 0.5x | `clutch_text`, `air_horn` (quiet) |
| flex | `sticker too_easy` | `cool`, `aura_plus` |
| shock | `zoom_punch` 1.35 | `mind_blown`, `boom` |
| scared | `shake` 24 | `scream` |
| irony | `plot_twist` | `record_scratch` |
| cringe | `flushed` | `crickets` |
| laugh | `skull` | punch-in 1.15 |
| roast | `emotional_damage` | `boom` |
| pause | `record_scratch` | `moai` |
| impact | `shake` | `boom`, punch-in |

Meme levels: 0 = none, 1 = one meme edit per clip, 2 = up to three, 3 = up to five (still subject to the no-stack rule).
Use `list_memes` to see the library and its tags. Assets in `assets/memes/user/` are the user's own drop-ins and are used as-is.
Don't use a meme for a sad or serious moment (injury, real conflict, grief). Don't use roast memes on bystanders.

## 7. Worked examples (tool calls)

**Stream fail, 24 s, funny, meme level 2**
```json
{"op":"trim","args":{"start":812.4,"end":836.8}}
{"op":"split_screen","args":{"facecam":"auto","top_ratio":0.6}}
{"op":"freeze_frame","args":{"at":17.2,"duration":1.1,"grade":"bw","text":"BRUH"}}
{"op":"captions","args":{"style":"comic","words_per_chunk":3,"hook":"HE REALLY THOUGHT HE HAD IT 😭"}}
{"op":"sfx","args":{"name":"sad_trombone","at":17.3,"gain_db":-10,"duck":true}}
{"op":"sticker","args":{"name":"skull","at":18.4,"duration":1.2,"x":0.75,"y":0.3}}
{"op":"watermark","args":{"text":"@Melted","corner":"br","opacity":0.55}}
{"op":"export","args":{"max_mb":19.5}}
```

**Clutch, gaming without a cam, 20 s**
```json
{"op":"trim","args":{"start":301,"end":321}}
{"op":"blur_fill","args":{"zoom":1.4}}
{"op":"sfx","args":{"name":"heartbeat","at":9,"gain_db":-12}}
{"op":"replay","args":{"start":15.5,"end":18.0,"speed":0.5,"label":"REPLAY"}}
{"op":"flash","args":{"at":18.0,"duration":0.2}}
{"op":"sticker","args":{"name":"clutch_text","at":18.2,"duration":1.5,"x":0.5,"y":0.25}}
{"op":"color_grade","args":{"preset":"cinematic"}}
{"op":"captions","args":{"style":"bold_pop","hook":"1 HP. 1v3. WATCH."}}
{"op":"export","args":{}}
```

**Podcast hot take, 45 s, two speakers**
```json
{"op":"trim","args":{"start":1932.0,"end":1980.5}}
{"op":"jumpcut","args":{"min_silence":0.45,"keep_pad":0.12}}
{"op":"dynamic_zoom","args":{"start":20,"end":30,"zoom_from":1.0,"zoom_to":1.15,"cx":0.5,"cy":0.4}}
{"op":"captions","args":{"style":"clean","words_per_chunk":4,"hook":"\"Nobody tells you this about money\""}}
{"op":"audio","args":{"action":"normalize","target_lufs":-14}}
{"op":"export","args":{}}
```
(With the engine's `speaker` layout the active speaker is chosen automatically before these ops.)

**Tutorial, 35 s**
```json
{"op":"blur_fill","args":{"zoom":1.05}}
{"op":"text_overlay","args":{"text":"Fix lag in 10 seconds","start":0,"end":2.5,"style":"hook"}}
{"op":"callout","args":{"kind":"arrow","x":0.62,"y":0.41,"w":0.2,"h":0.08,"start":6,"end":9,"color":"#00ffd5"}}
{"op":"captions","args":{"style":"clean"}}
{"op":"export","args":{}}
```

**Rage, 18 s, censored**
```json
{"op":"censor","args":{"words":[{"s":6.1,"e":6.5}],"mode":"beep"}}
{"op":"shake","args":{"start":9.8,"end":10.6,"intensity":28}}
{"op":"glitch","args":{"at":9.8,"duration":0.3}}
{"op":"color_grade","args":{"preset":"villain","start":9.8,"end":11.2}}
{"op":"captions","args":{"style":"beast","hook":"HE WAS ONE HIT AWAY…"}}
{"op":"export","args":{}}
```

## 8. Titles, descriptions, hashtags
- Title is 40–70 characters. Lead with the subject (streamer/game) or the reaction. Use 0–2 emoji (😭💀🔥 are the most common in studied Shorts). No clickbait lies.
- Description: 1 line of context plus credit to the original creator when the clip is from someone else ("Clip from {streamer}'s stream").
- Hashtags: 3–6, a mix of broad (#shorts #gaming) and specific (#{streamer} #{game}).
- See `STYLE_GUIDE.md` (auto-learned from public Shorts) and "What I've learned" (lessons from your reviews). Lessons can tune
  these defaults but never these hard rules.
