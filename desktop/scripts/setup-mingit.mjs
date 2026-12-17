#!/usr/bin/env node
// Adapted from LobsterAI scripts/setup-mingit.js @ 4ca5f8500f2c2175bf95317cef560f4a98f03dd2 (MIT)
// and Eigent scripts/preinstall-deps.js installMinGit @ 1986c1938244f9a6c11379084701045ce3029896 (Apache-2.0).
// See desktop/THIRD_PARTY_NOTICES.md.

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pipeline } from "node:stream/promises";
import { Readable } from "node:stream";
import { fileURLToPath } from "node:url";

export const MINGIT_VERSION = "2.55.0.3";
export const MINGIT_FILE = `MinGit-${MINGIT_VERSION}-64-bit.zip`;
export const MINGIT_SHA256 = "f48e2d2dc74a24454adc6d8fd0ac25bf9c2386f19cfb06202b9465aaad4f9f05";
export const DEFAULT_MINGIT_URL =
  `https://github.com/git-for-windows/git/releases/download/v2.55.0.windows.3/${MINGIT_FILE}`;

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_ROOT = path.resolve(SCRIPT_DIR, "..");
export const OUTPUT_DIR = path.join(DESKTOP_ROOT, "resources", "mingit");
const DEFAULT_ARCHIVE_PATH = path.join(DESKTOP_ROOT, "resources", MINGIT_FILE);
const VERSION_MARKER = ".omni-mingit-version";
const RUNTIME_DIRS = [path.join("dev", "shm"), path.join("dev", "mqueue")];
const DIRS_TO_PRUNE = [
  "doc",
  "ReleaseNotes.html",
  path.join("mingw64", "doc"),
  path.join("mingw64", "share", "doc"),
  path.join("mingw64", "share", "man"),
  path.join("mingw64", "share", "git-gui"),
  path.join("mingw64", "libexec", "git-core", "git-gui"),
  path.join("mingw64", "libexec", "git-core", "git-gui--askpass"),
  path.join("usr", "share", "doc"),
  path.join("usr", "share", "man"),
  path.join("usr", "share", "vim"),
  path.join("usr", "share", "perl5"),
  path.join("usr", "lib", "perl5"),
];

function parseArgs(argv) {
  return { required: argv.includes("--required") };
}

function resolveInputPath(input) {
  if (typeof input !== "string") return null;
  const trimmed = input.trim();
  if (!trimmed) return null;
  return path.isAbsolute(trimmed) ? trimmed : path.resolve(process.cwd(), trimmed);
}

function isNonEmptyFile(filePath) {
  try {
    return fs.statSync(filePath).isFile() && fs.statSync(filePath).size > 0;
  } catch {
    return false;
  }
}

export function sha256File(filePath) {
  return createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

export function findMinGitBash(baseDir = OUTPUT_DIR) {
  const candidates = [
    path.join(baseDir, "usr", "bin", "bash.exe"),
    path.join(baseDir, "bin", "bash.exe"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return null;
}

function ensureBashFromMinGitSh(baseDir) {
  const existing = findMinGitBash(baseDir);
  if (existing) return existing;
  const shPath = path.join(baseDir, "usr", "bin", "sh.exe");
  const bashPath = path.join(baseDir, "usr", "bin", "bash.exe");
  if (!fs.existsSync(shPath)) return null;
  fs.copyFileSync(shPath, bashPath);
  return bashPath;
}

async function downloadArchive(url, destination) {
  const response = await fetch(url, { redirect: "follow" });
  if (!response.ok || !response.body) {
    throw new Error(`Download failed (${response.status} ${response.statusText}) for ${url}`);
  }
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  const tmpFile = `${destination}.download`;
  try {
    const stream = fs.createWriteStream(tmpFile);
    await pipeline(Readable.fromWeb(response.body), stream);
    if (!isNonEmptyFile(tmpFile)) throw new Error("Downloaded archive is empty.");
    fs.renameSync(tmpFile, destination);
  } catch (error) {
    fs.rmSync(tmpFile, { force: true });
    throw error;
  }
}

function assertChecksum(archivePath) {
  const actual = sha256File(archivePath);
  if (actual !== MINGIT_SHA256) {
    throw new Error(`MinGit checksum mismatch: expected ${MINGIT_SHA256}, received ${actual}`);
  }
}

function extractZip(archivePath, destination) {
  if (fs.existsSync(destination)) fs.rmSync(destination, { recursive: true, force: true });
  fs.mkdirSync(destination, { recursive: true });
  const command = process.platform === "win32" ? "tar" : "unzip";
  const args = process.platform === "win32"
    ? ["-xf", archivePath, "-C", destination]
    : ["-q", "-o", archivePath, "-d", destination];
  const result = spawnSync(command, args, { stdio: "inherit" });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} extraction failed with exit code ${result.status}`);
}

function pruneUnneededFiles(baseDir) {
  for (const relPath of DIRS_TO_PRUNE) {
    const fullPath = path.join(baseDir, relPath);
    if (fs.existsSync(fullPath)) fs.rmSync(fullPath, { recursive: true, force: true });
  }
}

function ensureRuntimeDirs(baseDir) {
  for (const relPath of RUNTIME_DIRS) {
    fs.mkdirSync(path.join(baseDir, relPath), { recursive: true });
  }
}

function selfCheckBash(bashPath) {
  if (!bashPath || !fs.existsSync(bashPath)) {
    throw new Error("MinGit bash.exe is missing after preparation.");
  }
  if (process.platform !== "win32") return;
  const result = spawnSync(bashPath, ["-c", "exit 0"], {
    stdio: "ignore",
    windowsHide: true,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`MinGit bash.exe self-check failed with exit code ${result.status}`);
  }
}

async function resolveArchive(required) {
  const envArchive = resolveInputPath(process.env.OMNI_MINGIT_ARCHIVE);
  if (envArchive) {
    if (!isNonEmptyFile(envArchive)) {
      throw new Error(`OMNI_MINGIT_ARCHIVE points to an invalid file: ${envArchive}`);
    }
    return envArchive;
  }
  if (isNonEmptyFile(DEFAULT_ARCHIVE_PATH)) return DEFAULT_ARCHIVE_PATH;

  const urlFromEnv = typeof process.env.OMNI_MINGIT_URL === "string" ? process.env.OMNI_MINGIT_URL.trim() : "";
  const downloadUrl = urlFromEnv || DEFAULT_MINGIT_URL;
  try {
    await downloadArchive(downloadUrl, DEFAULT_ARCHIVE_PATH);
    return DEFAULT_ARCHIVE_PATH;
  } catch (error) {
    if (required) {
      throw new Error(
        "Unable to obtain MinGit archive. Set OMNI_MINGIT_ARCHIVE to a local zip or OMNI_MINGIT_URL to a mirror. "
        + `${error instanceof Error ? error.message : String(error)}`,
      );
    }
    console.warn(`[setup-mingit] skip: ${error instanceof Error ? error.message : String(error)}`);
    return null;
  }
}

export async function setupMinGit(options = {}) {
  const required = Boolean(options.required);
  const outputDir = options.outputDir || OUTPUT_DIR;
  const shouldRun = process.platform === "win32" || required || process.env.OMNI_SETUP_MINGIT_FORCE === "1";
  if (!shouldRun) {
    console.log("[setup-mingit] Skip on non-Windows host (pass --required to force).");
    return { ok: true, skipped: true, bashPath: null };
  }

  const marker = path.join(outputDir, VERSION_MARKER);
  const existingBash = findMinGitBash(outputDir);
  if (
    existingBash
    && fs.existsSync(marker)
    && fs.readFileSync(marker, "utf8").trim() === MINGIT_VERSION
    && fs.existsSync(path.join(outputDir, "cmd", "git.exe"))
  ) {
    ensureRuntimeDirs(outputDir);
    selfCheckPrepared(outputDir, existingBash);
    return { ok: true, skipped: false, bashPath: existingBash };
  }

  const archivePath = await resolveArchive(required);
  if (!archivePath) return { ok: true, skipped: true, bashPath: null };
  assertChecksum(archivePath);
  extractZip(archivePath, outputDir);
  pruneUnneededFiles(outputDir);
  ensureRuntimeDirs(outputDir);
  const bashPath = ensureBashFromMinGitSh(outputDir);
  selfCheckPrepared(outputDir, bashPath);
  fs.writeFileSync(marker, `${MINGIT_VERSION}\n`, "utf8");
  return { ok: true, skipped: false, bashPath };
}

function selfCheckPrepared(outputDir, bashPath) {
  if (!fs.existsSync(path.join(outputDir, "cmd", "git.exe"))) {
    throw new Error("MinGit cmd/git.exe is missing after preparation.");
  }
  selfCheckBash(bashPath);
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const result = await setupMinGit({ required: args.required });
  if (result.bashPath) console.log(`[setup-mingit] ready: ${result.bashPath}`);
}

const invokedDirectly = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (invokedDirectly) {
  main().catch((error) => {
    console.error("[setup-mingit] ERROR:", error instanceof Error ? error.message : String(error));
    process.exit(1);
  });
}
