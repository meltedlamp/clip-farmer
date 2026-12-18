# Clip Farmer swarm

The web app stays a Cloudflare Pages site: static files plus `_worker.js` on `/api/ai` and `/api/clipserver/*`. The swarm lives in `swarm.js`, which the worker imports. The browser (`app.js`, `gen.js`, `clipserver-ui.js`) still calls the same tasks. Responses keep their old JSON shape. A short `x-cf-swarm` header carries stage, cache, repair, and token-savings counts.

## Orchestrator

`routeIntent` decides the path before any specialist runs.

| Route | When | What runs |
| --- | --- | --- |
| `chat` (fast) | `task: "chat"`, greetings, help, credits, watermark questions, "make 3 clips" with no source link | One existing chat model call. No script, director, or discovery model. |
| `rate` (fast) | `task: "rate"` | The existing three-judge board, in parallel. Invalid votes are dropped. Suggestions that add `@Melted` are removed unless the transcript asked for that watermark. |
| `generate` | `task: "gen_plan"`, or a free-text "make a clip about …" | Script writer and visual/caption/pacing director in parallel, then a verifier. |
| `package` | `task: "write"` | Hook and title writer, then a verifier. |
| `discover` | A livestream/video request on `POST /api/clipserver/jobs`, or a free-text source request | Rules first. A query-planner model only when the rules are not confident. |
| `gen_image` / `gen_voice` | Those tasks | Unchanged single media calls. The image prompt forbids a watermark unless the visual itself asks for `@Melted`. |

Explicit API tasks win over the words in the message, so the browser keeps owning "Generate a clip" versus chat versus a local video job.

## Specialists

They share one compact JSON brief (`idea`, `style`, `scenes`, `words`, `seconds`, `allowWatermark`). They do not see chat history.

1. **Script writer** returns `verdict`, `title`, `hook`, `description`, and `narrations`.
2. **Director** returns `visuals`, on-screen `texts`, per-scene `pace`, and caption `cues` (`start` / `end`). Pace and cues are gates only. The public plan is still `{ narration, visual, text }` per scene.
3. **Query planner** returns `creator`, `platform`, `content`, `latest`, `count`, `mood`, `search_query`, and `url`. A clear request ("Kai Cenat's latest stream", a YouTube or Twitch URL, "GTA 6 trailer") never calls a model. A messy line is rewritten into a short prompt the clip server already understands. The visitor's URL, if any, is copied through. If planning fails, the original prompt is forwarded.
4. **Verifier** is deterministic. It does not call a model.

`gen_plan` still runs the regex block and the Llama Guard check before the swarm. Repeated ideas skip the guard and both specialists via the API cache.

## Validation and repair

Every specialist output is checked before it is merged or returned:

- one JSON object with the required fields
- hook 2–5 words, ALL CAPS, at most 28 characters
- title and description length, narration word counts (at least 11 each, total near the spoken-word budget)
- visuals 12–42 words, on-screen text 1–4 words
- pace 2–12 seconds per scene, sum near the requested duration
- cue timestamps inside the clip, `end` after `start`
- discovery count 1–5, non-empty search query or a real `https` YouTube/Twitch URL, and no invented link
- no broken URLs
- no `@Melted` watermark unless the user asked for it

On failure the agent gets one repair call. That call's messages are only the repair instruction plus `{ errors, bounds, draft }`. The original system prompt and chat history are not resent. If repair still fails, a deterministic fallback that passes the same checks is used for that stage. If the models return nothing or the allowance is spent, `gen_plan` and `write` still answer `503`, and the browser keeps its existing basic-script and quick-hook paths. A `refuse` verdict still returns the family-friendly `422` and does not fall through into a clip.

## Token use

- Fast-path chat and rating do not start the clip swarm.
- Confident discovery does not call a model (`saved` counts the skipped planner budget).
- Script and director run together, each with a fixed `max_tokens` cap and a static system prompt. Variable facts sit in a small user JSON object.
- Results are cached in isolate memory for 15 minutes under a normalized key. A full hit skips both specialists. A partial hit (one specialist already succeeded) reruns only the other. Nothing is written to a database; clip media is still not stored.
- The `x-cf-swarm` header is the only accounting added to responses, for example `generate;fast=0;calls=2;cache=miss;repairs=0;saved=0;fb=0`.

## What stays the same

Pick a video or try a sample, then "make N clips", still edits on device. "Generate a clip" still writes a script, paints scenes, records a voice, and exports 9:16 in the browser. Chat still thinks, then types. The purple and pink theme is untouched. `auth-config.js` stays the empty placeholder. No API keys are committed.
