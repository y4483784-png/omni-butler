import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  compareSemver,
  computePublishVersion,
  installerFileName,
  parseRunNumber,
  parseSemver,
  stampPackageVersion,
} from "../scripts/publish-version.mjs";

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const helper = path.join(desktop, "scripts", "publish-version.mjs");

function tempDesktop(version = "0.1.0") {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "omni-publish-version-"));
  fs.writeFileSync(
    path.join(dir, "package.json"),
    `${JSON.stringify({ name: "omni-butler-desktop", version }, null, 2)}\n`,
  );
  return dir;
}

test("publish version keeps major.minor and raises patch to the run number", () => {
  assert.equal(computePublishVersion("0.1.0", 9), "0.1.9");
  assert.equal(computePublishVersion("0.1.0", "10"), "0.1.10");
  assert.equal(computePublishVersion("0.1.5", 3), "0.1.5");
  assert.equal(computePublishVersion("0.1.9", 9), "0.1.9");
  assert.equal(computePublishVersion("0.2.0", 9), "0.2.9");
  assert.equal(compareSemver("0.1.9", "0.1.0") > 0, true);
  assert.equal(compareSemver("0.1.10", "0.1.9") > 0, true);
  assert.equal(installerFileName("0.1.9"), "Omni-Butler-0.1.9-win-x64-setup.exe");
});

test("publish version rejects a missing or dirty run number", () => {
  assert.throws(() => parseSemver("0.1"), /major\.minor\.patch/);
  assert.throws(() => parseRunNumber(""), /positive integer/);
  assert.throws(() => parseRunNumber("0"), /positive integer/);
  assert.throws(() => computePublishVersion("0.1.0", undefined), /positive integer/);
});

test("stamping writes package.json in the working tree only", () => {
  const dir = tempDesktop("0.1.0");
  assert.equal(stampPackageVersion("0.1.9", dir), "0.1.9");
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8")).version, "0.1.9");
  const committed = JSON.parse(fs.readFileSync(path.join(desktop, "package.json"), "utf8"));
  assert.equal(committed.version, "0.1.0");
});

test("the publish version CLI prints the computed version and can stamp a checkout", () => {
  const dir = tempDesktop("0.1.0");
  const printed = spawnSync(process.execPath, [helper, "--desktop", dir], {
    encoding: "utf8",
    env: { ...process.env, GITHUB_RUN_NUMBER: "9" },
  });
  assert.equal(printed.status, 0, printed.stderr);
  assert.equal(printed.stdout.trim(), "0.1.9");
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8")).version, "0.1.0");

  const stamped = spawnSync(process.execPath, [helper, "--desktop", dir, "--write"], {
    encoding: "utf8",
    env: { ...process.env, GITHUB_RUN_NUMBER: "9" },
  });
  assert.equal(stamped.status, 0, stamped.stderr);
  assert.equal(stamped.stdout.trim(), "0.1.9");
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8")).version, "0.1.9");

  const missing = spawnSync(process.execPath, [helper, "--desktop", dir], {
    encoding: "utf8",
    env: { ...process.env, GITHUB_RUN_NUMBER: "" },
  });
  assert.equal(missing.status, 1);
  assert.equal(JSON.parse(fs.readFileSync(path.join(desktop, "package.json"), "utf8")).version, "0.1.0");
});
