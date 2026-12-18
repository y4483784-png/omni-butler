#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP = path.resolve(SCRIPT_DIR, "..");
const REPO = path.resolve(DESKTOP, "..");

const REQUIRED_PACKAGES = [
  "fastapi",
  "uvicorn",
  "python-multipart",
  "pydantic",
  "pydantic-settings",
  "sqlalchemy",
  "bcrypt",
  "itsdangerous",
  "cryptography",
  "PyYAML",
  "httpx",
  "openai",
  "langgraph",
  "python-docx",
  "openpyxl",
  "pypdf",
  "pymupdf",
];

const EXCLUDED_PACKAGES = [
  "celery",
  "redis",
  "boto3",
  "qdrant-client",
  "psycopg",
  "ragas",
  "datasets",
  "langchain-openai",
  "docker",
  "pytest",
];

function read(rel) {
  return fs.readFileSync(path.join(REPO, rel), "utf8");
}

function fail(message) {
  throw new Error(message);
}

function packageName(line) {
  return line.split(/[<>=!\[]/, 1)[0].trim();
}

function checkRequirements() {
  const text = read("backend/requirements-desktop.txt");
  const names = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#"))
    .map(packageName);
  for (const name of REQUIRED_PACKAGES) {
    if (!names.includes(name)) fail(`requirements-desktop.txt is missing ${name}`);
  }
  for (const name of EXCLUDED_PACKAGES) {
    if (names.includes(name)) fail(`requirements-desktop.txt still includes ${name}`);
  }
}

function checkRuntimeEntry() {
  const text = read("desktop/runtime_entry.py");
  for (const command of ["backend", "tool-worker", "py", "reset-admin-password"]) {
    if (!text.includes(`"${command}"`) && !text.includes(`'${command}'`)) {
      fail(`runtime_entry.py is missing subcommand ${command}`);
    }
  }
}

function checkFrozenInterpreter() {
  const text = read("packages/hermes_basic_tools/vendor/tools/file_operations.py");
  if (!text.includes('getattr(sys, "frozen", False)')) {
    fail("file_operations.py does not branch on a frozen runtime");
  }
  if (!text.includes('return f\'"{sys.executable}" py\'')) {
    fail("frozen _python_interpreter_cmd() does not return the executable plus py");
  }
}

function checkBuilder() {
  const text = read("desktop/electron-builder.yml");
  for (const needle of [
    "perMachine: false",
    "oneClick: false",
    "allowElevation: false",
    "packElevateHelper: false",
    "provider: github",
    "to: frontend",
    "to: runtime",
    "to: mingit",
    "to: tray",
  ]) {
    if (!text.includes(needle)) fail(`electron-builder.yml is missing ${needle}`);
  }
  if (/^\s*publisherName\s*:/m.test(text)) {
    fail("electron-builder.yml must omit publisherName");
  }
}

function checkPackageJson() {
  const pkg = JSON.parse(read("desktop/package.json"));
  if (!pkg.devDependencies || !pkg.devDependencies["electron-builder"]) {
    fail("desktop/package.json is missing electron-builder");
  }
  if (!pkg.devDependencies.electron) {
    fail("desktop/package.json must keep electron in devDependencies");
  }
  if (pkg.dependencies && pkg.dependencies.electron) {
    fail("electron-builder rejects electron in dependencies");
  }
  if (!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(pkg.version || "")) {
    fail("desktop/package.json version must stay a clean major.minor.patch");
  }
  for (const script of ["setup:mingit", "build:python", "build:frontend", "dist:win"]) {
    if (!pkg.scripts || !pkg.scripts[script]) fail(`desktop/package.json is missing script ${script}`);
  }
  if (!pkg.scripts["dist:win"].includes("--publish never")) {
    fail("desktop/package.json dist:win must keep --publish never");
  }
}

function checkWorkflow() {
  const text = read(".github/workflows/desktop-windows-build.yml");
  for (const needle of [
    "windows-latest",
    "3.11",
    "latest.yml",
    "setup.exe",
    "workflow_dispatch",
    "contents: write",
    "publish-version.mjs --write",
    "verify-windows-release.mjs",
    "publish-github-release.mjs",
    "github.ref == 'refs/heads/release'",
    "inputs.publish == true",
    "omni-butler-windows",
  ]) {
    if (!text.includes(needle)) fail(`desktop-windows-build.yml is missing ${needle}`);
  }
  if (text.includes("git commit") || text.includes("git push")) {
    fail("desktop-windows-build.yml must not commit or push the stamped version");
  }
  for (const script of [
    "desktop/scripts/publish-version.mjs",
    "desktop/scripts/verify-windows-release.mjs",
    "desktop/scripts/publish-github-release.mjs",
  ]) {
    if (!fs.existsSync(path.join(REPO, script))) fail(`${script} is missing`);
  }
}

function checkMinGitScript() {
  const text = read("desktop/scripts/setup-mingit.mjs");
  for (const needle of [
    "2.55.0.3",
    "f48e2d2dc74a24454adc6d8fd0ac25bf9c2386f19cfb06202b9465aaad4f9f05",
    "OMNI_MINGIT_ARCHIVE",
    "OMNI_MINGIT_URL",
    "bash.exe",
    "dev",
    "shm",
  ]) {
    if (!text.includes(needle)) fail(`setup-mingit.mjs is missing ${needle}`);
  }
}

checkRequirements();
checkRuntimeEntry();
checkFrozenInterpreter();
checkBuilder();
checkPackageJson();
checkWorkflow();
checkMinGitScript();
console.log("desktop packaging contract ok");
