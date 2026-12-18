import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { publishGithubRelease } from "../scripts/publish-github-release.mjs";
import { parseLatestYml, verifyWindowsRelease } from "../scripts/verify-windows-release.mjs";

const SHA = "a847b302f8387e88ab3eb92f97b56e90fc867ac1";

function sha512Base64(buffer) {
  return createHash("sha512").update(buffer).digest("base64");
}

function writeReleaseFixture({ version = "0.1.9", body = "installer-bytes", tamper, publisherName = false } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "omni-win-release-"));
  const exeName = `Omni-Butler-${version}-win-x64-setup.exe`;
  const exePath = path.join(dir, exeName);
  const bytes = Buffer.from(body);
  fs.writeFileSync(exePath, bytes);
  const sha512 = sha512Base64(bytes);
  const size = bytes.length;
  const latest = {
    version,
    path: exeName,
    sha512,
    size,
    url: exeName,
    ...(tamper || {}),
  };
  fs.writeFileSync(
    path.join(dir, "latest.yml"),
    [
      `version: ${latest.version}`,
      "files:",
      `  - url: ${latest.url}`,
      `    sha512: ${latest.sha512}`,
      `    size: ${latest.size}`,
      `path: ${latest.path}`,
      `sha512: ${latest.sha512}`,
      "",
    ].join("\n"),
  );
  fs.writeFileSync(path.join(dir, `${exeName}.blockmap`), "blockmap");
  const unpacked = path.join(dir, "win-unpacked", "resources");
  fs.mkdirSync(unpacked, { recursive: true });
  fs.writeFileSync(
    path.join(unpacked, "app-update.yml"),
    publisherName
      ? "provider: github\npublisherName: Omni-Butler\n"
      : "provider: github\nowner: y4483784-png\nrepo: omni-butler\n",
  );
  return { dir, exeName, sha512, size };
}

function fakeGh(state) {
  const calls = [];
  function gh(args) {
    calls.push(args);
    if (args[0] === "release" && args[1] === "view" && args[2] && !String(args[2]).startsWith("-")) {
      const tag = args[2];
      if (state.releases.has(tag)) {
        return { status: 0, stdout: JSON.stringify({ tagName: tag, isDraft: false, isPrerelease: false }), stderr: "" };
      }
      return { status: 1, stdout: "", stderr: "release not found" };
    }
    if (args[0] === "release" && args[1] === "view") {
      if (!state.latest) return { status: 1, stdout: "", stderr: "release not found" };
      return { status: 0, stdout: `${state.latest}\n`, stderr: "" };
    }
    if (args[0] === "release" && args[1] === "create") {
      if (state.failCreateOnce) {
        state.failCreateOnce = false;
        state.releases.add(args[2]);
        state.latest = args[2];
        return { status: 1, stdout: "", stderr: "already exists" };
      }
      const tag = args[2];
      state.releases.add(tag);
      state.latest = tag;
      return { status: 0, stdout: "", stderr: "" };
    }
    if (args[0] === "release" && (args[1] === "upload" || args[1] === "edit")) {
      return { status: 0, stdout: "", stderr: "" };
    }
    return { status: 1, stdout: "", stderr: `unexpected gh ${args.join(" ")}` };
  }
  return { gh, calls };
}

test("latest.yml verification accepts a matching installer and rejects a mismatch", () => {
  const good = writeReleaseFixture();
  const verified = verifyWindowsRelease({ version: "0.1.9", dir: good.dir });
  assert.equal(verified.path, good.exeName);
  assert.equal(verified.size, good.size);
  assert.equal(verified.sha512, good.sha512);
  assert.equal(verified.files.some((file) => file.endsWith(".blockmap")), true);

  const parsed = parseLatestYml(fs.readFileSync(path.join(good.dir, "latest.yml"), "utf8"));
  assert.equal(parsed.files[0].url, good.exeName);

  const badSize = writeReleaseFixture({ tamper: { size: 1 } });
  assert.throws(() => verifyWindowsRelease({ version: "0.1.9", dir: badSize.dir }), /size/);

  const badHash = writeReleaseFixture({ tamper: { sha512: "aaaa" } });
  assert.throws(() => verifyWindowsRelease({ version: "0.1.9", dir: badHash.dir }), /sha512/);

  const badName = writeReleaseFixture({ tamper: { url: "other.exe", path: "other.exe" } });
  assert.throws(() => verifyWindowsRelease({ version: "0.1.9", dir: badName.dir }), /does not match/);

  const signed = writeReleaseFixture({ publisherName: true });
  assert.throws(() => verifyWindowsRelease({ version: "0.1.9", dir: signed.dir }), /publisherName/);
});

test("GitHub Release publishing creates once and clobbers assets on rerun", () => {
  const fixture = writeReleaseFixture();
  const state = { releases: new Set(), latest: "" };
  const first = fakeGh(state);
  const created = publishGithubRelease({
    version: "0.1.9",
    sha: SHA,
    dir: fixture.dir,
    gh: first.gh,
  });
  assert.equal(created.created, true);
  assert.equal(created.tag, "v0.1.9");
  const createCall = first.calls.find((args) => args[1] === "create");
  assert.ok(createCall);
  assert.equal(createCall.includes("--draft=false"), true);
  assert.equal(createCall.includes("--prerelease=false"), true);
  assert.equal(createCall.includes("--latest"), true);
  assert.equal(createCall.includes("--target"), true);
  assert.equal(createCall.includes(SHA), true);
  assert.equal(createCall.includes("y4483784-png/omni-butler"), true);
  assert.equal(createCall.some((arg) => arg.endsWith(fixture.exeName)), true);
  assert.equal(createCall.some((arg) => arg.endsWith("latest.yml")), true);
  assert.equal(createCall.some((arg) => arg.endsWith(".blockmap")), true);

  const second = fakeGh(state);
  const updated = publishGithubRelease({
    version: "0.1.9",
    sha: SHA,
    dir: fixture.dir,
    gh: second.gh,
  });
  assert.equal(updated.created, false);
  assert.equal(second.calls.some((args) => args[1] === "create"), false);
  const uploadCall = second.calls.find((args) => args[1] === "upload");
  assert.ok(uploadCall);
  assert.equal(uploadCall.includes("--clobber"), true);
  const editCall = second.calls.find((args) => args[1] === "edit");
  assert.ok(editCall);
  assert.equal(editCall.includes("--draft=false"), true);
  assert.equal(editCall.includes("--prerelease=false"), true);
  assert.equal(editCall.includes("--target"), true);

  const raced = writeReleaseFixture();
  const raceState = { releases: new Set(), latest: "", failCreateOnce: true };
  const raceGh = fakeGh(raceState);
  const recovered = publishGithubRelease({
    version: "0.1.9",
    sha: SHA,
    dir: raced.dir,
    gh: raceGh.gh,
  });
  assert.equal(recovered.created, false);
  assert.equal(raceGh.calls.some((args) => args[1] === "upload" && args.includes("--clobber")), true);

  const older = writeReleaseFixture({ version: "0.1.8", body: "older-installer" });
  const olderState = { releases: new Set(["v0.1.8"]), latest: "v0.1.9" };
  const olderGh = fakeGh(olderState);
  publishGithubRelease({
    version: "0.1.8",
    sha: SHA,
    dir: older.dir,
    gh: olderGh.gh,
  });
  const olderEdit = olderGh.calls.find((args) => args[1] === "edit");
  assert.ok(olderEdit);
  assert.equal(olderEdit.includes("--latest=false"), true);
  assert.equal(olderEdit.some((arg) => arg === "--latest"), false);
});
