import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function read(name) {
  return readFileSync(join(root, name), "utf8");
}

function parseDlParts(workerSrc) {
  const match = workerSrc.match(/const DL_PARTS = (\{.*?\});/);
  assert.ok(match, "DL_PARTS table is missing from _worker.js");
  return JSON.parse(match[1]);
}

function sha256(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

test("repo desktop downloads match the live v2.2 manifest and DL_PARTS table", () => {
  const version = JSON.parse(read("version.json"));
  const installer = JSON.parse(read("installer/version.json"));
  assert.equal(version.version, "2.2");
  assert.equal(installer.version, "2.2");
  assert.deepEqual(installer.sha256, version.sha256);

  const parts = parseDlParts(read("_worker.js"));
  const expected = {
    "ClipFarmer-Windows.zip": {
      n: 14,
      size: 5493960,
      sha256: "13de9fc23c8a1c317477cb8720b4f7b8eae01553a215eeb0c1183c1e109cd605"
    },
    "ClipFarmer-Mac.zip": {
      n: 14,
      size: 5493136,
      sha256: "d138c239913a6284a159b694342664dee8b4164d9c7843a1ae797c045e8b3f8f"
    },
    "ClipFarmer-Linux.zip": {
      n: 14,
      size: 5492681,
      sha256: "66abb1de9917456a003d3a2bfcae0a589db000e0e8994839de72becf28a38bbb"
    }
  };
  assert.deepEqual(parts, expected);
  assert.equal(version.sha256.Windows, expected["ClipFarmer-Windows.zip"].sha256);
  assert.equal(version.sha256.Mac, expected["ClipFarmer-Mac.zip"].sha256);
  assert.equal(version.sha256.Linux, expected["ClipFarmer-Linux.zip"].sha256);

  const partDir = join(root, "download/parts");
  const names = readdirSync(partDir).sort();
  assert.equal(names.length, 42);

  for (const [zipName, info] of Object.entries(expected)) {
    const chunks = [];
    for (let i = 0; i < info.n; i++) {
      const partName = zipName + ".part" + String(i).padStart(2, "0");
      const partPath = join(partDir, partName);
      assert.equal(existsSync(partPath), true, partName);
      const chunk = readFileSync(partPath);
      if (i < info.n - 1) assert.equal(chunk.length, 400000, partName);
      chunks.push(chunk);
    }
    const assembled = Buffer.concat(chunks);
    assert.equal(assembled.length, info.size, zipName);
    assert.equal(sha256(assembled), info.sha256, zipName);
    assert.equal(assembled.subarray(0, 2).toString("utf8"), "PK");
  }

  const leftover = names.filter((name) => !/ClipFarmer-(Windows|Mac|Linux)\.zip\.part(0[0-9]|1[0-3])$/.test(name));
  assert.deepEqual(leftover, []);
  assert.match(read("app.html"), /<span class="version">v2\.2<\/span>/);
});
