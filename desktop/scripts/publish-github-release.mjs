#!/usr/bin/env node

import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { compareSemver, parseSemver, readPackageVersion } from "./publish-version.mjs";
import { collectReleaseAssets, verifyWindowsRelease } from "./verify-windows-release.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_ROOT = path.resolve(SCRIPT_DIR, "..");
export const DEFAULT_REPO = "y4483784-png/omni-butler";

const SHA = /^[0-9a-f]{40}$/i;

function fail(message) {
  throw new Error(message);
}

export function releaseTag(version) {
  return `v${parseSemver(version).version}`;
}

export function defaultGh(args) {
  return spawnSync("gh", args, { encoding: "utf8" });
}

function ghOutput(result) {
  return `${result && result.stdout ? result.stdout : ""}${result && result.stderr ? result.stderr : ""}`;
}

function isMissingRelease(result) {
  return /release not found|HTTP 404|not found/i.test(ghOutput(result));
}

function ghOrThrow(gh, args) {
  const result = gh(args);
  if (!result || result.status !== 0) {
    fail(ghOutput(result).trim() || "gh failed");
  }
  return result;
}

export function viewRelease(tag, { gh = defaultGh, repo = DEFAULT_REPO } = {}) {
  const result = gh(["release", "view", tag, "--repo", repo, "--json", "tagName,isDraft,isPrerelease"]);
  if (result && result.status === 0) {
    return JSON.parse(result.stdout);
  }
  if (isMissingRelease(result)) return null;
  fail(`gh release view ${tag} failed: ${ghOutput(result).trim()}`);
}

function latestPublishedVersion(gh, repo) {
  const result = gh(["release", "view", "--repo", repo, "--json", "tagName", "--jq", ".tagName"]);
  if (!result || result.status !== 0) {
    if (isMissingRelease(result) || /no releases/i.test(ghOutput(result))) return "";
    fail(`gh release view latest failed: ${ghOutput(result).trim()}`);
  }
  const tag = String(result.stdout || "").trim();
  if (!tag) return "";
  return tag.startsWith("v") ? tag.slice(1) : tag;
}

function shouldMarkLatest(gh, repo, version) {
  const latest = latestPublishedVersion(gh, repo);
  if (!latest) return true;
  try {
    return compareSemver(version, latest) >= 0;
  } catch {
    return true;
  }
}

export function publishGithubRelease({
  version,
  sha,
  dir,
  repo = DEFAULT_REPO,
  gh = defaultGh,
} = {}) {
  const expectedVersion = parseSemver(version).version;
  if (!SHA.test(String(sha || ""))) fail("sha must be a 40-character commit id");
  verifyWindowsRelease({ version: expectedVersion, dir });
  const tag = releaseTag(expectedVersion);
  const assets = collectReleaseAssets(dir, expectedVersion);
  const markLatest = shouldMarkLatest(gh, repo, expectedVersion);
  const latestFlag = markLatest ? "--latest" : "--latest=false";
  const title = `Omni-Butler ${expectedVersion}`;
  const notes = `Windows desktop ${expectedVersion}`;

  const existing = viewRelease(tag, { gh, repo });
  if (!existing) {
    const created = gh([
      "release",
      "create",
      tag,
      ...assets,
      "--repo",
      repo,
      "--target",
      sha,
      "--title",
      title,
      "--notes",
      notes,
      "--draft=false",
      "--prerelease=false",
      latestFlag,
    ]);
    if (created && created.status === 0) {
      return { tag, created: true, assets };
    }
    const raced = viewRelease(tag, { gh, repo });
    if (!raced) {
      fail(`gh release create ${tag} failed: ${ghOutput(created).trim()}`);
    }
  }

  ghOrThrow(gh, ["release", "upload", tag, ...assets, "--repo", repo, "--clobber"]);
  ghOrThrow(gh, [
    "release",
    "edit",
    tag,
    "--repo",
    repo,
    "--draft=false",
    "--prerelease=false",
    latestFlag,
    "--target",
    sha,
    "--title",
    title,
    "--notes",
    notes,
  ]);
  return { tag, created: false, assets };
}

function argValue(argv, name) {
  const index = argv.indexOf(name);
  if (index < 0 || index === argv.length - 1) return "";
  return argv[index + 1];
}

function main(argv = process.argv.slice(2), env = process.env) {
  const desktopDir = argValue(argv, "--desktop") || DESKTOP_ROOT;
  const version = argValue(argv, "--version") || readPackageVersion(desktopDir);
  const sha = argValue(argv, "--sha") || env.GITHUB_SHA;
  const dir = argValue(argv, "--dir") || path.join(desktopDir, "release");
  const repo = argValue(argv, "--repo") || env.GITHUB_REPOSITORY || DEFAULT_REPO;
  if (!sha) fail("missing --sha");
  const result = publishGithubRelease({ version, sha, dir, repo });
  process.stdout.write(`${result.created ? "created" : "updated"} ${result.tag}\n`);
}

const invokedDirectly = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (invokedDirectly) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`${error && error.message ? error.message : error}\n`);
    process.exit(1);
  }
}
