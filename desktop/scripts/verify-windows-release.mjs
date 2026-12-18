#!/usr/bin/env node

import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { installerFileName, parseSemver, readPackageVersion } from "./publish-version.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_ROOT = path.resolve(SCRIPT_DIR, "..");

function fail(message) {
  throw new Error(message);
}

function unquote(value) {
  const text = String(value ?? "").trim();
  if ((text.startsWith("'") && text.endsWith("'")) || (text.startsWith('"') && text.endsWith('"'))) {
    return text.slice(1, -1);
  }
  return text;
}

export function parseLatestYml(text) {
  const result = { version: "", path: "", sha512: "", files: [] };
  let currentFile = null;
  for (const raw of String(text).split(/\r?\n/)) {
    if (!raw.trim() || raw.trim().startsWith("#")) continue;
    const fileItem = raw.match(/^\s*-\s+url:\s*(.+)\s*$/);
    if (fileItem) {
      currentFile = { url: unquote(fileItem[1]), sha512: "", size: null };
      result.files.push(currentFile);
      continue;
    }
    const nested = raw.match(/^\s+(sha512|size):\s*(.+)\s*$/);
    if (nested && currentFile) {
      if (nested[1] === "sha512") currentFile.sha512 = unquote(nested[2]);
      else currentFile.size = Number(unquote(nested[2]));
      continue;
    }
    const top = raw.match(/^(version|path|sha512):\s*(.+)\s*$/);
    if (top) {
      currentFile = null;
      result[top[1]] = unquote(top[2]);
    }
  }
  return result;
}

export function sha512Base64(filePath) {
  return createHash("sha512").update(fs.readFileSync(filePath)).digest("base64");
}

export function collectReleaseAssets(dir, version) {
  const expectedVersion = parseSemver(version).version;
  const releaseDir = path.resolve(dir);
  const exeName = installerFileName(expectedVersion);
  const assets = [
    path.join(releaseDir, exeName),
    path.join(releaseDir, "latest.yml"),
  ];
  const blockmap = path.join(releaseDir, `${exeName}.blockmap`);
  if (fs.existsSync(blockmap)) assets.push(blockmap);
  for (const asset of assets) {
    if (!fs.existsSync(asset)) fail(`missing release asset ${path.basename(asset)}`);
  }
  return assets;
}

export function verifyWindowsRelease({ version, dir, appUpdateYmlPath } = {}) {
  const expectedVersion = parseSemver(version).version;
  const expectedName = installerFileName(expectedVersion);
  const releaseDir = path.resolve(dir);
  const exePath = path.join(releaseDir, expectedName);
  const latestPath = path.join(releaseDir, "latest.yml");
  const updatePath = appUpdateYmlPath
    || path.join(releaseDir, "win-unpacked", "resources", "app-update.yml");
  if (!fs.existsSync(exePath)) fail(`missing installer ${expectedName}`);
  if (!fs.existsSync(latestPath)) fail("missing latest.yml");
  if (!fs.existsSync(updatePath)) fail(`missing ${updatePath}`);
  const updateText = fs.readFileSync(updatePath, "utf8");
  if (/publisherName/.test(updateText)) {
    fail("app-update.yml must omit publisherName");
  }

  const latest = parseLatestYml(fs.readFileSync(latestPath, "utf8"));
  const size = fs.statSync(exePath).size;
  const sha512 = sha512Base64(exePath);

  if (latest.version !== expectedVersion) {
    fail(`latest.yml version ${latest.version} does not match ${expectedVersion}`);
  }
  if (latest.path !== expectedName) {
    fail(`latest.yml path ${latest.path} does not match ${expectedName}`);
  }
  if (latest.sha512 !== sha512) {
    fail("latest.yml sha512 does not match the installer");
  }
  if (latest.files.length === 0) fail("latest.yml files list is empty");
  for (const file of latest.files) {
    if (file.url !== expectedName) {
      fail(`latest.yml files[].url ${file.url} does not match ${expectedName}`);
    }
    if (file.size !== size) {
      fail(`latest.yml files[].size ${file.size} does not match ${size}`);
    }
    if (file.sha512 !== sha512) {
      fail("latest.yml files[].sha512 does not match the installer");
    }
  }
  return {
    version: expectedVersion,
    path: expectedName,
    size,
    sha512,
    files: collectReleaseAssets(releaseDir, expectedVersion),
  };
}

function argValue(argv, name) {
  const index = argv.indexOf(name);
  if (index < 0 || index === argv.length - 1) return "";
  return argv[index + 1];
}

function main(argv = process.argv.slice(2)) {
  const desktopDir = argValue(argv, "--desktop") || DESKTOP_ROOT;
  const version = argValue(argv, "--version") || readPackageVersion(desktopDir);
  const dir = argValue(argv, "--dir") || path.join(desktopDir, "release");
  const appUpdateYmlPath = argValue(argv, "--app-update") || undefined;
  const result = verifyWindowsRelease({ version, dir, appUpdateYmlPath });
  process.stdout.write(`verified ${result.path} ${result.size} ${result.sha512}\n`);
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
