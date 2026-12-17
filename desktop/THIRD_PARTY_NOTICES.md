# Third-party notices

The desktop shell adapts behavior from the projects below. Each file header names the upstream file, commit, and license. nanoMuse is GPL-3.0. None of its source is included. The slow-start wait is an independent implementation.

## OpenMausBot

- Repository: https://github.com/milind-soni/OpenMausBot
- Commit: 1ca63f8214f9c1f3d17ce75a3d0861cb17c9b0f3
- License: Apache-2.0
- Files consulted: `electron/single-instance.mjs`, `electron/server-supervisor.mjs`
- Used for the single-instance lock release and the 1s/2s/4s backoff that clears after 60 seconds.

## Eigent

- Repository: https://github.com/eigent-ai/eigent
- Commit: 4a628e8098e3570cec0a367668dc669f8d12b32b
- License: Apache-2.0
- File consulted: `electron/main/desktopIdentity.ts`
- Used for the `desk_` instance id and the exclusive `wx` create.

## OpenSuperBot

- Repository: https://github.com/wolfqing/OpenSuperBot
- Commit: d95990d326655718389ae34b9d4b202403f0e9f7
- License: MIT
- Copyright (c) 2026 wolfqing and OpenSuperBot contributors
- File consulted: `desktop/src/supervisor.ts`
- Used for `StringDecoder` UTF-8 line buffering.

## Goose

- Repository: https://github.com/aaif-goose/goose
- Commit: 15bc94d1c883200e0a0443f3df7e9f7c948d017a
- License: Apache-2.0
- File consulted: `ui/desktop/src/gooseServe.ts`
- Used for the `127.0.0.1` port probe, `windowsHide`, and `taskkill /pid /f /t` on quit only.

## FullDots

- Repository: https://github.com/asasemahmed/FullDots
- Commit: a98c7a927cc0ff41d33692e92ebd1c1f9a2dbae7
- License: MIT
- Copyright (c) Atai Barkai
- Copyright (c) 2026 asemabdallah (FullDots modifications)
- File consulted: `desktop/index.html`
- Used for the waiting page and the failure actions.

## DS-Bot

- Repository: https://github.com/Fei-Craft/DS-Bot
- Commit: 9f5c1ee38f2e6da145afeed8e3559384089d22b6
- License: Apache-2.0
- File consulted: `app/src/start-window.mjs`
- Used for showing the window after the first paint, with a 2 second fallback.
- Also adapted `app/src/shell.mjs` @ 8f6705615c64f4d4ff4c163d569c853658af1bd1 for close-to-tray and Windows session-end, and `app/src/notifications.mjs` @ d8f5996be175df1063b319906458671500792a6c for focus suppression, a 50 banner cap, a 10 minute TTL, and a single click.

## LobsterAI

- Repository: https://github.com/netease-youdao/LobsterAI
- Commit: 487e224a1f28633f541716083082aab6af40956a
- License: MIT
- Copyright (c) NetEase Youdao
- File consulted: `src/main/trayManager.ts`
- Used for tray icon path resolution, the tooltip, and the click and context menu.

## Hermes

- Repository: https://github.com/NousResearch/hermes-agent
- Commit: 786b952eb72e0e94f1c398cc790cfb69393fd15b
- License: MIT
- File consulted: `apps/desktop/electron/minimize-to-tray.ts`
- Used for Windows `blur` plus `setSkipTaskbar(true)` on hide, and for `.tmp` then rename when writing settings.

## Nod

- Repository: https://github.com/n8n-io/nod
- Commit: 3a2c01f8d7101f592db0ff71318df503e2b82759
- License: Apache-2.0
- Files consulted: `desktop/main/login-item.mjs`, `desktop/main/main.mjs` @ a59f5896ff60193346475b3844e03ab08455c726
- Used for `setLoginItemSettings({ openAtLogin, args: ['--background'] })`, `executableWillLaunchAtLogin` read-back, and rollback when the write does not stick. The Squirrel login-item stub is not used.

## OpenMausBot notifications

- Repository: https://github.com/milind-soni/OpenMausBot
- Commit: ea3099e7ebf6844a8999871d309e2bb8250e8ad7
- License: Apache-2.0
- File consulted: `electron/desktop-notifications.mjs`
- Used for the Windows `ToastEnabled` registry read and the HRESULT refusal check.

## LobsterAI MinGit setup

- Repository: https://github.com/netease-youdao/LobsterAI
- Commit: 4ca5f8500f2c2175bf95317cef560f4a98f03dd2
- License: MIT
- Copyright (c) 2026 NetEase Youdao
- File consulted: `scripts/setup-mingit.js`
- Used for MinGit preparation, pruning, offline and mirror archive variables, runtime `dev/shm` directories, and `bash.exe` detection.

## Eigent MinGit pin

- Repository: https://github.com/eigent-ai/eigent
- Commit: 1986c1938244f9a6c11379084701045ce3029896
- License: Apache-2.0
- File consulted: `scripts/preinstall-deps.js` `installMinGit`
- Used for the MinGit 2.55.0.3 pin, hardcoded SHA256, version marker, and `cmd/git.exe` presence check. The uv venv packaging is not used.

## Goose NSIS

- Repository: https://github.com/aaif-goose/goose
- Commit: dd17bf2021f3fb3b326c471593c352e1b0d62bbd
- License: Apache-2.0
- File consulted: `ui/desktop/electron-builder.nsis.yml`
- Used for per-user NSIS settings and the installer channel marker written at install time.

## Goose auto-update feed

- Repository: https://github.com/aaif-goose/goose
- Commit: dd17bf2021f3fb3b326c471593c352e1b0d62bbd
- License: Apache-2.0
- File consulted: `ui/desktop/src/utils/autoUpdater.ts`
- Used for the electron-updater GitHub Releases feed. NSIS updates stay gated on `.installer-channel`. Goose ZIP fallback is not used.

## OpenMausBot quiet update

- Repository: https://github.com/milind-soni/OpenMausBot
- Commit: 0674580efe916bd6853dcaa52ec452f4b052f10b
- License: Apache-2.0
- Files consulted: `electron/updater.mjs`, `electron/update-when-quiet.mjs`, `electron/update-when-quiet-main.mjs`, `server/move-waits.ts`
- Used for unsigned updates that omit `publisherName`, `powerSaveBlocker` during download, a 10 second resume delay, a 3-try quiet install limit, hold and release around install, away and out-of-sight windows, and reopening hidden. The 30 minute wait ceiling is a design reference. The Python busy probe already applies it.

## OpenMausBot electron-builder

- Repository: https://github.com/milind-soni/OpenMausBot
- Commit: 0674580efe916bd6853dcaa52ec452f4b052f10b
- License: Apache-2.0
- File consulted: `electron-builder.yml`
- Used for GitHub Releases publish settings. `publisherName` is omitted so unsigned builds skip Authenticode checks.

## Apache-2.0 notice

This product includes software adapted from OpenMausBot, Eigent, Goose, DS-Bot, and Nod, licensed under the Apache License, Version 2.0.

You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

## MIT notice

This product includes software adapted from OpenSuperBot, FullDots, LobsterAI, and Hermes, licensed under the MIT License. The copyright lines above are retained. LobsterAI MinGit setup keeps Copyright (c) 2026 NetEase Youdao.
