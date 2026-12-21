import assert from "node:assert/strict";
import test from "node:test";
import { deflateRawSync } from "node:zlib";
import worker from "../_worker.js";

const TOKEN = "ghp_test_token_do_not_leak_0123456789";
const ORIGIN = "https://clipfarmer-epx.pages.dev";

function memoryKv(seed) {
  const store = new Map(Object.entries(seed || {}));
  return {
    store,
    async get(key, opts) {
      if (!store.has(key)) return null;
      const value = store.get(key);
      if (opts && opts.type === "json") return typeof value === "string" ? JSON.parse(value) : value;
      return value;
    },
    async put(key, value) { store.set(key, value); },
    async delete(key) { store.delete(key); }
  };
}

function crc32(buf) {
  let c = ~0;
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i];
    for (let k = 0; k < 8; k += 1) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return ~c >>> 0;
}

function u16(n) {
  const b = Buffer.alloc(2);
  b.writeUInt16LE(n >>> 0, 0);
  return b;
}
function u32(n) {
  const b = Buffer.alloc(4);
  b.writeUInt32LE(n >>> 0, 0);
  return b;
}

function makeZip(files, method) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const file of files) {
    const name = Buffer.from(file.name);
    const data = Buffer.from(file.data);
    const compressed = method === 8 ? deflateRawSync(data) : data;
    const crc = crc32(data);
    const local = Buffer.concat([
      u32(0x04034b50), u16(20), u16(0), u16(method), u16(0), u16(0),
      u32(crc), u32(compressed.length), u32(data.length), u16(name.length), u16(0),
      name, compressed
    ]);
    const central = Buffer.concat([
      u32(0x02014b50), u16(20), u16(20), u16(0), u16(method), u16(0), u16(0),
      u32(crc), u32(compressed.length), u32(data.length), u16(name.length), u16(0), u16(0),
      u16(0), u16(0), u32(0), u32(offset), name
    ]);
    locals.push(local);
    centrals.push(central);
    offset += local.length;
  }
  const centralDir = Buffer.concat(centrals);
  const eocd = Buffer.concat([
    u32(0x06054b50), u16(0), u16(0), u16(files.length), u16(files.length),
    u32(centralDir.length), u32(offset), u16(0)
  ]);
  return Buffer.concat([...locals, centralDir, eocd]);
}

function ghEnv(kv) {
  return {
    CLIPSERVER_KV: kv || memoryKv(),
    GH_ACTIONS_TOKEN: TOKEN,
    GH_ACTIONS_REPO: "meltedlamp/clip-farmer",
    GH_ACTIONS_REF: "main"
  };
}

function req(path, init) {
  return new Request(ORIGIN + path, init);
}

async function withFetch(mock, fn) {
  const prev = globalThis.fetch;
  globalThis.fetch = mock;
  try { return await fn(); }
  finally { globalThis.fetch = prev; }
}

test("health falls back to GitHub Actions when the PC clip server is offline", async () => {
  const calls = [];
  await withFetch(async (url, init) => {
    calls.push({ url: String(url), auth: init && init.headers && (init.headers.authorization || init.headers.Authorization) });
    if (String(url).includes("trycloudflare.com")) throw new Error("offline");
    if (String(url).includes("/actions/workflows/clip-job.yml") && !String(url).includes("/dispatches") && !String(url).includes("/runs")) {
      return new Response(JSON.stringify({ id: 1, name: "Clip job" }), { status: 200, headers: { "content-type": "application/json" } });
    }
    return new Response("nope", { status: 500 });
  }, async () => {
    const env = ghEnv(memoryKv({ target: { url: "https://demo.trycloudflare.com", token: "t".repeat(40) } }));
    const res = await worker.fetch(req("/api/clipserver/health"), env, { waitUntil() {} });
    const body = await res.json();
    assert.equal(res.status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.backend, "github-actions");
    assert.equal(body.limits.jobs_per_ip_per_day, 3);
    assert.equal(JSON.stringify(body).includes(TOKEN), false);
    assert.equal(calls.some((c) => String(c.auth || "").includes(TOKEN) && c.url.includes("api.github.com")), true);
  });
});

test("healthy primary clip server is still preferred over GitHub Actions", async () => {
  const upstream = [];
  await withFetch(async (url) => {
    upstream.push(String(url));
    return new Response(JSON.stringify({ ok: true, name: "clipfarmer-server", limits: { jobs_per_ip_per_day: 5 } }), {
      status: 200, headers: { "content-type": "application/json" }
    });
  }, async () => {
    const env = ghEnv(memoryKv({ target: { url: "https://demo.trycloudflare.com", token: "t".repeat(40) } }));
    const res = await worker.fetch(req("/api/clipserver/health"), env, { waitUntil() {} });
    const body = await res.json();
    assert.equal(res.status, 200);
    assert.equal(body.backend, undefined);
    assert.equal(upstream.length, 1);
    assert.match(upstream[0], /demo\.trycloudflare\.com\/health$/);
  });
});

test("POST /jobs dispatches a validated workflow and never returns the token", async () => {
  const calls = [];
  await withFetch(async (url, init) => {
    calls.push({ url: String(url), method: (init && init.method) || "GET", body: init && init.body, headers: init && init.headers });
    if (String(url).includes("/dispatches")) {
      return new Response(JSON.stringify({ workflow_run_id: 99, run_url: "https://api.github.com/repos/meltedlamp/clip-farmer/actions/runs/99" }), {
        status: 200, headers: { "content-type": "application/json" }
      });
    }
    return new Response("unexpected " + url, { status: 500 });
  }, async () => {
    const kv = memoryKv();
    const res = await worker.fetch(req("/api/clipserver/jobs", {
      method: "POST",
      headers: { origin: ORIGIN, "content-type": "application/json", "cf-connecting-ip": "203.0.113.9" },
      body: JSON.stringify({ prompt: "make 2 clips https://www.youtube.com/watch?v=dQw4w9wgGcQ", count: 2 })
    }), ghEnv(kv), { waitUntil() {} });
    const body = await res.json();
    assert.equal(res.status, 202);
    assert.match(body.job_id, /^[a-f0-9]{12}$/);
    assert.equal(body.backend, "github-actions");
    assert.equal(body.remaining_today, 2);
    assert.match(body.message, /1–2 minutes/);
    assert.equal(JSON.stringify(body).includes(TOKEN), false);
    const dispatch = calls.find((c) => c.url.includes("/dispatches"));
    assert.ok(dispatch);
    const sent = JSON.parse(dispatch.body);
    assert.equal(sent.ref, "main");
    assert.equal(sent.inputs.count, "2");
    assert.equal(sent.inputs.prompt.includes("youtube.com"), true);
    assert.equal(JSON.stringify(sent).includes(TOKEN), false);
    const stored = [...kv.store.keys()].some((k) => k.startsWith("ghjob:"));
    assert.equal(stored, true);
  });
});

test("job dispatch rejects unsafe URLs and shell-like input", async () => {
  await withFetch(async () => new Response("should not dispatch", { status: 500 }), async () => {
    const env = ghEnv();
    const bad = [
      { prompt: "clip https://evil.example/video" },
      { prompt: "clip http://127.0.0.1/secret" },
      { prompt: "clip https://user:pass@youtube.com/watch?v=abc" },
      { prompt: "x" },
      { prompt: "make clips", count: 9 }
    ];
    for (const body of bad) {
      const res = await worker.fetch(req("/api/clipserver/jobs", {
        method: "POST",
        headers: { origin: ORIGIN, "content-type": "application/json" },
        body: JSON.stringify(body)
      }), env, { waitUntil() {} });
      assert.equal(res.status, 422, JSON.stringify(body));
      const json = await res.json();
      assert.equal(JSON.stringify(json).includes(TOKEN), false);
    }
  });
});

test("job status polling reports cloud-runner startup, then finished clips", async () => {
  const kv = memoryKv();
  const jobId = "aabbccddeeff";
  await kv.put("ghjob:" + jobId, JSON.stringify({
    job_id: jobId, run_id: 77, ip: "203.0.113.9", created_at: "2026-12-21T10:00:00.000Z",
    request: { prompt: "make 1 clip", count: 1, style: "bold", layout: "auto" }, public: null
  }));
  let phase = "queued";
  const statusZip = makeZip([{
    name: "status.json",
    data: JSON.stringify({
      job_id: jobId, status: "done", progress: 100, message: "Done: 1 clip(s) ready",
      clips: [{ index: 1, file: jobId + "_1.mp4", thumbnail_file: jobId + "_1.jpg", title: "Clip 1", duration: 20, size_bytes: 1200 }],
      backend: "github-actions"
    })
  }], 8);

  await withFetch(async (url) => {
    const href = String(url);
    if (href.includes("/actions/runs/77/artifacts")) {
      return new Response(JSON.stringify({
        artifacts: [{ id: 5, name: "clipjob-" + jobId + "-status", expired: false }]
      }), { status: 200, headers: { "content-type": "application/json" } });
    }
    if (href.includes("/actions/artifacts/5/zip")) {
      return new Response(statusZip, { status: 200, headers: { "content-type": "application/zip" } });
    }
    if (href.includes("/actions/runs/77")) {
      const run = phase === "queued"
        ? { id: 77, status: "queued", conclusion: null }
        : { id: 77, status: "completed", conclusion: "success", updated_at: "2026-12-21T10:04:00.000Z" };
      return new Response(JSON.stringify(run), { status: 200, headers: { "content-type": "application/json" } });
    }
    return new Response("unexpected " + href, { status: 500 });
  }, async () => {
    const env = ghEnv(kv);
    const queued = await worker.fetch(req("/api/clipserver/jobs/" + jobId), env, { waitUntil() {} });
    const q = await queued.json();
    assert.equal(queued.status, 200);
    assert.equal(q.status, "queued");
    assert.match(q.message, /1–2 minutes/);
    phase = "done";
    const done = await worker.fetch(req("/api/clipserver/jobs/" + jobId), env, { waitUntil() {} });
    const d = await done.json();
    assert.equal(d.status, "done");
    assert.equal(d.clips[0].url, ORIGIN + "/api/clipserver/clips/" + jobId + "_1.mp4");
    assert.equal(d.clips[0].thumbnail_url, ORIGIN + "/api/clipserver/clips/" + jobId + "_1.jpg");
  });
});

test("clip download extracts an MP4 from a GitHub artifact zip and supports ranges", async () => {
  const kv = memoryKv();
  const jobId = "aabbccddeeff";
  await kv.put("ghjob:" + jobId, JSON.stringify({
    job_id: jobId, run_id: 77, ip: "203.0.113.9", created_at: "2026-12-21T10:00:00.000Z", public: null
  }));
  const mp4 = Buffer.from("fake-mp4-bytes-0123456789");
  const zip = makeZip([{ name: jobId + "_1.mp4", data: mp4 }], 8);

  await withFetch(async (url) => {
    const href = String(url);
    if (href.includes("/actions/runs/77/artifacts")) {
      return new Response(JSON.stringify({
        artifacts: [{ id: 8, name: "clipjob-" + jobId + "-1", expired: false }]
      }), { status: 200, headers: { "content-type": "application/json" } });
    }
    if (href.includes("/actions/artifacts/8/zip")) {
      return new Response(null, { status: 302, headers: { location: "https://pipelines.actions.githubusercontent.com/fake.zip" } });
    }
    if (href.includes("pipelines.actions.githubusercontent.com")) {
      return new Response(zip, { status: 200, headers: { "content-type": "application/zip", "content-length": String(zip.length) } });
    }
    return new Response("unexpected " + href, { status: 500 });
  }, async () => {
    const env = ghEnv(kv);
    const res = await worker.fetch(req("/api/clipserver/clips/" + jobId + "_1.mp4"), env, { waitUntil() {} });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("content-type"), "video/mp4");
    assert.equal(Buffer.from(await res.arrayBuffer()).toString(), mp4.toString());

    const ranged = await worker.fetch(req("/api/clipserver/clips/" + jobId + "_1.mp4", { headers: { range: "bytes=5-8" } }), env, { waitUntil() {} });
    assert.equal(ranged.status, 206);
    assert.equal(Buffer.from(await ranged.arrayBuffer()).toString(), "mp4-");
  });
});

test("stored zip entries can be extracted too", async () => {
  const kv = memoryKv();
  const jobId = "112233445566";
  await kv.put("ghjob:" + jobId, JSON.stringify({ job_id: jobId, run_id: 12, ip: "1.1.1.1", created_at: "2026-12-21T10:00:00.000Z" }));
  const jpg = Buffer.from([0xff, 0xd8, 0xff, 0xd9, 1, 2, 3, 4]);
  const zip = makeZip([{ name: "clips/" + jobId + "_1.jpg", data: jpg }], 0);
  await withFetch(async (url) => {
    const href = String(url);
    if (href.includes("/artifacts") && href.includes("/runs/")) {
      return new Response(JSON.stringify({ artifacts: [{ id: 3, name: "clipjob-" + jobId + "-1", expired: false }] }), { status: 200, headers: { "content-type": "application/json" } });
    }
    if (href.includes("/zip")) return new Response(zip, { status: 200 });
    return new Response("no", { status: 500 });
  }, async () => {
    const res = await worker.fetch(req("/api/clipserver/clips/" + jobId + "_1.jpg"), ghEnv(kv), { waitUntil() {} });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("content-type"), "image/jpeg");
    assert.deepEqual(Buffer.from(await res.arrayBuffer()), jpg);
  });
});

test("dispatch errors stay generic and do not leak the GitHub token", async () => {
  await withFetch(async (url) => {
    if (String(url).includes("/dispatches")) return new Response(JSON.stringify({ message: "Bad credentials " + TOKEN }), { status: 401 });
    return new Response("no", { status: 500 });
  }, async () => {
    const res = await worker.fetch(req("/api/clipserver/jobs", {
      method: "POST",
      headers: { origin: ORIGIN, "content-type": "application/json", "cf-connecting-ip": "203.0.113.10" },
      body: JSON.stringify({ prompt: "make 1 clip from https://youtu.be/dQw4w9wgGcQ" })
    }), ghEnv(), { waitUntil() {} });
    const text = await res.text();
    assert.equal(res.status, 503);
    assert.equal(text.includes(TOKEN), false);
    assert.match(text, /not authorized|cloud clip runner/i);
  });
});

test("without GH_ACTIONS_TOKEN an offline primary still returns the original offline error", async () => {
  const res = await worker.fetch(req("/api/clipserver/health"), {
    CLIPSERVER_KV: memoryKv()
  }, { waitUntil() {} });
  const body = await res.json();
  assert.equal(res.status, 503);
  assert.equal(body.error, "server_offline");
});

test("primary 404 for a finished GitHub job is served from the fallback store", async () => {
  const kv = memoryKv({ target: { url: "https://demo.trycloudflare.com", token: "t".repeat(40) } });
  const jobId = "abcdefabcdef";
  await kv.put("ghjob:" + jobId, JSON.stringify({
    job_id: jobId, run_id: 44, ip: "9.9.9.9", created_at: "2026-12-21T10:00:00.000Z",
    public: { job_id: jobId, status: "done", progress: 100, message: "Done", clips: [{ file: jobId + "_1.mp4", thumbnail_file: jobId + "_1.jpg" }] }
  }));
  await withFetch(async (url) => {
    if (String(url).includes("trycloudflare.com")) {
      return new Response(JSON.stringify({ detail: { error: "not_found" } }), { status: 404, headers: { "content-type": "application/json" } });
    }
    return new Response("no github needed", { status: 500 });
  }, async () => {
    const res = await worker.fetch(req("/api/clipserver/jobs/" + jobId), ghEnv(kv), { waitUntil() {} });
    const body = await res.json();
    assert.equal(res.status, 200);
    assert.equal(body.status, "done");
    assert.equal(body.clips[0].url, ORIGIN + "/api/clipserver/clips/" + jobId + "_1.mp4");
  });
});
