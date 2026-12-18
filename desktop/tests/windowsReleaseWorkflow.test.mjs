import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const workflowPath = path.join(repo, ".github", "workflows", "desktop-windows-build.yml");
const PUBLISH_IF = "if: (github.event_name == 'push' && github.ref == 'refs/heads/release') || (github.event_name == 'workflow_dispatch' && inputs.publish == true)";

test("the Windows workflow publishes only on release push or explicit dispatch", () => {
  const workflow = fs.readFileSync(workflowPath, "utf8");
  const pkg = JSON.parse(fs.readFileSync(path.join(repo, "desktop", "package.json"), "utf8"));

  assert.equal(pkg.version, "0.1.0");
  assert.match(pkg.scripts["dist:win"], /--publish never/);
  assert.match(workflow, /pull_request:/);
  assert.match(workflow, /branches:\s*\["release"\]/);
  assert.match(workflow, /workflow_dispatch:/);
  assert.match(workflow, /publish:/);
  assert.match(workflow, /default:\s*false/);
  assert.match(workflow, /contents:\s*write/);
  assert.match(workflow, /publish-version\.mjs --write/);
  assert.match(workflow, /verify-windows-release\.mjs/);
  assert.match(workflow, /publish-github-release\.mjs/);
  assert.match(workflow, /omni-butler-windows/);
  assert.match(workflow, /publisherName/);
  assert.equal(workflow.includes("git commit"), false);
  assert.equal(workflow.includes("git push"), false);

  const stampIndex = workflow.indexOf("Stamp publish version");
  const buildIndex = workflow.indexOf("Build Windows installer");
  const verifyIndex = workflow.indexOf("Verify release metadata");
  const uploadIndex = workflow.indexOf("Upload installer artifacts");
  const publishIndex = workflow.indexOf("Publish GitHub Release");
  assert.ok(stampIndex > 0 && buildIndex > stampIndex && verifyIndex > buildIndex);
  assert.ok(uploadIndex > verifyIndex && publishIndex > uploadIndex);
  assert.equal(workflow.split(PUBLISH_IF).length - 1, 3);
  assert.equal(workflow.slice(uploadIndex, publishIndex).includes("if:"), false);
});
