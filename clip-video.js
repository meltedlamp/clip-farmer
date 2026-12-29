/* Free video shots for Clip Farmer generate mode.
   Primary path: the public Lightricks LTX Video Space (Gradio, no paid key).
   Slideshow rendering stays the fallback when the Space is busy or quota-limited. */

export const LTX_SPACE = "https://lightricks-ltx-video-distilled.hf.space";
export const VIDEO_NEGATIVE = "worst quality, inconsistent motion, blurry, jittery, distorted, blood, gore, injury, watermark, text, logo";

export function shotSize(portrait) {
  return portrait === false ? { width: 704, height: 512 } : { width: 448, height: 768 };
}

export function shotPrompt(scene, guidance, action) {
  const visual = String((scene && scene.visual) || "").replace(/\s+/g, " ").trim();
  const motion = action
    ? "stylized comic-book action, dynamic camera, readable poses, no blood, no gore"
    : "cinematic camera move, natural motion, clean lighting";
  return [visual, guidance, motion, "family friendly, fictional characters, not a real person"]
    .filter(Boolean).join(". ").slice(0, 700);
}

export function ltxPayload(prompt, imageUrl, seconds) {
  const size = shotSize(true);
  const duration = Math.max(0.8, Math.min(4, Number(seconds) || 2));
  const file = imageUrl && typeof imageUrl === "object" ? imageUrl : (imageUrl ? { path: imageUrl, url: imageUrl } : null);
  if (file && (file.path || file.url)) {
    return {
      path: "/image_to_video",
      data: [
        prompt,
        VIDEO_NEGATIVE,
        { path: file.path || file.url, url: file.url || file.path, orig_name: "scene.jpg", meta: { _type: "gradio.FileData" } },
        null,
        size.height,
        size.width,
        "image-to-video",
        duration,
        9,
        42,
        true,
        1,
        false
      ]
    };
  }
  return {
    path: "/text_to_video",
    data: [
      prompt,
      VIDEO_NEGATIVE,
      null,
      null,
      size.height,
      size.width,
      "text-to-video",
      duration,
      9,
      42,
      true,
      1,
      false
    ]
  };
}

export function parseGradioVideo(payload) {
  const data = payload && (payload.data || payload);
  const first = Array.isArray(data) ? data[0] : data;
  const video = first && (first.video || first);
  const url = video && (video.url || video.path);
  return url ? String(url) : "";
}

function videoError(code) {
  const err = new Error(code === "quota" ? "video_quota" : "video_unavailable");
  err.code = code || "unavailable";
  return err;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function uploadLtxImage(fetchImpl, bytes, type) {
  if (!bytes || !bytes.length) return null;
  const form = new FormData();
  form.append("files", new Blob([bytes], { type: type || "image/jpeg" }), "scene.jpg");
  const res = await fetchImpl(LTX_SPACE + "/gradio_api/upload", { method: "POST", body: form });
  if (!res || !res.ok) return null;
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  const path = Array.isArray(data) ? data[0] : "";
  if (!path) return null;
  return { path, url: LTX_SPACE + "/gradio_api/file=" + path };
}

async function readGradioResult(fetchImpl, path, eventId) {
  let text = "";
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const poll = await fetchImpl(LTX_SPACE + "/gradio_api/call" + path + "/" + eventId);
    text = poll && poll.ok ? await poll.text() : "";
    if (/quota|exceeded|429/i.test(text)) throw videoError("quota");
    const match = text.match(/data:\s*(\[[\s\S]*\])\s*$/m) || text.match(/data:\s*(\{[\s\S]*\})\s*$/m);
    let parsed = null;
    try { parsed = match ? JSON.parse(match[1]) : null; } catch (e) { parsed = null; }
    const fileUrl = parseGradioVideo(parsed);
    if (fileUrl) return fileUrl;
    if (/event:\s*error/i.test(text) && attempt === 3) break;
    await sleep(700 * (attempt + 1));
  }
  throw videoError("unavailable");
}

export async function runLtxShot(fetchImpl, prompt, imageUrl, seconds) {
  const shot = ltxPayload(prompt, imageUrl, seconds);
  const start = await fetchImpl(LTX_SPACE + "/gradio_api/call" + shot.path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ data: shot.data })
  });
  if (!start || !start.ok) throw videoError(start && start.status === 429 ? "quota" : "unavailable");
  const started = await start.json();
  const eventId = started && started.event_id;
  if (!eventId) throw videoError("unavailable");
  const fileUrl = await readGradioResult(fetchImpl, shot.path, eventId);
  const file = await fetchImpl(fileUrl);
  if (!file || !file.ok) throw videoError("unavailable");
  return file;
}

export async function runLtxShotWithFallback(fetchImpl, prompt, imageFile, seconds) {
  let last = null;
  if (imageFile) {
    try { return await runLtxShot(fetchImpl, prompt, imageFile, seconds); }
    catch (e) { last = e; }
  }
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try { return await runLtxShot(fetchImpl, prompt, "", seconds); }
    catch (e) {
      last = e;
      if (e && e.code === "quota") break;
      await sleep(800 * (attempt + 1));
    }
  }
  throw last || videoError("unavailable");
}

const api = { LTX_SPACE, VIDEO_NEGATIVE, shotSize, shotPrompt, ltxPayload, parseGradioVideo, uploadLtxImage, runLtxShot, runLtxShotWithFallback };
if (typeof window !== "undefined") window.ClipVideo = api;
export default api;
