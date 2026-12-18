import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { render } from "/tmp/pele-render/node_modules/pele/dist/pele.js";

const STYLE = `<style>
.pele {
  --pele-bg: #ffffff;
  --pele-fg: #1c1c1c;
  --pele-muted: #656565;
  --pele-line: #808080;
  --pele-surface: #fcfcfc;
  --pele-surface-alt: #f1f1f1;
  --pele-border: #c9c9c9;
}
</style>`;

function injectStyle(svg) {
  if (svg.includes("<style>")) return svg;
  return svg.replace(/<svg\b([^>]*)>/, `<svg$1>${STYLE}`);
}

const names = [
  "overall",
  "startup-and-guard",
  "zero-docker-backend",
  "local-device-and-rebind",
  "confirm-and-worker",
  "frontend-and-tray",
  "quiet-auto-update",
];

const srcDir = "/tmp/win-diagrams/charts";
const outDir = process.argv[2] || "/opt/cursor/artifacts/windows-desktop";
mkdirSync(outDir, { recursive: true });
mkdirSync("/tmp/chrome-shot", { recursive: true });

for (const name of names) {
  const mmd = readFileSync(`${srcDir}/${name}.mmd`, "utf8");
  const drawn = render(mmd, {
    limit: 1_000_000,
    outputLimit: 8_000_000,
    maxEdges: 10_000,
    responsive: false,
    autoDirection: false,
    fontFamily: "WenQuanYi Micro Hei, sans-serif",
  });
  const svg = injectStyle(drawn.svg);
  writeFileSync(`${outDir}/${name}.mmd`, mmd);
  writeFileSync(`${outDir}/${name}.svg`, svg);
  const width = Math.ceil(drawn.width + 64);
  const height = Math.ceil(drawn.height + 64);
  const htmlPath = `/tmp/win-diagrams/${name}.html`;
  writeFileSync(
    htmlPath,
    `<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:#fff}svg{display:block}</style></head><body>${svg}</body></html>`,
  );
  const pngPath = `${outDir}/${name}.png`;
  const chrome = spawnSync(
    "timeout",
    [
      "12",
      "google-chrome",
      "--headless=new",
      "--disable-gpu",
      "--no-sandbox",
      "--hide-scrollbars",
      `--user-data-dir=/tmp/chrome-shot/${name}`,
      `--window-size=${Math.max(width, 900)},${Math.max(height, 700)}`,
      `--screenshot=${pngPath}`,
      `file://${htmlPath}`,
    ],
    { encoding: "utf8" },
  );
  if (!existsSync(pngPath)) {
    console.error(chrome.stderr || chrome.stdout || "chrome produced no png");
    process.exit(1);
  }
  console.log(`${name} ${width}x${height} chrome=${chrome.status}`);
}
