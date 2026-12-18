#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
export const DESKTOP_ROOT = path.resolve(SCRIPT_DIR, "..");

const SEMVER = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;

export function parseSemver(version) {
  if (typeof version !== "string") {
    throw new Error("version must be a string");
  }
  const match = SEMVER.exec(version.trim());
  if (!match) {
    throw new Error(`version must be major.minor.patch, got ${version}`);
  }
  return {
    major: Number(match[1]),
    minor: Number(match[2]),
    patch: Number(match[3]),
    version: `${match[1]}.${match[2]}.${match[3]}`,
  };
}

export function parseRunNumber(runNumber) {
  const value = typeof runNumber === "number" ? runNumber : Number(String(runNumber ?? "").trim());
  if (!Number.isInteger(value) || value < 1) {
    throw new Error("GITHUB_RUN_NUMBER must be a positive integer");
  }
  return value;
}

export function computePublishVersion(packageVersion, runNumber) {
  const current = parseSemver(packageVersion);
  const patch = Math.max(current.patch, parseRunNumber(runNumber));
  return `${current.major}.${current.minor}.${patch}`;
}

export function compareSemver(left, right) {
  const a = parseSemver(left);
  const b = parseSemver(right);
  if (a.major !== b.major) return a.major - b.major;
  if (a.minor !== b.minor) return a.minor - b.minor;
  return a.patch - b.patch;
}

export function installerFileName(version) {
  return `Omni-Butler-${parseSemver(version).version}-win-x64-setup.exe`;
}

export function packageJsonPath(desktopDir = DESKTOP_ROOT) {
  return path.join(desktopDir, "package.json");
}

export function readPackageVersion(desktopDir = DESKTOP_ROOT) {
  const pkg = JSON.parse(fs.readFileSync(packageJsonPath(desktopDir), "utf8"));
  return parseSemver(pkg.version).version;
}

export function stampPackageVersion(version, desktopDir = DESKTOP_ROOT) {
  const next = parseSemver(version).version;
  const filePath = packageJsonPath(desktopDir);
  const pkg = JSON.parse(fs.readFileSync(filePath, "utf8"));
  pkg.version = next;
  fs.writeFileSync(filePath, `${JSON.stringify(pkg, null, 2)}\n`);
  return next;
}

function argValue(argv, flag) {
  const index = argv.indexOf(flag);
  if (index === -1 || index === argv.length - 1) return undefined;
  return argv[index + 1];
}

export function main(argv = process.argv.slice(2), env = process.env) {
  const desktopDir = argValue(argv, "--desktop") || DESKTOP_ROOT;
  const packageVersion = readPackageVersion(desktopDir);
  const version = computePublishVersion(packageVersion, env.GITHUB_RUN_NUMBER);
  if (argv.includes("--write")) {
    stampPackageVersion(version, desktopDir);
  }
  process.stdout.write(`${version}\n`);
  return version;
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
