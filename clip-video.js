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
  if (imageUrl) {
    return {
      path: "/image_to_video",
      data: [
        prompt,
        VIDEO_NEGATIVE,
        { path: imageUrl, url: imageUrl, meta: { _type: "gradio.FileData" } },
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

export async function runLtxShot(fetchImpl, prompt, imageUrl, seconds) {
  const shot = ltxPayload(prompt, imageUrl, seconds);
  const start = await fetchImpl(LTX_SPACE + "/gradio_api/call" + shot.path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ data: shot.data })
  });
  if (!start || !start.ok) {
    const err = new Error("video_unavailable");
    err.code = start && start.status === 429 ? "quota" : "unavailable";
    throw err;
  }
  const started = await start.json();
  const eventId = started && started.event_id;
  if (!eventId) {
    const err = new Error("video_unavailable");
    err.code = "unavailable";
    throw err;
  }
  const poll = await fetchImpl(LTX_SPACE + "/gradio_api/call" + shot.path + "/" + eventId);
  const text = poll && poll.ok ? await poll.text() : "";
  if (/quota|exceeded|429/i.test(text)) {
    const err = new Error("video_quota");
    err.code = "quota";
    throw err;
  }
  const match = text.match(/data:\s*(\[[\s\S]*\])\s*$/m) || text.match(/data:\s*(\{[\s\S]*\})\s*$/m);
  let parsed = null;
  try { parsed = match ? JSON.parse(match[1]) : JSON.parse(text); } catch (e) { parsed = null; }
  const fileUrl = parseGradioVideo(parsed);
  if (!fileUrl) {
    const err = new Error("video_unavailable");
    err.code = "unavailable";
    throw err;
  }
  const file = await fetchImpl(fileUrl);
  if (!file || !file.ok) {
    const err = new Error("video_unavailable");
    err.code = "unavailable";
    throw err;
  }
  return file;
}

const api = { LTX_SPACE, VIDEO_NEGATIVE, shotSize, shotPrompt, ltxPayload, parseGradioVideo, runLtxShot };
if (typeof window !== "undefined") window.ClipVideo = api;
export default api;
