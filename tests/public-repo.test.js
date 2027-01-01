import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

function read(name) {
  return readFileSync(new URL("../" + name, import.meta.url), "utf8");
}

test("GitHub workflows stay safe for a public repository", () => {
  const clipJob = read(".github/workflows/clip-job.yml");
  const deploy = read(".github/workflows/deploy-pages.yml");

  for (const [name, text] of [["clip-job.yml", clipJob], ["deploy-pages.yml", deploy]]) {
    const triggerBlock = (text.split(/^on:\n/m)[1] || "").split(/^permissions:/m)[0];
    assert.equal(/^\s+pull_request_target:/m.test(triggerBlock), false, name + " must not use pull_request_target");
    assert.equal(/^\s+pull_request:/m.test(triggerBlock), false, name + " must not use pull_request");
    assert.match(text, /github\.repository == 'meltedlamp\/clip-farmer'/);
    assert.equal(/echo .*\$\{\{\s*secrets\./.test(text), false, name + " must not echo secrets");
  }

  assert.match(clipJob, /workflow_dispatch:/);
  assert.equal(/\n\s+push:/.test(clipJob), false);
  assert.match(deploy, /workflow_dispatch:/);
  assert.match(deploy, /branches:\n\s+- main/);
});

test("portfolio README and viewing-only license are present", () => {
  const readme = read("README.md");
  const license = read("LICENSE");
  assert.match(readme, /Clip Farmer/);
  assert.match(readme, /https:\/\/clipfarmer-epx\.pages\.dev/);
  assert.match(readme, /purple and pink/);
  assert.match(readme, /Aman Dogra/);
  assert.match(readme, /@meltedlamp/);
  assert.match(readme, /@melted_lam/);
  assert.match(readme, /All rights reserved/);
  assert.match(license, /Copyright \(c\) 2026-2027 Aman Dogra\. All rights reserved\./);
  assert.match(license, /portfolio/);
  assert.match(license, /meltedlamp1@gmail\.com/);
  assert.equal(/MIT License/.test(license), false);
});
