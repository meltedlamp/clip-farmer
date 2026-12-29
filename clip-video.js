/* Free video shots for Clip Farmer generate mode.
   Tries the strongest public image-to-video Spaces first, then falls back.
   No paid keys. Slideshow rendering stays available if every Space is busy. */

export const LTX_SPACE = "https://lightricks-ltx-video-distilled.hf.space";
export const VIDEO_NEGATIVE = "worst quality, inconsistent motion, blurry, jittery, distorted, flat comic panel, blood, gore, injury, watermark, text, logo";

export const VIDEO_MODELS = [
  { id: "wan22", space: "https://zerogpu-aoti-wan2-2-fp8da-aoti-faster.hf.space", kind: "wan" },
  { id: "ltx25", space: "https://lightricks-ltx-2-5.hf.space", kind: "ltx25" },
  { id: "ltx23", space: "https://lightricks-ltx-2-3.hf.space", kind: "ltx23" },
  { id: "hunyuan15", space: "https://multimodalart-hunyuan-video-1-5.hf.space", kind: "hunyuan" },
  { id: "ltx-distilled", space: LTX_SPACE, kind: "ltx" }
];

export function shotSize(portrait) {
  return portrait === false ? { width: 704, height: 512 } : { width: 448, height: 768 };
}

export function shotPrompt(scene, guidance, action) {
  const visual = String((scene && scene.visual) || "").replace(/\s+/g, " ").trim();
  const motion = action
    ? "high-detail 3D CGI cinematic action, camera push and impact, cloth and armor move, consistent character design, no blood, no gore"
    : "high-detail 3D CGI cinematic camera move, natural motion, film lighting";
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
  const url = video && (video.url || video.path || video);
  if (!url) return "";
  const text = String(url);
  if (/^https?:\/\//.test(text)) return text;
  return "";
}

function videoError(code, detail) {
  const err = new Error(code === "quota" ? "video_quota" : "video_unavailable");
  err.code = code || "unavailable";
  err.detail = detail || "";
  return err;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function fileData(space, path) {
  return { path, url: space + "/file=" + path, orig_name: "scene.jpg", meta: { _type: "gradio.FileData" } };
}

async function pinned(fetchImpl, url, init, replica, tries) {
  let last = null;
  for (let i = 0; i < (tries || 8); i += 1) {
    const res = await fetchImpl(url, init);
    last = res;
    const got = res && res.headers && res.headers.get ? res.headers.get("x-proxied-replica") : "";
    if (!replica || !got || got === replica) return res;
  }
  return last;
}

export async function uploadSpaceImage(fetchImpl, space, bytes, type) {
  if (!bytes || !bytes.length) return null;
  const form = new FormData();
  form.append("files", new Blob([bytes], { type: type || "image/jpeg" }), "scene.jpg");
  const res = await fetchImpl(space + "/gradio_api/upload", { method: "POST", body: form });
  if (!res || !res.ok) return null;
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  const path = Array.isArray(data) ? data[0] : "";
  if (!path) return null;
  return { path, replica: res.headers && res.headers.get ? res.headers.get("x-proxied-replica") : "", file: fileData(space, path) };
}

function payloadFor(model, prompt, uploaded, seconds) {
  const duration = Math.max(1, Math.min(3, Number(seconds) || 2));
  const image = uploaded && uploaded.file;
  if (model.kind === "wan") {
    if (!image) return null;
    return { path: "/generate_video", data: [image, prompt, 6, VIDEO_NEGATIVE, duration, 1, 1, 42, false] };
  }
  if (model.kind === "ltx25") {
    return { path: "/run", data: [prompt, image || null, 1472, 832, duration, 42, "conv", false, false, true] };
  }
  if (model.kind === "ltx23") {
    return { path: "/generate_video", data: [image || null, prompt, duration, false, 42, false, 1024, 576] };
  }
  if (model.kind === "hunyuan") {
    if (!image) return null;
    return { path: "/generate", data: [image, prompt, 49, 6, 5, 42, 1, false] };
  }
  return ltxPayload(prompt, image || "", duration);
}

async function readCall(fetchImpl, space, path, eventId, replica) {
  let text = "";
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const poll = await pinned(fetchImpl, space + "/gradio_api/call" + path + "/" + eventId, {}, replica, 6);
    text = poll && poll.ok ? await poll.text() : "";
    if (/ZeroGPU runs limit|quota|exceeded|429/i.test(text)) throw videoError("quota", text.slice(0, 180));
    if (/404: Not Found|session_not_found/i.test(text)) {
      await sleep(250);
      continue;
    }
    const match = text.match(/data:\s*(\[[\s\S]*\])\s*$/m) || text.match(/data:\s*(\{[\s\S]*\})\s*$/m);
    let parsed = null;
    try { parsed = match ? JSON.parse(match[1]) : null; } catch (e) { parsed = null; }
    const fileUrl = parseGradioVideo(parsed);
    if (fileUrl) return fileUrl.startsWith("http") ? fileUrl : space + fileUrl;
    if (/event:\s*error/i.test(text) && attempt >= 2) break;
    await sleep(400 * (attempt + 1));
  }
  throw videoError("unavailable", text.slice(0, 180));
}

async function downloadVideo(fetchImpl, space, fileUrl, replica) {
  const candidates = [fileUrl];
  if (fileUrl.indexOf("/gradio_api/file=") >= 0) candidates.push(fileUrl.replace("/gradio_api/file=", "/file="));
  if (fileUrl.indexOf("/file=") < 0 && fileUrl.indexOf("/tmp/") >= 0) candidates.push(space + "/file=" + fileUrl);
  for (const url of candidates) {
    for (let i = 0; i < 5; i += 1) {
      const file = await pinned(fetchImpl, url, {}, replica, 4);
      if (file && file.ok) {
        const bytes = new Uint8Array(await file.arrayBuffer());
        const mp4 = bytes.length > 1000 && bytes[4] === 0x66 && bytes[5] === 0x74 && bytes[6] === 0x79 && bytes[7] === 0x70;
        if (mp4) return new Response(bytes, { headers: { "content-type": "video/mp4" } });
      }
    }
  }
  throw videoError("unavailable", "download");
}

export async function runSpaceShot(fetchImpl, model, prompt, imageBytes, seconds) {
  let uploaded = null;
  if (imageBytes && imageBytes.length) uploaded = await uploadSpaceImage(fetchImpl, model.space, imageBytes, "image/jpeg");
  const shot = payloadFor(model, prompt, uploaded, seconds);
  if (!shot) throw videoError("unavailable", "needs image");
  const replica = uploaded && uploaded.replica;
  const start = await pinned(fetchImpl, model.space + "/gradio_api/call" + shot.path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ data: shot.data })
  }, replica, 8);
  if (!start || !start.ok) throw videoError(start && start.status === 429 ? "quota" : "unavailable", "start");
  const started = await start.json();
  const eventId = started && started.event_id;
  if (!eventId) throw videoError("unavailable", "no event");
  const fileUrl = await readCall(fetchImpl, model.space, shot.path, eventId, start.headers && start.headers.get ? start.headers.get("x-proxied-replica") : replica);
  return downloadVideo(fetchImpl, model.space, fileUrl, replica);
}

export async function uploadLtxImage(fetchImpl, bytes, type) {
  const uploaded = await uploadSpaceImage(fetchImpl, LTX_SPACE, bytes, type);
  return uploaded ? { path: uploaded.path, url: LTX_SPACE + "/gradio_api/file=" + uploaded.path } : null;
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
  if (!started || !started.event_id) throw videoError("unavailable");
  const fileUrl = await readCall(fetchImpl, LTX_SPACE, shot.path, started.event_id, "");
  return downloadVideo(fetchImpl, LTX_SPACE, fileUrl, "");
}

export async function runBestShot(fetchImpl, prompt, imageBytes, seconds, skip) {
  const skipped = new Set(skip || []);
  let last = null;
  const tried = [];
  for (const model of VIDEO_MODELS) {
    if (skipped.has(model.id)) continue;
    if (!imageBytes && (model.kind === "wan" || model.kind === "hunyuan")) continue;
    try {
      const file = await runSpaceShot(fetchImpl, model, prompt, imageBytes, seconds);
      return { file, model: model.id, tried };
    } catch (e) {
      last = e;
      tried.push(model.id + ":" + ((e && e.code) || "fail"));
    }
  }
  if (!imageBytes) {
    try {
      const file = await runLtxShot(fetchImpl, prompt, "", seconds);
      return { file, model: "ltx-distilled", tried };
    } catch (e) { last = e; }
  }
  const err = last || videoError("unavailable");
  err.tried = tried;
  throw err;
}

export async function runLtxShotWithFallback(fetchImpl, prompt, imageFile, seconds) {
  const result = await runBestShot(fetchImpl, prompt, null, seconds);
  return result.file;
}

const api = { LTX_SPACE, VIDEO_NEGATIVE, VIDEO_MODELS, shotSize, shotPrompt, ltxPayload, parseGradioVideo, uploadLtxImage, runLtxShot, runLtxShotWithFallback, runBestShot };
if (typeof window !== "undefined") window.ClipVideo = api;
export default api;
