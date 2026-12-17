# Omni-Butler Windows 桌面版（含前端明亮风格改版）实施计划

> **目标分支**：`release`（本 PR 仅交付实施计划与设计规范文档，不修改任何业务代码、测试、配置或 `.cursor/` 规则）
> **配套前端设计规范**：[`docs/plans/windows-desktop-design.md`](./windows-desktop-design.md)（遵循 `DESIGN.md` 规范格式）

---

## 0. 目标综述与已定产品/架构决策追踪表

本计划将 Omni-Butler 从「依赖虚拟机 Docker Compose + 独立开发服务器 + 登录后 HTTP 设备登记」的形态，升级为**开箱即用的 Windows 单用户桌面客户端**（Electron 33 壳 + 本机嵌入式 Python FastAPI 后端 + 常驻 Python 工具工人 + 统一明亮前端界面），同时**完整保留虚拟机 Docker Compose 栈与现有网页版入口**，不破坏开发、评测及轻量网页使用路径。

### 0.1 已定 15 项核心决策追踪矩阵

| # | 已定决策 | 本计划落点 | 对应实施切片 |
|---|---|---|---|
| 1 | 桌面壳继续使用现有 Electron 33（不换 Tauri / Windows 原生） | `desktop/` 基于现有 `electron: ^33.2.0` 模块化重构 | `win-6`, `win-7`, `win-9` |
| 2 | Python 后端装进桌面程序，Electron 主进程拉起并仅绑定 `127.0.0.1:<随机空闲端口>` | §2.4 共享运行时多入口打包 + `127.0.0.1` 监听 | `win-2`, `win-6`, `win-9` |
| 3 | 零 Docker；SQLite + 进程内后台任务；第一版不带 MinIO / RAG(Qdrant) / 表格分析(Docker 沙箱)；聊天图片存本机目录；无外部依赖能正常启动并完成登录与聊天 | §2.1 SQLite 并发加固 + §2.2 `LocalBlobStore` 与 `InProcessTaskRunner` | `win-1`, `win-2` |
| 4 | 去掉桌面登录后向服务器登记设备、保存口令再转交工具工人的步骤 | §2.3 删除 `desktop/main.js` `enrollOnce`/`enrollIfNeeded` Cookie 监听与 POST 登记流程 | `win-3` |
| 5 | 首次启动自动在本地建立 1 条本机设备记录；设置页保留设备列表与撤销（撤销后停止本机工具并支持重新建立）；网页版仍禁止操作本机 | §2.3 `Eigent` 风格本机标识 + 首启自动建库记录 + 持久化撤销 + 「重新建立本机设备」；`WebStillDenied` 不变式保持 | `win-3`, `win-5`, `win-8` |
| 6 | 保留常驻 Python 工具工人（领取、回报、异常重启）与写文件/改文件/终端/进程确认卡机制 | 保留 `desktop/tool_worker.py`、`result_outbox.py`、`path_guard.py`、`[data-mode="desktop"]` 与 `preload.js` 注入按钮 | `win-3`, `win-5`, `win-8` |
| 7 | 关闭窗口缩小到系统托盘（后端与后台任务继续运行）；仅托盘「退出」停止后端与工具工人；单实例激活已有窗口 | §2.5 `requestSingleInstanceLock` + `createTray` + `close` 拦截隐藏 + 托盘退出统一清理 | `win-6`, `win-7` |
| 8 | 使用 `electron-builder` 生成 Windows NSIS 安装程序，`perMachine: false`（仅当前用户，无需管理员权限） | §2.5 & `win-9` `electron-builder.yml`（`perMachine: false`, `packElevateHelper: false`） | `win-9` |
| 9 | 使用 `electron-updater` 后台检查并下载更新，任务运行时等待空闲再静默安装重启（`update-when-quiet`） | §2.5 GitHub Releases + 可配置 Feed + 后端 `/api/desktop/runtime/busy` 空闲判定 | `win-10` |
| 10 | 开机启动做成可选项，默认关闭 | §2.5 移植 `Nod` Windows `setLoginItemSettings({ openAtLogin, args: ['--background'] })` + 设置开关 | `win-7` |
| 11 | 保留虚拟机完整 Docker Compose 栈（含 MinIO / RAG / 表格分析）与现有网页入口，桌面改造不得破坏 | 所有桌面化能力通过显式环境变量（`DESKTOP_LOCAL_MODE`、`STORAGE_BACKEND`、`TASK_RUNNER_MODE`、`KB_ENABLED`、`SANDBOX_ENABLED`）门控，默认保持 VM/Postgres/S3/Celery 路径 | `win-1`, `win-2`, `win-3`, `win-4` |
| 12 | 外壳体验补齐：启动等待窗（慢启动允许继续等、失败可看日志与重试）、后端退避自动拉起与连续失败错误页、可开关系统通知 | §2.4 启动等待窗 + 退避监督器；§2.5 系统通知开关 | `win-6`, `win-7` |
| 13 | 前端明亮改版：参考 DS-Bot 明亮风格（极浅灰白底、留白、极淡分割线、助手浅灰圆角块、用户右侧深色圆角块、底部长圆角输入条、蓝色仅用于发送等小控件），统一浅色确认卡，不用深色玻璃，不做群聊；**桌面版与保留的虚拟机网页版共用同一套明亮前端，不拆分两套样式** | 详述于 [`windows-desktop-design.md`](./windows-desktop-design.md) 与 §2.6 | `win-4`, `win-5` |
| 14 | 单机器人；界面最左侧单独留出一列用于放机器人，本版先空着；会话列表栏保留；说明未来多机器人演进边界但不实现后端 | `BotRail.tsx`（56px 留空列）+ `windows-desktop-design.md` §Layout 演进边界 | `win-4` |
| 15 | 明确不做项清单 | 见 §0.2 显式范围边界，所有切片严格禁止越界 | 全部切片 |

### 0.2 本版明确不做（严格范围护栏）

本版 **严禁** 引入以下任何功能或 UI 占位：
- 首次打开设置引导向导（Onboarding Wizard）
- 连接远程服务器或另一台机器的切换表单
- 全局快捷键、快速浮窗、桌宠
- 多窗口弹出（如独立聊天子窗）
- 内置浏览器（Webview / 侧边浏览器）
- 桌面插件市场 / 插件加载机制
- 实时语音（ASR / TTS / 语音通话）
- 新增消息渠道管理页或独立定时任务侧栏页
- 取消登录流程（登录页与 `omni_session` 会话认证继续保留）
- 多机器人后端管理、多机器人独立记忆拆分、群聊与机器人互发消息

---

## 1. 重点开源参考核查与源码复用映射表

所有 12 个开源参考项目均已按公开 GitHub 仓库实查源码路径与根目录 `LICENSE` 文件。实施原则：**许可协议兼容（MIT / Apache-2.0）且架构匹配的模块优先最小改造移植并保留上游版权/NOTICE；Copyleft（GPL-3.0）或技术栈已迁移（Rust/Squirrel）的仓库仅借鉴设计思路，严禁复制源码。**

| 能力域 | 开源项目 | 核实 GitHub 仓库 URL | 核实许可协议 | 核实准确文件路径 | 复用策略 | 接入本仓库方式 / 不可直接复用原因 |
|---|---|---|---|---|---|---|
| **明亮前端视觉、启动窗、通知、托盘与 WAL 关库** | **DS-Bot** | `https://github.com/Fei-Craft/DS-Bot` | **Apache-2.0**（根目录与 `ds-bot/LICENSE`） | `ds-bot/src/shared/theme-palette.js`<br>`ds-bot/src/client/styles.js`<br>`docs/design/ui-standard.md`<br>`app/src/fonts.css`<br>`app/src/start-window.mjs`<br>`app/src/shell.mjs`<br>`app/src/notifications.mjs`<br>`ds-bot/src/host/usage.js` | **最小改造移植（CSS Token / Electron 壳 / 通知）+ 设计模式借鉴（WAL 关库）** | 1) 移植 DeepSeek 浅色 8 色体系与圆角/气泡/长圆角输入条规范到 `frontend/src/styles/tokens.css`（按 WCAG AA 微调主蓝至 `#4462F6`）；2) 移植 `StartWindow` 无白屏延迟显示、`shell.mjs` Windows `session-end` 退出判定与 `notifications.mjs`（聚焦抑制、TTL 清理、点击单次唤起）；3) **设计模式借鉴** `usage.js` 的 `checkpointWal({ closing: true })`（先 `busy_timeout=0` + `TRUNCATE`，忙碌回退 `PASSIVE`，因原仓为 Node `node:sqlite` 故不直拷代码）；不引入其多 Bot 群聊、活头像 3D 引擎与 DSH 协议。 |
| **后端崩溃退避监督器** | **OpenSuperBot** | `https://github.com/wolfqing/OpenSuperBot` | **MIT** | `desktop/src/supervisor.ts` | **局部移植（退避状态机与 `StringDecoder` 行缓冲）** | 文件不依赖 Electron，5 分钟内最多 3 次指数退避 `1000 * 2^(n-1)`、从未 ready 不盲目循环及 UTF-8 `StringDecoder` 防中文日志截断乱码可直接移植；因原版使用 Node `fork()/postMessage`，Python `spawn` 生命周期与 Windows 分级杀进程（见 §2.4）需按本仓模型重写。 |
| **单实例锁、稳定期清零、无签名静默更新、通知、静态托管与 SQLite/等待上限模式** | **OpenMausBot** | `https://github.com/milind-soni/OpenMausBot` | **Apache-2.0** | `electron/single-instance.mjs`<br>`electron/server-supervisor.mjs`<br>`electron/updater.mjs`<br>`electron/update-when-quiet.mjs`<br>`electron/desktop-notifications.mjs`<br>`electron-builder.yml`<br>`server/move-waits.ts`<br>`server/static-files.ts`<br>`server/runtime/store.ts` | **最小改造移植（Electron 主进程 5 个 `.mjs` 模块）+ 设计模式借鉴（`server/*` Node 侧 3 个模块）** | 1) **Electron 侧直接/最小改造移植**：`single-instance.mjs`（窗口激活 + 更新前幂等 `releaseSingleInstanceLock` 防重启竞态）、`server-supervisor.mjs`（稳定 60s 清零退避）、`updater.mjs` + `update-when-quiet.mjs`（无签名省略 `publisherName` 保持 Windows per-user NSIS 静默 `/S` 安装、`powerSaveBlocker`、单版本 3 次重试、内存 `hold()`）、`desktop-notifications.mjs`（Windows 注册表 `ToastEnabled` 与 HRESULT 拒发识别）；2) **Node 服务端仅做设计模式借鉴**（因本仓后端为 Python FastAPI + SQLAlchemy）：`move-waits.ts` 的「活跃运行硬等待 vs 等待审批 `WAIT_CEILING_MS = 30min` 上限 vs 停泊卡片不无限阻断」、`static-files.ts` 的 Windows 跨盘符路径穿越防护与 Vite `/assets/` `immutable` / `index.html` `no-cache`、`runtime/store.ts` 的 `WAL` + `journal_size_limit=64MB` + `BEGIN IMMEDIATE`/`SAVEPOINT` 模式；3) `electron-builder.yml` 参考 per-user NSIS 与无签名省略 `publisherName` 项。 |
| **启动等待窗与 SQLite 进程内状态模式** | **FullDots** | `https://github.com/asasemahmed/FullDots` | **MIT** | `desktop/index.html`<br>`desktop/src/renderer.ts`<br>`desktop/src/main/server.ts`<br>`src/server/sqlite-runner.ts` | **最小改造移植（启动页 HTML/TS）+ 设计模式借鉴（`server.ts` / `sqlite-runner.ts`）** | 1) 直接移植启动等待页状态流（阶段提示、慢启动切换文案、失败后提供「重试 / 打开日志 / 打开数据目录 / 退出」）；2) **仅设计模式借鉴**：`server.ts` 原版用 `utilityProcess.fork` 仅服务 Node，`sqlite-runner.ts` 基于 Node `node:sqlite` + RxJS（借鉴其 `WAL` + `BEGIN IMMEDIATE` 与「活跃运行态放进程内内存、不落盘防崩溃永久锁死」思路，Python 后端按 SQLAlchemy 重写）。 |
| **Windows NSIS 配置、端口/退出与更新通道模式** | **Goose** | `https://github.com/aaif-goose/goose`（原 `block/goose` 已迁移至此） | **Apache-2.0** | `ui/desktop/electron-builder.nsis.yml`<br>`ui/desktop/src/gooseServe.ts`<br>`ui/desktop/src/utils/autoUpdater.ts` | **配置/逻辑最小改造移植（NSIS 模板 + 更新通道）+ 设计模式借鉴（`gooseServe.ts`）** | 1) 移植 `electron-builder.nsis.yml` 的 `perMachine: false`、`oneClick: false`、`allowToChangeInstallationDirectory: true`、`packElevateHelper: false`；2) 移植 `autoUpdater.ts` 的安装器标记与 ZIP 通道隔离；3) **设计模式借鉴** `gooseServe.ts`（原仓后端为 Rust 二进制且使用 Electron Forge，故按模式重写 `listen(0)` 随机端口、`127.0.0.1` 绑定、`windowsHide: true`，且 **`taskkill /pid /f /t` 仅用于托盘退出/更新清理，严禁用于 `tool_worker` 重启**，见 §2.4）。 |
| **系统托盘管理器 & Windows 内置 MinGit 裁剪脚本** | **LobsterAI** | `https://github.com/netease-youdao/LobsterAI` | **MIT** | `src/main/trayManager.ts`<br>`scripts/setup-mingit.js` | **最小改造移植** | 1) 移植 `trayManager.ts` 完整 Electron `Tray` 封装（开发/打包 `.ico` 路径切换、还原/聚焦、右键菜单与销毁）；2) 移植 `scripts/setup-mingit.js` 构建期准备 `resources/mingit` 逻辑（离线归档/镜像环境变量覆盖、确保 `dev/shm` 与 `dev/mqueue`、裁剪 `doc/man/vim/perl5/git-gui` 瘦身、检测 `bin/bash.exe` / `usr/bin/bash.exe`）。 |
| **Windows 托盘焦点、独立后台脱离标志 & Git Bash 解析** | **Hermes** | `https://github.com/NousResearch/hermes-agent` | **MIT**（根 `LICENSE` 为 MIT；末尾附 Google OAuth client 禁用声明致 API 标 `NOASSERTION`） | `apps/desktop/electron/minimize-to-tray.ts`<br>`apps/desktop/electron/local-gateway.ts`<br>`apps/desktop/electron/tray-host.ts`<br>（本仓已 vendor：`packages/hermes_basic_tools/vendor/hermes_cli/_subprocess_compat.py`、`vendor/pm/shell.py`、`vendor/terminal_backends/local.py`） | **直接复用（已 vendor `windows_detach_flags()` & `pm/shell.py`）+ 局部借鉴（托盘焦点）** | 1) **直接复用本仓已 vendor 代码**：`windows_detach_flags()`（`_subprocess_compat.py:192-217`，含 `CREATE_BREAKAWAY_FROM_JOB`）保活独立非 PTY 后台任务；`pm/shell.py:44-66` 已原生支持 `HERMES_GIT_BASH_PATH` 最高优先级 + 自动回退系统 Git Bash（排除 System32/WindowsApps stub），`local.py:731` 已适配 MinGit `usr/bin/bash.exe`；2) 借鉴 `minimize-to-tray.ts` Windows 隐藏 `blur()` + `setSkipTaskbar(true)` / 恢复 `show()` + `focus()` 及 `.tmp -> rename` 原子写；3) `local-gateway.ts` 绑定 `hermes` CLI、`tray-host.ts` 仅服务 Linux D-Bus，均不复用。 |
| **可选开机启动（Windows）** | **Nod** | `https://github.com/n8n-io/nod` | **Apache-2.0** | `desktop/main/login-item.mjs`<br>`desktop/main/main.mjs` | **最小改造移植**（Windows 登录项读写与回滚） | 移植 `login-item.mjs` 中 Windows `app.setLoginItemSettings({ openAtLogin, args: ['--background'] })`、`executableWillLaunchAtLogin` 状态回读校验、以及 `saveRendererSettings` 写后核对失败回滚机制；启动时识别 `--background` 参数静默进托盘。剥离其 Linux `.desktop` 与 n8n onboarding 逻辑。 |
| **本机设备标识持久化 & 固定版本/SHA256 校验 MinGit** | **Eigent** | `https://github.com/eigent-ai/eigent` | **Apache-2.0** | `electron/main/desktopIdentity.ts`<br>`scripts/preinstall-deps.js` | **最小改造移植（`desktopIdentity.ts` + `installMinGit` 校验模式）** | 1) `desktopIdentity.ts` 短小无 UI：以 `flag: 'wx'` 原子创建持久化 `desktop-instance-id`（`desk_<uuid>`），改名适配 Omni-Butler 即可复用；2) 移植 `preinstall-deps.js` 中 `installMinGit()` 的**官方精简 `MinGit` ZIP 固定版本 + 硬编码 SHA256 校验 + 版本标记文件**机制（结合 LobsterAI 裁剪与镜像回退）；不复用其 `uv` 零散 Python venv 打包方式（本仓采用 PyInstaller `onedir` 减少小文件拷贝与杀毒扫描）。 |
| **子进程健康探活（对照参考）** | **Rowboat** | `https://github.com/rowboatlabs/rowboat` | **Apache-2.0** | `apps/x/apps/main/src/server-host.ts`<br>`apps/x/apps/main/src/login_item.ts` | **仅设计模式借鉴** | `server-host.ts` 通过 `ELECTRON_RUN_AS_NODE=1` 拉起 Node 服务端（本仓为 Python），仅借鉴其 `/health` 校验响应体 `app` 字段防止连错端口冲突服务（本仓 `main.py:73` 已原生返回 `app`）。**特别警示**：`login_item.ts` 的 `windowsStub()` 专用于 **Squirrel.Windows**（指向上一级目录 exe），**绝对不可用于 `electron-builder` NSIS**！ |
| **冷启动慢日志打码（法律隔离）** | **nanoMuse** | `https://github.com/nano-muse/nanoMuse` | **GNU GPL-3.0**（强传染性 Copyleft） | `harness/desktop/src/host-start.ts` | **严禁复制源码；仅抽象参考思路** | **不可复用原因（许可冲突）**：GPL-3.0 具有强 Copyleft 传染性，Omni-Butler 仓库当前非 GPL 项目，直接复制源码会引发许可污染。仅独立重写其「慢启动（如 Defender 首扫 Python）不强杀活进程 + 允许用户选择继续等待 + 启动日志尾部对 Token 打码」的工程设计思路。 |
| **桌面壳演进参考** | **OpenCode** | `https://github.com/anomalyco/opencode`（原 `sst/opencode` 同仓，默认分支 `dev`） | **MIT** | `packages/desktop`（现已迁移为 Rust/Rune；原 Electron 树已于 `3dfd0fb` 删除） | **仅参考思路** | **不可复用原因（技术栈已删）**：现行 `packages/desktop` 为 Rust/Rune，原 Electron 代码已移除，且移除前最后一版入口仅做「先出窗口再探测外部 CLI sidecar」，不含 Python 后端拉起与守护。仅借鉴「早出窗口、异步探活」的启动感知优化。 |

> **开源合规要求**：所有从 Apache-2.0 / MIT 仓库移植或改编的文件，在实施切片实际拷贝源码前须再次核对对应上游 Commit 的根 `LICENSE` 字节，在文件头注明上游仓库 URL、Commit SHA 与许可协议，并在 `desktop/THIRD_PARTY_NOTICES.md`（实施切片 `win-6` 创建）汇总保留原始 Copyright 与 Apache-2.0 NOTICE 声明。

---

## 2. 基于 `release` 分支代码实查的 6 项核心技术方案

### 2.1 Postgres 到 SQLite 差异实查与双模兼容方案

#### 实查现状（`release` 分支 `HEAD`）
经过对 `backend/app/` 与 `backend/alembic/` 的全量扫描，现状好于预期，但存在 **3 处高危并发/锁缺陷** 与 **3 处路径/健检细节** 必须在 `win-1` 精确修复：

1. **ORM 模型与索引（已兼容，无需重构表结构）**：
   - `backend/app/models/models.py` **零使用** `JSONB`、`ARRAY`、`UUID`、`INET`、`DISTINCT ON` 或 `SKIP LOCKED`；所有 JSON 负载均已采用 `Text` 存储。
   - 全部 6 个条件唯一索引（`uq_schedule_confirm_open_write`、`uq_tool_call_effects_attributed`、`uq_tool_call_effects_unattributed`、`uq_calendar_events_external`、`uq_memory_ledger_turn`、`uq_memory_ledger_settle`）均**已同时声明** `sqlite_where=` 与 `postgresql_where=`。
   - `backend/app/core/db.py` 已使用 `_IS_SQLITE = settings.database_url.startswith("sqlite")` 跳过 Postgres RLS 钩子（`_clear_rls_on_checkout`、`_restore_rls_after_begin`、`set_rls_context`）；`backend/alembic/versions/*.py` 中所有 RLS 迁移均已判断 `if bind.dialect.name != "postgresql": return`。
   - 运行环境（与仓库 `backend/Dockerfile` 和 CI 保持一致，统一采用 **Python 3.11**）Windows 版内置 SQLite 版本 `>= 3.42`（支持 `true`/`false` 布尔字面量、部分唯一索引与 WAL），`resume.py` 中 `continuation_due = true/false` 在 SQLite 3.23+ 合法，仍建议单测覆盖保证跨版本兼容。
2. **高危缺陷 1：SQLite 引擎缺少 WAL 与 `busy_timeout`（`backend/app/core/db.py:16-18`）**：
   - 现状：`create_engine(url, connect_args={"check_same_thread": False})` 使用默认回滚日志（Rollback Journal）、`timeout=5.0`、无 `PRAGMA journal_mode=WAL`、无 `PRAGMA busy_timeout`。
   - 风险：桌面模式下 FastAPI HTTP 请求、进程内 `run_job` 线程、`watchdog` 定时巡检、`pulse` 定时巡检与 `tool_worker` 轮询 `/api/desktop/work/claim` 会并发读写同一 `omni_butler.db`，默认模式下极易触发 `sqlite3.OperationalError: database is locked`。
   - **审慎不开启 `PRAGMA foreign_keys=ON`**：经核查现有 ORM 模型（`backend/app/models/models.py`）均未声明 `ON DELETE CASCADE`；若在 `win-1` 硬开 `foreign_keys=ON` 会导致既有删除逻辑抛出 `IntegrityError`，因此本版显式保持默认不开启。
3. **高危缺陷 2：全仓精确 56 处 `.with_for_update()` 与 `DEFERRED` 事务死锁升级（兼顾外层嵌套会话）**：
   - 实查分布（共 56 处）：`loop_round.py`（14 处）、`schedule_confirm.py`（10 处）、`desktop_work.py`（7 处）、`local_action.py`（6 处）、`task_run.py`（5 处）、`event_inbox.py`（4 处）、`memory.py`（3 处）、`api/calendar.py`（2 处）、`mail_entry.py`（2 处）、`call_owner.py`（1 处）、`resume.py`（1 处）、`watchdog.py`（1 处）。
   - 根因：SQLite 忽略 `FOR UPDATE` 行锁，且 Python `sqlite3` 默认启动 `DEFERRED` 事务——当事务先 `SELECT`（获取共享读锁）再 `UPDATE`/`INSERT`（尝试升级为排他写锁）时，若另一连接也持有读锁，SQLite 会**立即返回 `SQLITE_BUSY` 且完全忽略 `busy_timeout`**！
   - **致命反模式警示（全局 `BEGIN IMMEDIATE` 会直接死锁 `/api/chat`）**：实查确认 `backend/app/api/chat.py` 持有外层 `get_db_scoped` 会话，且 `_commit_user_turn`（`db.refresh(row)`，第 238–244 行）与 `load_memory_prompt`（第 670 行）会自动开启外层只读事务；随后在未关闭该外层事务时，同一请求会在 `task_run.begin_turn`（`task_run.py:402-406`）以及 `asyncio.to_thread(_run_workflow_sync)`（`chat.py:333-350, 443-445`）内再打开嵌套 `SessionLocal()`。若给默认 `SessionLocal` 全局挂载 `BEGIN IMMEDIATE`，`/api/chat` 必然触发同线程/跨线程写锁自死锁！
   - 仓库已有局部模式：`backend/app/services/resume.py:146-160` 的 `_begin_publication(db)` 在写入口按需执行 `raw.isolation_level = None; connection.exec_driver_sql("BEGIN IMMEDIATE")` 并在 `after_commit`/`after_rollback` 恢复 `raw.isolation_level = ""`，但当前若外层已隐式开启 `DEFERRED` 事务（`raw.in_transaction == True`）会直接跳过，仍可能触发锁升级 `SQLITE_BUSY`，需在 `win-1` 中统一补齐处理规则并验证其与 `begin_nested()` savepoint（`call_owner.py:64`、`mail_entry.py:641`、`api/calendar.py:548`）的兼容性。
4. **高危缺陷 3：写入路径硬编码与健康检查/旧库缺列细节**：
   - `backend/app/services/delivery_bind.py:92` 默认使用 `"/tmp/omni-deliveries"`（Windows 无 `/tmp` 目录）。
   - `backend/app/agents/harness/audit.py:14` 将审计日志目录写死为 `Path(__file__).resolve().parents[3] / "data" / "harness"`（打包安装后程序目录不可写）。
   - `backend/app/core/health.py:24` 上报 `checks["postgres"] = "ok"`，且既有 `backend/tests/test_health.py:25-47` 强断言 `checks["postgres"] == "ok"`（不能在 SQLite 下移除此键）；此外 `backend/app/main.py:71-73` 的 `/health` 已原生返回 `{"status": "ok", "app": settings.app_name}`，直接复用即可。
   - `backend/app/core/db.py:102, 344-455` 已有 `_sqlite_add_column_if_missing` 与 `init_db()` 补列清单，但遗漏了 `alembic/versions/0009` 为 `messages` 新增的 `reasoning` 列以及本次新增的 `desktop_devices.origin` 列；直接扩展现有补列清单即可，无需从零另写一套迁移器，也不在 `create_all` SQLite 库上调用 `alembic upgrade head`。

#### 精确落地方案（双模零破坏）

1. **SQLite 引擎初始化加固（`backend/app/core/db.py`）**：
   - 仅当 `_IS_SQLITE` 为真时：
     - 文件型 SQLite（排除 `:memory:`）设置 `connect_args={"check_same_thread": False, "timeout": 30.0}`，**保持默认 `NullPool`**（**绝不配 `QueuePool`**，避免跨请求连接复用残留未结束事务；测试内存库 `:memory:` 保持 `StaticPool` 兼容）。
     - 注册 SQLAlchemy `connect` 监听器执行（设计模式借鉴 `OpenMausBot` `server/runtime/store.ts` 与 `FullDots` `src/server/sqlite-runner.ts`）：
       - `PRAGMA journal_mode=WAL;`（文件库）
       - `PRAGMA synchronous=NORMAL;`（WAL 下兼顾安全与写性能）
       - `PRAGMA busy_timeout=15000;`
       - `PRAGMA journal_size_limit=67108864;`（64 MB WAL 上限，防长驻进程日志膨胀）
       - `PRAGMA temp_store=MEMORY;`
       - （显式不开启 `PRAGMA foreign_keys=ON`，待未来全表补齐 `ON DELETE CASCADE` 后再评估）
     - **消除 `DEFERRED` 锁升级死锁（统一确定 `begin_immediate` 规则，绝不全局挂载）**：
       1. **默认 `SessionLocal` 与只读轮询（如 `sessions.py` `get_events`）保持默认 `BEGIN DEFERRED`**，绝不在全局引擎 `begin` 监听器中强制 `BEGIN IMMEDIATE`。
       2. **统一的 `db.begin_immediate(session)` 写入口契约**（设计模式对齐 **FullDots** `resume-store.ts` / `dot-notes-store.ts` / `pages.ts`、**Goose** `session_manager.rs`、**DS-Bot** `usage.js` 与 **OpenMausBot** `store.ts`；Postgres 下为严格 no-op；SQLite 下必须在全部 56 处 `.with_for_update()` 对应写入口的**第一条读/写/flush 语句之前**开启干净短写事务）：
          - 正常路径（`not raw.in_transaction`）：记录 `session.info["sqlite_immediate"] = True`，执行 `raw.isolation_level = None; connection.exec_driver_sql("BEGIN IMMEDIATE")`，并沿用现有 `resume.py:156-160` 习惯注册 `after_commit` / `after_rollback` 一次性监听，**事务结束后恢复 `raw.isolation_level = ""` 并清除 `sqlite_immediate` 标记**。
          - 已开事务路径（`raw.in_transaction == True`）：
            - 若 `session.info.get("sqlite_immediate")` 为真（已由外层写入口正确开启 `BEGIN IMMEDIATE`），直接复用当前写事务继续执行；
            - **否则（该连接已处于非 `IMMEDIATE` 事务，如隐式 `DEFERRED` 读事务或含已 `db.flush()` 的写/savepoint 状态）：严禁隐式执行 `session.rollback()`**——因为已经 `db.flush()` 写入数据库的变更（如 `backend/app/services/call_owner.py:64,74` 的 `begin_nested()` + `db.flush()`）已不再出现在 `session.new`/`dirty`/`deleted` 中，隐式回滚会静默丢弃已刷入写入并破坏活动 savepoint。此处必须**直接抛出显式异常**（如 `RuntimeError("begin_immediate entered while a non-IMMEDIATE SQLite transaction is already open")`），强制调用方修正事务边界（在首条查询/写前开启短写事务）或从事务起点干净重试。
          - **Savepoint 兼容性实测门禁**：在 `win-1` 专项单测中显式验证 `begin_immediate(db)` 在干净边界下与 `db.begin_nested()`（覆盖 `call_owner.py:64`、`mail_entry.py:641`、`api/calendar.py:548`）及连续两次写事务的兼容性，并验证在已开启隐式 `DEFERRED` 事务或 `db.flush()` 后再调用 `begin_immediate(db)` 会稳定抛出显式异常而非静默回滚；仅当实测证明 pysqlite 对 `SAVEPOINT` 存在 `isolation_level` 冲突时，才改为将 `isolation_level = ""` 的恢复推迟至最外层 commit/rollback 并在单测中锁定该行为。
       3. **收短 `chat.py` 外层会话持锁窗口**：在调用 `task_run.begin_turn` 之前、派发 `asyncio.to_thread(_run_workflow_sync)` 之前以及返回 `StreamingResponse` 之前，显式 `db.commit()`（或纯读路径 `db.rollback()`）释放外层事务，彻底消除内外层会话嵌套死锁。
       4. 附带轻量写冲突重试辅助 `run_with_sqlite_retry()`（针对瞬时 `OperationalError("database is locked")` 按 20ms/50ms/120ms 抖动退避重试最多 3 次）。
     - **WAL Checkpoint 保护（设计模式借鉴 `DS-Bot` `ds-bot/src/host/usage.js` `checkpointWal`）**：进程内定期维护执行 `PRAGMA wal_checkpoint(PASSIVE)`；优雅退出与更新前设 `PRAGMA busy_timeout=0` 优先执行 `PRAGMA wal_checkpoint(TRUNCATE)`，若 `busy != 0` 自动回退 `PRAGMA wal_checkpoint(PASSIVE)` 避免卡住退出。
2. **双模数据库迁移与启动建表**：
   - VM/Docker Postgres 模式：完全保持现有 `DATABASE_URL` + `DATABASE_MIGRATE_URL` + `alembic upgrade head` + `ensure_app_role()` + FORCE RLS 逻辑，**一行不删、不改默认行为**。
   - 桌面 SQLite 模式：数据库文件落在 `%APPDATA%\Omni-Butler\data\omni_butler.db`（通过 `OMNI_DATA_DIR` / `DATABASE_URL=sqlite:///...` 注入）；启动时直接复用并扩展 `db.py` 既有的 `init_db()` + `_sqlite_add_column_if_missing(...)` 补列清单（补齐 `messages.reasoning`、`desktop_devices.origin` 及后续新增列），并在 Postgres 分支同步维护 `_postgres_add_column_if_missing` / Alembic 迁移；不在 `create_all` SQLite 库上调用 `alembic upgrade head`。
3. **健康检查双模兼容（`backend/app/core/health.py` & `backend/app/main.py`）**：
   - `/health`（`main.py:71-73`）已原生返回 `{"status": "ok", "app": settings.app_name}`，桌面壳直接复用校验 `app` 字段，无需新增。
   - `/health/ready`（`health.py`）**在 SQLite 与 Postgres 模式下均继续保留 `checks["postgres"] = "ok"`**（兼容 `backend/tests/test_health.py:25-47` 既有断言与 Docker healthcheck），同时新增 `checks["db"] = "ok"`、`checks["db_dialect"] = "sqlite" | "postgresql"`。

---

### 2.2 MinIO / Qdrant / Redis / Celery / Sandbox 解耦与零 Docker 本机启动方案

#### 启动阻塞点实查清单

| 外部组件 | 仓库当前依赖位置 | 缺失时的当前表现 | 桌面模式改造方案（零 Docker） | VM Docker 模式影响 |
|---|---|---|---|---|
| **MinIO / S3** | `backend/app/main.py:63` (`on_startup` 无条件调用 `get_blob_store()`)<br>`backend/app/storage/s3.py` (`boto3` + `head_bucket`)<br>`backend/app/core/secrets_check.py:25-26` (`minioadmin` 告警)<br>`backend/app/services/task_images.py`（聊天图片） | **启动直接崩溃**（`EndpointConnectionError` 连不上 `localhost:9000`） | 1) 新增配置 `STORAGE_BACKEND=s3 \| local`（默认 `s3` 保 VM 兼容；桌面注入 `local`）与 `LOCAL_BLOB_DIR`（默认 `<OMNI_DATA_DIR>/blobs`）；<br>2) 实现 `LocalBlobStore`（`backend/app/storage/local.py`），严格实现 `BlobStore` 协议（`put/exists/delete/materialize/release_materialized`），内置路径规范化与目录穿越校验；<br>3) **关键安全契约**：`LocalBlobStore.materialize(key)` 直接返回规范落盘**只读**路径（禁止调用方原地修改），其 **`release_materialized()` 必须为空操作（no-op）**防误删原图；如未来有需要改写临时副本的解析器，须调用单独的 `materialize_copy()`；同时保持 `backend/tests/test_blob_store.py` 现有 S3 断言 100% 不动；<br>4) `secrets_check.py` 仅在 `storage_backend == "s3"` 时校验 `minioadmin`；`factory.py` 按 `STORAGE_BACKEND` 延迟导入 `boto3`（桌面彻底不打包 `boto3`）。 | `STORAGE_BACKEND` 默认 `s3`，100% 沿用 MinIO。 |
| **Qdrant + 智谱 RAG/OCR/Rerank** | `backend/app/main.py:61` (`check_zhipu_endpoints()`)<br>`backend/app/api/kb.py`<br>`backend/app/agents/tools/registry.py`<br>`backend/app/agents/workflow.py` | 未配智谱嵌入/重排/识图 Key 时 **启动直接抛出 `EndpointConfigError` 崩溃**；运行时调 KB 会尝试连 `localhost:6333` | 1) 新增显式开关 `KB_ENABLED: bool = True`（VM 默认 `true`，桌面启动注入 `KB_ENABLED=false`、`RAG_HYBRID_ENABLED=false`、`RAG_RERANK_ENABLED=false`、`VISION_OCR_ENABLED=false`）；<br>2) `KB_ENABLED=false` 时：在 `registry.model_rows()` 中**显式按工具名/分组过滤剔除 `"kb"` 工具**，`/api/kb/*` 路由返回 `404/503` 禁用说明，启动完全不触发 Qdrant 与智谱检查；<br>3) 新增 `GET /api/capabilities` 返回 `{ kb_enabled, sandbox_enabled, desktop_local, storage_backend }`，前端据此在桌面第一版自动隐藏知识库入口。 | 默认 `KB_ENABLED=true`，VM 网页版与评测零影响。 |
| **Docker 表格分析沙箱** | `backend/app/sandbox/runner.py`<br>`backend/app/agents/tools/registry.py` | `SANDBOX_ENABLED=true` 时尝试调 Docker daemon 或 `sandbox-runner:8002` | 桌面启动注入 `SANDBOX_ENABLED=false`；`registry.model_rows()` 中**显式过滤排除 `"sandbox"` 工具**与路由规划，无需 Docker。 | VM 默认 `SANDBOX_ENABLED=true`。 |
| **Redis** | `backend/app/core/redis.py` | 已良好支持 `REDIS_ENABLED=false`（限流/缓存/并发槽 fail-open，`/health/ready` 返回 `redis: disabled` 且 `ok=True`） | 桌面启动注入 `REDIS_ENABLED=false`，无需修改核心逻辑；确认本地并发槽不依赖 Redis 即可正常工作。 | VM 默认 `REDIS_ENABLED=true`。 |
| **Celery Worker + Beat** | `backend/app/tasks/{celery_app,job,watchdog,pulse,ingestion}.py`<br>`backend/app/services/resume.py` (`run_job.delay`)<br>`backend/app/services/loop_round.py:367-370` (`ensure_delivery` 真实调用点)<br>`backend/app/services/delivery_bind.py:92, 133-145` | 1) 无 Redis Broker 时 `run_job.delay()` 连接异常；<br>2) **顶层 `import celery` 崩溃**：实查确认 `tasks/{job,pulse,watchdog,ingestion}.py` 全部在模块顶层执行 `from app.tasks.celery_app import celery_app`，一旦精简包剔除 `celery`，import 阶段直接 `ImportError`；<br>3) **`ensure_delivery()` 返回 `None` 导致全部工具调用卡死 `"stale"`**：实查 `loop_round.py:367-370` 调用 `delivery_bind.ensure_delivery()`，而 `delivery_bind.py:133-145` 仅当 `settings.celery_task_always_eager` 为 `True` 才签发 delivery，否则返回 `None`；<br>4) 仅配 `CELERY_TASK_ALWAYS_EAGER=true` 又会同步阻塞 HTTP 线程。 | **设计纯 Python 任务体 + `InProcessTaskRunner`（`backend/app/tasks/inproc_runner.py`）**，通过 `TASK_RUNNER_MODE=celery \| inprocess`（默认 `celery` 保 VM 兼容；桌面注入 `inprocess`）切换：<br>1) **抽离零 Celery 依赖的纯任务体**：将 `job.py`、`watchdog.py`、`pulse.py` 的核心业务逻辑抽离到 `tasks/job_body.py`、`tasks/watchdog_body.py`、`tasks/pulse_body.py`（零 `celery` 导入）；原 `tasks/{job,watchdog,pulse,ingestion}.py` 仅在 `TASK_RUNNER_MODE=celery` 时按需延迟导入；单测断言 `inprocess` 模式下 `"celery" not in sys.modules`；<br>2) **异步作业派发**：内部维护有界 `ThreadPoolExecutor(max_workers=4, thread_name_prefix="omni-job")`；`dispatch_run_job(...)` 提交后台线程执行 `job_body.execute_job(...)`，绝不阻塞 HTTP 请求线程；<br>3) **进程内定时巡检**：在 FastAPI `lifespan` 启动轻量后台守护线程（`threading.Event.wait` 可即时中断退出），每 `60s` 运行 `watchdog_body.sweep()`、每 `300s` 运行 `pulse_body.run_pulse()`（`KB_ENABLED=false` 时跳过 `recover_stale_ingests`），每 `1800s` 执行一次轻量 SQLite WAL checkpoint；<br>4) **修复 `delivery_bind.py` 路径与 `ensure_delivery()` 门控**：默认目录按三级回退解析——优先 `OMNI_DELIVERY_DIR`，其次 `Path(OMNI_DATA_DIR) / "deliveries"`，最后 `Path(tempfile.gettempdir()) / "omni-deliveries"`（并更新既有默认目录单测断言匹配三级回退而非硬编码 `"/tmp/..."`）；当 `TASK_RUNNER_MODE=inprocess` 时，进程启动调用一次 `publish_incarnation()`，且 `ensure_delivery()` 为线程作业调用 `insert_delivery(..., request_id=f"inproc-{uuid4().hex}", pid=os.getpid())` 签发合法 delivery（同时保持 `celery` 非 eager prefork 分支原样不动）；<br>5) **空闲探针 & 优雅停机**：实时暴露 `active_job_count` 与维护锁状态（联合数据库状态表供 `GET /api/desktop/runtime/busy` 使用）；FastAPI `lifespan` 关闭时停止定时器并等待运行中短作业收尾（上限 8s）。 | VM 默认 `TASK_RUNNER_MODE=celery`，完全保留 Celery Worker + Beat。 |
| **本地 `SECRET_KEY`、首启管理员口令、本机找回与 LLM 密钥（零 `.env` 干净安装）** | `backend/app/core/secrets_check.py`<br>`backend/app/core/bootstrap.py:69-74`<br>`backend/app/core/config.py` | 1) 默认 `SECRET_KEY=change-me-in-production` 触发不安全告警；<br>2) **干净安装无法登录**：实查 `bootstrap.py:69-74` 创建 `users.id=1`（`admin`）后，若 `ADMIN_PASSWORD` 为空且 `default.password_hash` 仍未设置，仅打印警告并**保留 `password_hash` 未设置状态**，导致 `verify_password` 恒返回 `False` 且无自助注册入口；<br>3) 若用户错过首次随机口令展示或遗忘，会永久被锁死在登录页；<br>4) 干净安装包缺少 `.env`，无处配置 LLM Base URL 与 API Key。 | 1) Electron 主进程首次启动在 `%APPDATA%\Omni-Butler\runtime-secrets.json` 自动生成并持久化 32 字节 `SECRET_KEY`（及按需 `CALENDAR_TOKEN_KEY` / `ERRAND_VAULT_KEY`）以及 **20 位高熵随机初始 `ADMIN_PASSWORD`**（`crypto.randomBytes(15).toString("base64url")`，绝不硬编码 `admin/admin`，绝不记入日志或通用渲染 IPC）；<br>2) 仅当库中 `admin.password_hash` 尚未设置时注入该随机口令，并在原生启动/登录交接区**一次性展示**初始账号 `admin` 与带「复制」按钮的初始密码（非多步引导向导），首次 `POST /api/auth/login` 成功后立即清除 `bootstrap_password_pending` 标记；<br>3) **本机管理员密码找回/重置（防锁死）**：提供两条纯本机路径（不暴露 HTTP 接口）——(a) 托盘右键菜单「重置本机管理员密码」（经原生 `dialog.showMessageBox` 二次确认，主进程生成新 20 位高熵随机密码并调用本机 `omni-runtime.exe reset-admin-password` 直接更新本地 SQLite `users.id=1` `password_hash`，弹出带「复制」按钮的一次性原生提示框）；(b) 应急文件/CLI 触发：用户可在 `%APPDATA%\Omni-Butler\` 新建 `reset-admin-password.flag` 后重启（或直接命令行执行 `omni-runtime.exe reset-admin-password`），启动时消费并删除标记文件、轮换口令并在启动交接区一次性展示；<br>4) 在「桌面设置」面板提供简洁的 **LLM Base URL 与 API Key** 表单（写入 `runtime-secrets.json` 并驱动后端重载配置），让干净安装无需手改 `.env` 即可正常对话。 | VM 仍从 `.env` 读取并受 `ENFORCE_SECURE_SECRETS` 约束。 |
| **前端静态资源托管** | `deploy/nginx.conf`（仅 VM） | 桌面无 Nginx、无 Vite dev server | `backend/app/main.py` 新增可选配置 `FRONTEND_DIST_DIR`（**设计模式借鉴 `OpenMausBot` `server/static-files.ts`**，Apache-2.0）：非空时在所有 `/api/*` 与 `/health*` 路由之后挂载静态资源与 SPA Fallback，内置 Windows 跨盘符路径穿越防护（校验解析路径仍在 `FRONTEND_DIST_DIR` 内）、对 Vite 内容哈希 `/assets/*` 返回 `Cache-Control: public, max-age=31536000, immutable`、对 `index.html` 与 SPA Fallback 强制 `no-cache` 并附加 `X-Frame-Options: DENY` / `Content-Security-Policy: frame-ancestors 'none'`；Electron 直接加载 `http://127.0.0.1:<port>/`，同源下 `omni_session` HttpOnly Cookie 无需跨端口代理即可无缝生效。 | VM 不设 `FRONTEND_DIST_DIR`，继续由 Nginx 托管。 |

#### 进程内任务执行器对 Celery 信号钩子、Delivery 生命周期与 Beat 定时任务的逐项映射

1. **原有 Celery 信号钩子与 Delivery 派发登记逐一对照（M4）**：

| 原有 Celery 机制与源码位置 | 原职责 | `TASK_RUNNER_MODE=inprocess` 精确替代实现 |
|---|---|---|
| `celery_app.py:72` `@worker_init` (`_refuse_misconfigured_worker`) | 校验智谱端点 + 调用 `delivery_bind.install_parent_hooks()` | FastAPI `lifespan` 启动阶段（在开放 HTTP 服务与启动进程内看门狗/调度器**之前**）：`KB_ENABLED=false` 时跳过智谱端点校验；显式调用一次 `delivery_bind.publish_incarnation()` 写入 `<OMNI_DELIVERY_DIR>/incarnation` 并缓存新 `incarnation` UUID，紧接着立即执行一次**启动期遗留 delivery 清理巡检** `delivery_bind.reconcile_stale_deliveries(db, current_incarnation)`。 |
| `celery_app.py:87` `@worker_process_init` (`_ensure_app_role_on_worker`) | Postgres worker fork 后建 `omni_app` 角色 | SQLite 模式下为严格 no-op（Postgres/VM 仍走原 Celery 钩子）。 |
| `delivery_bind.py:235-261` `install_parent_hooks()` -> `Request.on_accepted` -> `mint_for_request()` | 父进程在子进程受理前写入 `TaskDelivery` 行并追加 per-pid mailbox 文件 | `InProcessTaskRunner.submit_run_job(...)` 在工作线程开始执行 `job_body.execute_job` 前，开启独立短会话调用 `delivery_id = insert_delivery(db, request_id=f"inproc-{uuid4().hex}", pid=os.getpid(), task_run_id=task_run_id); db.commit()`，并直接调用 `bind_delivery(delivery_id)` 绑定当前线程 `ContextVar`（不再写/读 per-pid 文件 mailbox，也无需 `claim_mailbox`）。 |
| `delivery_bind.py:182` `claim_mailbox()`（由 `job.py:155-165` 调用）& `delivery_bind.py:87` `reset_delivery()`（由 `job.py:308-309` 调用） | 非 eager 模式下 prefork 子进程在 `job.py:155-165` 调用 `claim_mailbox()` 认领父进程 mailbox；`celery_task_always_eager` 模式下 `job.py:308-309` 仅在 `_drive` 开头调用 `reset_delivery()`；`job.py` 全程不调用 `mark_exit()`（原由 `on_failure` 经 `exit_request()` 调用） | 进程内模式跳过 `claim_mailbox()`；工作线程在 `try ... finally` 中始终显式调用 `mark_exit()` 与 `reset_delivery()`，避免线程复用残留 `ContextVar` 或遗留活跃 delivery。 |
| `delivery_bind.py:263-282` `Request.on_failure` (`WorkerLostError`) -> `exit_request()` -> `mark_exit()` | 子进程异常死亡时将 `TaskDelivery.exited_at` 置为非空供存活判定 | 1) **正常结束或线程内未捕获异常**：`InProcessTaskRunner` 工作线程 `finally` 块始终打开短会话调用 `delivery_bind.mark_exit(db, delivery_id, exitcode="ok" \| f"error:{type(exc).__name__}")`；<br>2) **整个后端进程被强杀或断电（启动期接管清理，借鉴 FullDots `turn-registry.ts` 与 OpenMausBot `turn-watchdog.ts` 进程生命周期原则）**：实查 `backend/app/services/call_owner.py:257` 仅检查 `delivery.exited_at is not None`（`worker_incarnation` 原本仅在 `delivery_bind.py:223` 的 `claim_mailbox` 中检查），强杀时 `finally` 不会执行，若不显式落库会导致 `exited_at IS NULL` 永久卡死。因此明确**由桌面后端启动期清理全权负责写回 `exited_at`**：FastAPI `lifespan` 在调用 `publish_incarnation()` 之后、开放 HTTP 请求与启动进程内看门狗**之前**，执行 `delivery_bind.reconcile_stale_deliveries(db, current_incarnation)`，将所有 `exited_at IS NULL` 且 `worker_incarnation != current_incarnation`（或为空）的遗留 `TaskDelivery` 行批量标记为 `exited_at = now`（`exitcode = "startup_reconcile:incarnation_changed"`）并提交；由此 `call_owner.py:257` 保持既有 `delivery.exited_at is not None` 契约零改动、无缺口，`watchdog` 首轮即可立即按规范接管、停泊或失败收尾。 |
| `loop_round.py:365-370` `ensure_delivery()` & `call_owner.py` `current_delivery()` | 为工具调用归属 `ToolCall.delivery_id` 并判断所属执行体是否存活 | `TASK_RUNNER_MODE=inprocess` 时，`ensure_delivery()` 优先返回已绑定的 `current_delivery()`；若由同步直调/测试入口进入尚未绑定，则自动调用 `publish_incarnation()` + `insert_delivery(request_id=f"inproc-{uuid4().hex}", pid=os.getpid(), task_run_id=task_run_id)` 签发合法 delivery（保持非 eager `celery` 分支原逻辑返回 `None` 不动）。 |

2. **`celery_app.py:42-57` 全部 Beat 定时任务与日程提醒/跟进触发路径逐一盘点（M5）**：

| 原定时/触发入口与源码位置 | 周期 / 触发条件 | 业务作用 | 桌面本机模式（`win-2` + `win-7`）映射方案 |
|---|---|---|---|
| `beat_schedule["recover-stale-document-ingests"]` -> `app.tasks.ingestion.recover_stale_ingests_task` | `max(60, celery_stale_check_seconds)` | 恢复卡住的知识库文档摄取任务 | 桌面第一版 `KB_ENABLED=false` 时**显式跳过**（VM/KB 启用时保留）。 |
| `beat_schedule["memory-schedule-pulse"]` -> `app.tasks.pulse.run_pulse` | `max(60, celery_stale_check_seconds)`（默认 300s） | 扫描 `MemoryItem(kind="preference", key="schedule")`，调用 `push_pulse()` 在用户最新会话插入每周日程确认卡并通过 `resume.publish_event(kind="message", body=token)` 实时推送 | **1:1 映射到 `InProcessTaskRunner` 进程内调度线程**（执行零 Celery 依赖的 `pulse_body.run_pulse()`）；主窗口隐藏到托盘时后端持续运行，推送事件由 Electron 桌面壳承接并触发 Windows 系统通知。 |
| `beat_schedule["watch-task-runs"]` -> `app.tasks.watchdog.sweep_task` | `60s` | 执行 `run_sweep()`：对无进展运行任务发进展提醒（`notice_running` -> `publish_event(kind="notice")`）、修复停泊写确认（`reconcile_parked_writes`）、修复本机工单（`repair_desktop_work`）、续派到期作业（`dispatch_task`） | **1:1 映射到 `InProcessTaskRunner` 进程内调度线程**（执行零 Celery 依赖的 `watchdog_body.run_sweep()`）；`win-2` 必须新增单测断言**看门狗巡逻不会误杀、抢占或误标活跃进程内任务的 `TaskDelivery`**。 |
| 会议纪要跟进（`backend/app/services/meeting_followup.py` + `api/chat.py:768` `publish_followup_claims`）与近期日程条（`UpcomingEvents.tsx`） | 对话轮次触发 / 组件挂载时拉取一次（非 Beat） | 整理待办确认卡与展示近期日程 | 桌面端后端与前端事件流同源常驻，无需额外定时迁移；缩至托盘后隐藏窗口保持轻量事件连接，到点提醒与进展通知均正常投递。 |

---

### 2.3 去互相登记、本机设备身份与安全边界

#### 当前机制问题（`desktop/main.js`）
当前 `desktop/main.js` 通过监听窗口 `omni_session` Cookie，登录后发起 `POST /api/desktop/devices` 登记设备，再将返回的明文 `token` 与 `device_id` 写入 `userData/package-token` 与 `userData/package-device`，最后连同 `DESKTOP_COOKIE` 一并传给 `tool_worker.py`。这正是决策 #4 要求移除的「登录后向服务器登记、保存口令再转交工具工人」链路。

#### 新方案：本地自动建立设备记录 + 持久化撤销 + 网页隔离不变式

1. **Electron 端本机标识（最小改造移植 `Eigent` `electron/main/desktopIdentity.ts`，Apache-2.0）**：
   - 新增 `desktop/src/main/desktopIdentity.js`：在 `app.getPath("userData")` 下以 `flag: 'wx'` 原子创建/读取 `desktop-instance-id`（格式 `desk_<32位hex>`）以及本地设备凭据 `local-device-secret`（32 字节随机 hex，仅由 Electron 主进程持有，**严禁写入 Cookie、严禁通过 IPC 暴露给渲染进程浏览器 JS**）。
   - Electron 主进程在拉起本地 Python 后端与 `tool_worker` 时，通过子进程环境变量传入：
     - `DESKTOP_LOCAL_MODE=1`
     - `OMNI_LOCAL_DESKTOP_TOKEN=<local-device-secret>`
     - `OMNI_LOCAL_DEVICE_LABEL=<os.hostname()>`
     - `OMNI_DESKTOP_INSTANCE_ID=<desk_...>`
2. **后端首次登录自动建立本机设备记录与同机多账号切换原子改绑（M2）**：
   - 在 `desktop_devices` 表保持原 schema 兼容并扩展 `db.py` 现有 `_sqlite_add_column_if_missing` 补列 `origin TEXT DEFAULT 'manual'` 区分 `local_auto` 与旧手动登记（Postgres 同步补列/Alembic 迁移）。
   - **实查约束**：`models.py` 对 `desktop_devices.token_hash` 建有**全表唯一约束**（不带 `user_id` 也不带 `WHERE revoked_at IS NULL`）；`desktop_channel.py:47` 按 `token_hash` 查询时不带 `user_id`；`desktop.py:106` 校验 `proof.user_id != user_id` 直接返 `403`。因此同一台电脑切换登录账号 B 时，若尝试二次 `INSERT` 会撞唯一约束，若不改绑则账号 B 操作会被判 `403`！
   - **确定原子规则（仅在 `DESKTOP_LOCAL_MODE=1` 且 `POST /api/auth/login` 成功后单事务执行 `ensure_or_rebind_local_auto_device(db, user_id)`）**：
     - 按 `token_hash = sha256(OMNI_LOCAL_DESKTOP_TOKEN)` 查找唯一记录：
       1. **不存在行（首次登录）**：`INSERT` 1 条有效记录（`user_id = user.id`, `label = OMNI_LOCAL_DEVICE_LABEL`, `origin = "local_auto"`, `revoked_at = NULL`）。**登录前绝不预先写入记录**。
       2. **已存在且活跃（`revoked_at IS NULL`）且 `row.user_id != user.id`（同机切换账号）**：在单个写事务内**原子将 `row.user_id` 改绑为当前登录 `user.id`**（同时取消上一账号在该设备上残留的 `queued`/`claimed` 工单，防止账号 A 任务串入账号 B），绝不二次插入，也不返回 `403`；随后由 Electron 主进程通知 `tool_worker` 刷新 `binding` 缓存。
       3. **已存在且已撤销（`revoked_at IS NOT NULL`）**：**绝不自动复活**（无论同账号重登还是切换账号，均保持撤销态以确保撤销安全边界持久化；当前登录用户如确需启用本机工具，可在设置页点击「重新建立本机设备」，单事务原子更新 `user_id = current_user.id, revoked_at = NULL`）。
3. **撤销与「重新建立本机设备」闭环（`UPDATE` 复用行 + `GET /api/desktop/local/binding` `409/403` 分离 + 过滤列表顶部入口）**：
   - **状态码严格分离（显式区分 `local/binding` 与 6 个工作端点）**：实查 `desktop/tool_worker.py:381-390, 417-420` 遇到 `401` 或 `403` 均直接 `SystemExit(0)` 退出。改造后：
     - **`GET /api/desktop/local/binding`**（`tool_worker` 启动与轮询换取 `device_id` 的专用端点）：
       - 首次登录前尚未建立本机设备记录（请求携带的 `X-Omni-Package` 匹配本机 `OMNI_LOCAL_DESKTOP_TOKEN` 但库中尚无对应 `token_hash` 行）：返回 **`409 Conflict`（`detail="not_enrolled"`）**，`tool_worker` 不退出，按 2s 间隔静默轮询等待用户完成首次登录；
       - 设备已被撤销（行存在且 `revoked_at IS NOT NULL`）或 `X-Omni-Package` 缺失/不匹配：返回 **`403 Forbidden`**（已撤销带 `detail="revoked"`），`tool_worker` 在 `revoked` 时立即停止领取与执行，转入 **`paused_revoked` 存活态**（不再自杀退出），并向 Electron 主进程报告「本机设备已撤销（本地工具已停用）」。
     - **其余 6 个桌面工作端点**（`propose`、`commit`、`finish`、`work/claim`、`work/reconcile`、`work/finish`）：**继续保持缺头、无效、未绑定或已撤销一律返回 `403 Forbidden`**（不返回 `409`）。
   - **撤销与前端入口放置（L4）**：设置页 -> 设备列表保留现有 `GET /api/desktop/devices`（由 `desktop_devices.py:36` 过滤 `revoked_at IS NULL`）与 `POST /api/desktop/devices/{id}/revoke`（将 `revoked_at` 置为 UTC 当前时间并取消该设备 `queued`/`claimed` 工单）。由于已撤销行不会出现在 `list_devices()` 返回结果中，新增本机只读状态接口 `GET /api/desktop/local/status`（返回 `{ state: "active" | "revoked" | "not_enrolled", label }`），在 `DevicesPanel.tsx` **弹窗顶部**（表格上方，仅 Electron 桌面模式可见）放置常驻**「本机设备状态」条**：撤销后即使下方表格为空，顶部状态条仍直接展示「本机设备已撤销，本地工具已停用」与「重新建立本机设备」主按钮（同时在 `DesktopSettingsPanel.tsx` 提供快捷跳转入口）。
   - **重新建立（单事务 `UPDATE` 复用行，杜绝 `IntegrityError`）**：新增 `POST /api/desktop/devices/local/recreate`（仅 `DESKTOP_LOCAL_MODE=1` 可用）：在单事务内按 `token_hash = sha256(OMNI_LOCAL_DESKTOP_TOKEN)` 查找已有记录并执行 **`UPDATE SET revoked_at = NULL, user_id = current_user.id, label = OMNI_LOCAL_DEVICE_LABEL, origin = 'local_auto'`**（仅当不存在行时才 `INSERT`），返回 `{ id, label, created_at }`（绝不返回明文 Token）；成功后 Electron 主进程通过 stdin 向存活的 `tool_worker` 下发 `{"cmd": "resume"}` 唤醒（若 worker 意外缺失则重新拉起）。
4. **去掉 `DESKTOP_COOKIE` 依赖后的 6 个端点精确鉴权改造（M1）**：
   - **实查断点**：`backend/app/api/desktop.py` 中以下 **6 个工具工人/本地动作接口**目前全部强制声明 `current_user: User = Depends(get_current_user)`（`backend/app/core/auth.py` 无 `omni_session` Cookie 直接返回 `401`）：
     1. `POST /api/desktop/propose`（第 119 行）
     2. `POST /api/desktop/commit`（第 143 行）
     3. `POST /api/desktop/finish`（第 179 行）
     4. `POST /api/desktop/work/claim`（第 253 行）
     5. `POST /api/desktop/work/reconcile`（第 267 行）
     6. `POST /api/desktop/work/finish`（第 288 行）
   - **确定改造方案**：在 `backend/app/api/desktop.py` 抽离统一依赖 `_resolve_desktop_caller(request, db) -> tuple[int, PackageProof]` 替换上述 6 个路由上的 `Depends(get_current_user)` + `_recognized(...)`：
     - **当 `DESKTOP_LOCAL_MODE=1`（桌面本机模式）**：先通过 `recognize_package(request.headers.get("x-omni-package"))` 验证有效 `PackageProof(device_id, user_id)`（上述 6 个工作端点在 `X-Omni-Package` 缺失、无效、尚未绑定或已撤销时**继续一律返回 `403`**）；**不再要求 `omni_session` Cookie**，直接以 `proof.user_id` 作为调用方 `user_id`（若请求碰巧同时携带了 `omni_session` Cookie，仍额外校验 `cookie_user.id == proof.user_id` 防止跨账号串用），并继续严格断言 `proof.device_id == body.device_id`（适用接口）及 `proof.user_id == target.user_id`（目标 `TaskRun` / `DesktopWorkItem`）。同时配合专用 `GET /api/desktop/local/binding`（同样仅凭 `X-Omni-Package` 鉴权：首次登录前尚无绑定行时返回 `409 detail="not_enrolled"`，已撤销或头无效时返回 `403`）供 `tool_worker` 动态换取 `device_id`。
     - **当 `DESKTOP_LOCAL_MODE=0`（虚拟机/网页模式）**：100% 保持既有 `get_current_user`（`omni_session` Cookie 缺席返 `401`）+ `recognize_package`（`X-Omni-Package` 缺席/错绑返 `403`）双重校验逻辑不动，零放宽远程安全边界。
     - **配套单测要求**：在 `win-3` 针对全部 6 个接口补齐矩阵单测——(a) `DESKTOP_LOCAL_MODE=1` 无 Cookie + 有效 `X-Omni-Package` 放行；(b) `DESKTOP_LOCAL_MODE=1` 无 Cookie + 无/撤销 `X-Omni-Package` 返 `403`；(c) `DESKTOP_LOCAL_MODE=0` 无 Cookie + 有效 `X-Omni-Package` 仍返 `401`。
5. **禁用旧登记端点 + CORS 收紧 + HMAC 守卫（100% 守住 `WebStillDenied` 数学不变式）**：
   - **关闭明文下发端点**：实查 `backend/app/api/desktop.py:218-230` 的 `POST /api/desktop/devices` 会向已登录浏览器返回明文 `token`，且 `SameSite=Lax` Cookie 在 `127.0.0.1` 跨端口会被携带。因此在 `DESKTOP_LOCAL_MODE=1` 下**必须直接关闭 `POST /api/desktop/devices`（返回 `404`）**，杜绝本机浏览器自行登记并窃取明文 Token。
   - **严格收紧本机 CORS**：桌面模式下 FastAPI CORS `allow_origins` 仅允许 `[f"http://127.0.0.1:{OMNI_PORT}"]`（显式移除开发默认 `http://localhost:5173`）。
   - **IPC + HMAC 守卫 `local/recreate`**：`POST /api/desktop/devices/local/recreate` 除校验登录态外，还强制校验 Electron 主进程用 `local-device-secret` 签发的 30 秒时效 HMAC 请求头（`X-Omni-Desktop-Signature` + `X-Omni-Desktop-Timestamp` + `X-Omni-Desktop-Action: recreate`）；前端点击「重新建立本机设备」时走 `ipcRenderer.invoke("desktop-recreate")` 由主进程签名转发，普通浏览器直接 `fetch` 恒返回 `403`（同步确保 `frontend/src/api/client.ts` 不新增 `enrollDevice` 导出，满足 `backend/tests/test_desktop_surface.py` 源码断言）。
   - **确认卡契约完整保留**：确认卡按钮继续由 Electron `desktop/preload.js`（受 `contextIsolation: true` 保护）注入到 `[data-mode="desktop"]` 节点并通过 `ipcRenderer.invoke("desktop-confirm", ...)` -> 主进程 `confirmViaWorker(parsed)` -> `tool_worker` stdin 校验执行，浏览器页面脚本无法伪造确认执行，与 `verification/desktop/Desktop.tla` 中 `WebStillDenied`、`SameActionOnce`、`ContinueSameJob` 完全一致。

---

### 2.4 Windows Python 后端与 `tool_worker` 打包、拉起、守护与启动等待窗

#### 1. Python 打包方案量化对比与选型结论

| 维度 | 方案 A：**PyInstaller `onedir` 共享运行时多入口**（**推荐选定**） | 方案 B：Nuitka（C 编译 `standalone`） | 方案 C：Windows Embeddable Python + 预装 `site-packages` |
|---|---|---|---|
| **构建速度与 CI 稳定性** | 快（2–4 分钟），FastAPI / SQLAlchemy / Pydantic / Uvicorn / `cryptography` 生态钩子成熟，Windows GitHub Actions 开箱即用 | 极慢（25–45 分钟），对 `pydantic_core` / `sqlalchemy` 动态导入及 C 扩展易出编译兼容问题 | 快（1–2 分钟），但需手工处理 `python311._pth` 路径隔离、`pip` 交叉二进制与 VC++ 运行时 DLL |
| **产物结构与体积预估**（*均为预估值，以 `win-9` 实际打包测得为准*） | **关键优化**：使用单 `_internal/` 共享依赖目录 + 统一入口 `omni-runtime.exe`（通过子命令 `backend` / `tool-worker` / `py` / `reset-admin-password` 路由）。解压后：Electron (~95 MB) + 精简 `omni-runtime` (~40–55 MB) + **内置精简 MinGit (~75–90 MB)** ≈ 合计 **~210–240 MB**；NSIS LZMA 压缩安装包预估约 **~95–130 MB**（含 MinGit ~25–35 MB 压缩体） | 与 PyInstaller `onedir` 接近，但调试堆栈晦涩 | 解压后含数千个零散 `.py`/`.pyc` 文件，NSIS 安装拷贝与 Defender 逐文件扫描耗时显著更长 |
| **冷启动时间预估**（*Windows 11 SSD 预估值，以 `win-9` 实机测得为准*） | 二次冷启动目标 **1.5–3.0 秒**到后端就绪、**3–5 秒**到首屏可交互（无 `onefile` 临时目录解压开销；首次安装后若触发 Windows Defender 扫描可能延长至 8–15 秒，由启动等待窗慢启动机制承接） | 1.2–2.5 秒 | 2.0–4.0 秒（大量小文件 I/O + Defender 逐文件扫描） |
| **进程辨识与杀毒误报** | `onedir` 相比 `onefile` 误报率大幅降低；可配合代码签名证书签名单个 `omni-runtime.exe` | 误报略低但排查难 | `python.exe` 通用进程名在任务管理器中难以区分且易被企业 EDR 策略拦截 |
| **决定** | **选定方案 A：PyInstaller `onedir` 共享运行时单二进制多入口（`omni-runtime.exe`）** | 否决（构建成本与兼容风险过高） | 备选（仅作为开发机无 PyInstaller 调试回退） |

#### 2. 确定构建链、内置精简 MinGit（H1）与 Windows 目录布局

- **Python 版本统一为 Python 3.11（L4）**：与本仓库 `backend/Dockerfile`（`FROM python:3.11-slim`）及全部 16 个 `.github/workflows/*.yml` CI 任务保持完全一致，避免在打包阶段引入跨主次版本的依赖兼容风险（Windows 官方 Python 3.11 内置 SQLite `>= 3.42`，完全满足 WAL、部分唯一索引与布尔字面量）。
- **构建脚本**：新增 `desktop/scripts/build-python-runtime.py` + `desktop/pyinstaller/omni_runtime.spec`（在 Windows x64 构建机上执行，Python 3.11；注：12 个开源参考仓中均无 Python FastAPI 的 PyInstaller `onedir` spec，Eigent 采用 `uv` 零散 venv 打包会带来大量小文件拷贝开销，因此 PyInstaller spec 为本仓自研，同时借鉴 Eigent 的固定版本/校验和构建纪律）：
  - 使用经逐包核对的独立精简依赖清单 `backend/requirements-desktop.txt`：
    - **必须保留**：`fastapi`、`uvicorn[standard]`、`python-multipart`、`pydantic`、`pydantic-settings`、`sqlalchemy`、`bcrypt`、`itsdangerous`、`cryptography`、`PyYAML`、`httpx`、`openai`、`langgraph`、`python-docx`、`openpyxl`、`pypdf`、`pymupdf`（注：仓内原无 `defusedxml`，不凭空引入）；
    - **明确剔除**：`celery`、`redis`、`boto3`/`botocore`、`qdrant-client`、`psycopg`/`psycopg-binary`、`ragas`、`datasets`、`langchain-openai`、`docker`、`pytest`。
  - 入口调度器 `desktop/runtime_entry.py`（**四子命令模式**）：
    - `omni-runtime.exe backend` -> 启动 Uvicorn 挂载 `app.main:app`（`host="127.0.0.1"`, `port=int(env["OMNI_PORT"])`, `workers=1`, `log_config=...`）。
    - `omni-runtime.exe tool-worker` -> 启动 `desktop.tool_worker.main()`。
    - `omni-runtime.exe py -c <script> [args...]` -> 受控嵌入式 Python 执行子命令，专门承接 `packages/hermes_basic_tools/vendor/tools/file_operations.py:738-750, 767`（`_python_interpreter_cmd()` 拼出 shell 命令串后在 `:767` 执行 `f"{py} -c \"...\""`，由 `:820` 与 `:1360` 经 `_exec_python_snippet` 调用）：冻结态检测 `getattr(sys, "frozen", False)` 时，`_python_interpreter_cmd()` 返回带 `py` 子命令的 shell 命令串（如 `f'"{sys.executable}" py'`），从而路由至 `omni-runtime.exe py -c ...`，开发态零改动。
    - `omni-runtime.exe reset-admin-password` -> 本机离线/托盘管理员密码重置子命令（仅操作本机 SQLite `users.id=1` 的 `password_hash`，服务 M2 密码找回）。
  - `--add-data` 显式打包非 `.py` 资源：
    - `backend/app/agents/harness/constitution.yaml` -> `app/agents/harness/`
    - `packages/hermes_basic_tools/vendor` 与 `shims` -> `packages/hermes_basic_tools/`

- **Windows 内置精简 MinGit / PortableGit 打包与运行时回退（H1，已定）**：
  - **依赖实查**：`packages/hermes_basic_tools/vendor/terminal_backends/local.py`（`_find_bash()` 与 `_compute_git_bash_bin_dirs()`）、`vendor/pm/shell.py`、`vendor/tools/file_operations.py` 及 `desktop/tool_worker.py` 在 Windows 上执行终端与文件命令均依赖 Git Bash。
  - **构建期内置脚本**（新增 `desktop/scripts/setup-mingit.mjs`，合并移植 **Eigent** `scripts/preinstall-deps.js`（Apache-2.0）与 **LobsterAI** `scripts/setup-mingit.js`（MIT））：
    1. 下载官方嵌入式 **MinGit x64 ZIP**（借鉴 Eigent `installMinGit()`：**固定版本号 + 硬编码 SHA256 强校验 + 版本标记文件**，保证构建可复现；优先选 MinGit 而非完整 PortableGit 以控制体积）；
    2. 支持离线包路径（`OMNI_MINGIT_ARCHIVE`）与镜像地址覆盖（`OMNI_MINGIT_URL`）及 `--required` 严格门禁（借鉴 LobsterAI）；
    3. 解压至 `desktop/resources/mingit/`，确保 `dev/shm` 与 `dev/mqueue` 目录存在，裁剪 `doc`/`man`/`vim`/`perl5`/`git-gui` 等非必需文件，并构建期强校验 `usr/bin/bash.exe` 或 `bin/bash.exe` 存在且可执行 `bash -c "exit 0"`。
  - **运行时优先级与系统回退（直接复用已 vendor 的 Hermes `pm/shell.py`）**：
    - Electron 主进程在拉起 `tool_worker`（及按需后端）前，检测 `path.join(process.resourcesPath, "mingit", "usr", "bin", "bash.exe")`（及 `bin/bash.exe`）；若存在，将其注入环境变量 **`HERMES_GIT_BASH_PATH`**。
    - 本仓已 vendor 的 `packages/hermes_basic_tools/vendor/pm/shell.py:44-66` (`windows_bash_candidates`) **已将 `HERMES_GIT_BASH_PATH` 列为最高优先级**；若内置路径缺失或校验失败，自动回退至系统已安装的 Git for Windows（`C:\Program Files\Git`、`%LOCALAPPDATA%\Programs\Git` 及排除 `System32`/`WindowsApps` WSL stub 后的 `PATH`）；同时 `local.py:731` 已原生兼容 MinGit `<root>\usr\bin\bash.exe` 目录层级并自动补齐 coreutils `PATH`。

- **安装后目录布局（`perMachine: false` 默认安装于 `%LOCALAPPDATA%\Programs\Omni-Butler\`）**：

```text
%LOCALAPPDATA%\Programs\Omni-Butler\            # 只读程序安装目录（无需管理员权限）
├── Omni-Butler.exe                             # Electron 33 主程序
├── resources\
│   ├── app.asar                                # Electron 主进程/预加载/启动等待页
│   ├── frontend\                               # frontend/dist 静态产物（由 FastAPI 托管）
│   ├── runtime\                                # PyInstaller onedir 共享运行时（Python 3.11）
│   │   ├── omni-runtime.exe                    # backend / tool-worker / py / reset-admin-password 统一入口
│   │   └── _internal\                          # 共享 Python DLL、site-packages、hermes_basic_tools
│   ├── mingit\                                 # 内置精简 MinGit（含 usr\bin\bash.exe 与核心 coreutils）
│   └── tray\                                   # Windows 托盘 .ico 图标

%APPDATA%\Omni-Butler\                          # 可写用户数据目录（支持中文用户名路径）
├── data\
│   ├── omni_butler.db                          # SQLite WAL 主库（+ -wal / -shm）
│   ├── blobs\                                  # LocalBlobStore 聊天图片存储目录
│   ├── harness\                                # harness-audit.jsonl 审计日志
│   └── deliveries\                             # delivery_bind 本地目录
├── desktop-state\                              # tool_worker 状态（OMNI_DESKTOP_STATE / hermes_home）
├── logs\
│   ├── main.log                                # Electron 主进程滚动日志
│   ├── backend.log                             # FastAPI 后端滚动日志（单文件 <= 5MB，保留 3 份）
│   └── tool-worker.log                         # tool_worker 滚动日志
├── desktop-instance-id                         # Eigent 风格本机实例 ID
├── runtime-secrets.json                        # 自动生成的 SECRET_KEY 等本机密钥
├── local-device-secret                         # 本机 X-Omni-Package 密钥（严禁泄露给渲染层）
└── settings.json                               # 桌面偏好（开机启动、系统通知开关等，原子写 .tmp->rename）
```

#### 3. Windows 路径、中文路径、编码与冻结包兼容修复清单（基于实查）

| 文件与行号 | 现状问题 | 确定修复方案 |
|---|---|---|
| `backend/app/agents/harness/audit.py:14` | `_AUDIT_DIR = Path(__file__).resolve().parents[3] / "data" / "harness"` 指向只读安装目录 | 优先读 `OMNI_AUDIT_DIR`，其次 `Path(OMNI_DATA_DIR) / "harness"`，最后回退原相对路径。 |
| `backend/app/services/delivery_bind.py:92` | 默认 `"/tmp/omni-deliveries"` 为 POSIX 路径 | 优先读 `OMNI_DELIVERY_DIR`，其次 `Path(OMNI_DATA_DIR) / "deliveries"`，最后 `Path(tempfile.gettempdir()) / "omni-deliveries"`。 |
| `backend/app/agents/tools/registry.py:431` | `root = Path(__file__).resolve().parents[4]` 定位 `packages/hermes_basic_tools` | 新增统一解析函数 `resolve_resource_root()`：优先读 `OMNI_RESOURCE_DIR`，其次 `Path(sys._MEIPASS)`（PyInstaller 冻结态），最后回退源码 `parents[4]`。 |
| `desktop/result_outbox.py:8-13` | `_ROOT = Path(__file__).resolve().parents[1]` 定位 `packages/hermes_basic_tools` | 同步改用 `OMNI_RESOURCE_DIR` / `sys._MEIPASS` / 源码路径三级解析。 |
| `backend/app/agents/harness/constitution.py:11` | `Path(__file__).with_name("constitution.yaml")` | 验证在 PyInstaller `onedir` 中通过 `--add-data` 保留同目录相对位置（加冻结态加载单测）。 |
| `packages/hermes_basic_tools/vendor/tools/file_operations.py:738-750, 767`（由 `:820, 1360` 调用） | `_python_interpreter_cmd()` 返回解释器 shell 命令串并在 `:767` 拼接 `f"{py} -c \"...\""`；冻结态下 `sys.executable` 为 `omni-runtime.exe`，不支持直接 `-c` | 冻结态检测 `getattr(sys, "frozen", False)` 时，`_python_interpreter_cmd()` 返回带 `py` 子命令的 shell 串（`f'"{sys.executable}" py'`），使 `f"{py} -c ..."` 自动路由至 `runtime_entry.py` 的 `py` 子命令执行。 |
| `packages/hermes_basic_tools/vendor/terminal_backends/process_registry.py:816` | Windows 默认仅传 `windows_hide_flags()`（`CREATE_NO_WINDOW`），子进程留在父进程树内，若对 `tool_worker` 执行 `taskkill /t` 会误杀后台任务 | 持久化非 PTY 后台任务路径直接复用本仓已 vendor 的 Hermes `windows_detach_flags()`（`_subprocess_compat.py:192-217`，含 `CREATE_BREAKAWAY_FROM_JOB`），同时严格分离 `stopWorkerForRestart()`（无 `/t`）与 `stopAllForQuit()`（有 `/t`）。 |
| **中文路径 & UTF-8 编码** | Windows 默认 ANSI 代码页（GBK/CP936）导致 Python 日志/JSON/中文用户名路径乱码 | Electron 拉起子进程时强制注入 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`、`PYTHONUNBUFFERED=1`；所有进程拉起一律使用 `spawn(exe, args, { shell: false, windowsHide: true })`（**严禁 `shell: true`**，避免空格与中文路径被 `cmd.exe` 截断）；stdout/stderr 解码采用 `StringDecoder('utf8')`（移植 `OpenSuperBot`）；SQLite URL 对 Windows 含中文/空格路径采用 SQLAlchemy `URL.create("sqlite", database=str(db_path))` 彻底绕过 URL 解析转义陷阱！ |
| **Windows 分级进程终止（守住 `NonPtySurvivesWorkerCrash`）** | 笼统使用 `taskkill /pid <pid> /f /t` 会在重启 `tool_worker` 时连带杀死独立后台非 PTY 子进程，破坏 `ProcessLifecycle.tla` 不变式 | 严格分离为两套终止操作：<br>1) `stopWorkerForRestart(pid)`（用于 `tool_worker` 异常重启）：先通过 stdin 发送 `shutdown` 等待 2s，超时后执行 `taskkill /pid <pid> /f` **（严禁加 `/t`）**，保留已脱离的后台非 PTY 子进程交由新 `tool_worker` 通过 `adopt_processes()` -> `recover_from_checkpoint()` 接管；<br>2) `stopAllForQuit()`（**仅限**托盘「退出」、Windows `session-end`、更新安装前）：先优雅停机等待 5s，超时后对后端与残留子进程树执行 `taskkill /pid <pid> /f /t`（移植 `Goose` `gooseServe.ts`）；同时为后端与 `tool_worker` 注入 `OMNI_PARENT_PID` 父进程失联 5s 自退守护。 |

#### 4. 本机后端拉起、退避守护与启动等待窗

- **端口分配与就绪探测**（移植 `Goose` `gooseServe.ts` + `Rowboat` `server-host.ts`）：
  1. 主进程通过 `net.createServer().listen(0, '127.0.0.1')` 获取可用回环端口并释放，随后拉起 `omni-runtime.exe backend` 绑定 `127.0.0.1:<port>`。
  2. 每 150ms 轮询 `GET http://127.0.0.1:<port>/health`，且校验响应 JSON 中 `status === "ok" && app === "Omni-Butler"`（防止极端端口重用误连其他程序）。
- **后端退避守护（`desktop/src/main/backendSupervisor.js`）**（移植 `OpenSuperBot` `supervisor.ts` + `OpenMausBot` `server-supervisor.mjs`）：
  - 同一时刻只持有 1 个后端子进程句柄，通过 `shutdown()` 幂等退出。
  - **退避策略**：运行中意外退出时按 `1s -> 2s -> 4s` 指数退避自动拉起；仅当新进程就绪且**稳定运行满 60 秒**后才清零崩溃计数（防止「秒起秒崩」死循环）。
  - **连续失败保护**：5 分钟窗口内连续崩溃达到 3 次（或首次启动即失败且非用户取消）停止自动重试，弹出/切换至**错误恢复视图**，展示脱敏后的尾部日志（屏蔽所有 Token/Key）与「重试启动」「打开日志目录」「退出」按钮。
  - **`tool_worker` 独立守护**：后端就绪后拉起 `omni-runtime.exe tool-worker`，同样应用退避重启（与后端解耦：后端重启期间暂停 `tool_worker`，后端恢复就绪后自动重新拉起；若设备已被用户撤销返回 403，则进入 `paused_revoked` 态不再刷屏重试）。
- **启动等待窗（`desktop/src/main/startWindow.js` + `desktop/src/start/start.html`）**（移植 `DS-Bot` `StartWindow` + `FullDots` 启动页；仅抽象借鉴 `nanoMuse` 慢启动思路，不复制其 GPL 代码）：
  - 应用启动先创建轻量浅色启动等待窗（`560 × 380`，底色 `#FCFCFC`，居中展示产品标识、阶段文案「正在准备本地数据 → 正在启动本地服务 → 正在打开工作区」）。
  - **无闪白显示**：遵循 DS-Bot 技巧，`show: false` 等待页面 `painted` 事件后再显示（超时 2s 兜底显示）。
  - **慢启动承接（Windows Defender 首次扫描常见）**：超过 8 秒提示「首次启动耗时较长，正在继续初始化...」；超过 45 秒不强杀存活中的后端进程，展示「继续等待」与「查看日志 / 退出」按钮。
  - **启动失败**：后端进程提前退出或健康检查失败时，立即切换失败态，展示脱敏诊断原因与「重试」「打开日志目录」「退出」操作。
  - **交接**：主窗口加载 `http://127.0.0.1:<port>/` 完成首次绘制后显示主窗口并平滑关闭启动等待窗（若以 `--background` 开机静默启动，则不显示启动等待窗与主窗口，直接常驻托盘）。

---

### 2.5 托盘、单实例、系统通知、Windows NSIS 安装包、空闲自动更新与可选开机启动

1. **单实例（`desktop/src/main/singleInstance.js`）**（最小改造移植 **OpenMausBot** `electron/single-instance.mjs`，Apache-2.0）：
   - 应用最顶部调用 `app.requestSingleInstanceLock()`；未获锁直接 `app.quit()`。
   - 移植 `activateExistingWindow`：监听 `second-instance` 事件，无论主窗口处于隐藏在托盘还是最小化状态，统一执行 `setSkipTaskbar(false)` -> `restore()` -> `show()` -> `focus()`（结合 `Hermes` `minimize-to-tray.ts` Windows 焦点修复）。
   - 移植幂等 `releaseSingleInstanceLock(app)`：在 `electron-updater` 触发 `before-quit-for-update` 安装重启前主动释放单实例锁，防止更新后新实例误判旧锁直接退出。
2. **托盘常驻、隐藏态到点提醒承接与退出清理（`desktop/src/main/trayManager.js`）**（移植 `LobsterAI` `trayManager.ts` + `DS-Bot` `shell.mjs` + `Hermes` `minimize-to-tray.ts`）：
   - `window-all-closed` 留空不退出。
   - 主窗口 `close` 事件在 `!isQuitting` 时调用 `event.preventDefault()`、Windows 下 `win.blur(); win.setSkipTaskbar(true); win.hide()`（**保持隐藏 `BrowserWindow` 与后端/进程内调度器常驻，不销毁窗口**，使 `memory-schedule-pulse` 到点提醒与 `watch-task-runs` 进展事件在托盘态仍正常推送并触达通知桥）；首次缩小到托盘可通过可关闭系统通知轻提示一次「Omni-Butler 已在托盘继续运行」。
   - 托盘图标使用 Windows 专属 `.ico`（开发态 `desktop/resources/tray/icon.ico`，打包态 `process.resourcesPath/tray/icon.ico`）；左键单击还原窗口，右键菜单包含：**「打开 Omni-Butler」**、**「检查更新」**、**「重置本机管理员密码」**（需原生二次确认对话框，服务 M2 防锁死）、分隔线、**「退出」**。
   - 仅当用户点击托盘「退出」或 Windows 系统关机/注销（监听 `session-end` / `before-quit`）时置 `isQuitting = true`，按序停止 `tool_worker` -> 优雅停机 FastAPI（含 SQLite WAL checkpoint）-> 销毁托盘 -> `app.exit(0)`。
3. **可开关系统通知（`desktop/src/main/notifications.js`）**（最小改造移植 **DS-Bot** `app/src/notifications.mjs` + **OpenMausBot** `electron/desktop-notifications.mjs`，均为 Apache-2.0）：
   - 使用 Electron 主进程原生 `Notification` API（设置 `app.setAppUserModelId("com.omnibutler.desktop")` 确保 Windows 10/11 Toast 通知正常归属且显示应用图标；移植 DS-Bot `createNotifications` 的聚焦抑制、最多 50 条上限、10 分钟 TTL 清理与点击单次唤起对应会话，并借鉴 OpenMausBot 读取 Windows 注册表 `ToastEnabled` 与识别 HRESULT 拒发，必要时引导用户打开 `ms-settings:notifications`）。
   - 配置项 `notificationsEnabled`（存 `settings.json`，默认 `true`，可在前端桌面设置面板随时关闭）。
   - 触发场景（仅在窗口未聚焦或已缩小到托盘时触发，避免打扰前台操作）：长任务完成、出现待用户审批的确认卡（日程/邮件/本机写文件/终端）、**托盘态到点日程提醒（`memory-schedule-pulse`）与任务进展提示（`watch-task-runs`）**、后端连续崩溃需介入。
4. **Windows NSIS 安装包（`desktop/electron-builder.yml`）**（移植 `Goose` `ui/desktop/electron-builder.nsis.yml` + 参考 `OpenMausBot` `electron-builder.yml`）：
   - `appId: com.omnibutler.desktop`，`productName: Omni-Butler`
   - `win.target`: `nsis`（x64，产物名 `Omni-Butler-${version}-win-x64-setup.exe`）
   - `nsis` 关键参数：
     - `oneClick: false`（允许用户确认路径，更符合桌面办公软件习惯）
     - `perMachine: false`（**仅安装给当前用户，绝不请求 UAC 管理员权限**）
     - `allowElevation: false`
     - `allowToChangeInstallationDirectory: true`
     - `packElevateHelper: false`（借鉴 Goose，彻底不打包提权助手）
     - `createDesktopShortcut: true`，`createStartMenuShortcut: true`
     - `deleteAppDataOnUninstall: false`（卸载默认保留 `%APPDATA%\Omni-Butler` 聊天记录，避免误删用户数据）
   - `extraResources` 打包 `frontend/dist` -> `frontend/`、PyInstaller `dist/omni-runtime` -> `runtime/`、**`desktop/resources/mingit` -> `mingit/`（内置精简 MinGit，H1）**、`desktop/resources/tray` -> `tray/`，并在安装目录写入轻量标记文件 `.installer-channel` 区分安装版与绿色压缩包（借鉴 Goose `autoUpdater.ts`）。
   - **代码签名策略（M7，已定）**：参照 `OpenMausBot`（`electron-builder.yml` + `electron/updater.mjs`），桌面第一版无代码签名证书时**显式省略 `publisherName`**（CI 断言生成的 `resources/app-update.yml` 不含 `publisherName`），让 `electron-updater` 跳过 Authenticode 签名校验，**继续保持空闲时 per-user NSIS `/S` 静默安装并重启**；CI 仍预留 `WIN_CSC_LINK` / `WIN_CSC_KEY_PASSWORD` 供后续接入 OV/EV 证书。
5. **`electron-updater` 自动更新发布源、等待上限（M6）与无签名空闲静默安装（M7）**：
   - **发布源（已定方案）**：默认采用 **GitHub Releases**（`provider: github`, `owner: y4483784-png`, `repo: omni-butler`，自动产出 `latest.yml` 与 blockmap 增量差量更新）；同时支持通过环境变量 `OMNI_UPDATE_FEED_URL` 或 `settings.json` 覆盖为自定义 Generic HTTP Feed（便于内网/镜像分发测试）。
   - **检查与下载策略**（借鉴/移植 **OpenMausBot** `electron/updater.mjs`）：应用启动完成 15–30 秒后首次静默检查，此后每 4 小时及电源唤醒（`powerMonitor.on("resume")` 延迟 10 秒）检查一次；`autoDownload = true`，下载期按需挂载 `powerSaveBlocker("prevent-app-suspension")`（上限 1 小时且电池供电时不阻止休眠）；**`autoInstallOnAppQuit = false` 改由受控静默更新器接管**，严禁在活跃任务执行到一半时强行拉重启！
   - **空闲检测判定条件（`desktop/src/main/updateWhenQuiet.js`，移植 `OpenMausBot` `electron/update-when-quiet.mjs`，等待分级设计模式借鉴 `OpenMausBot` `server/move-waits.ts`）**：
     只有当**以下 5 项条件全部满足**时，才允许进入静默安装流程：
     1. **下载就绪**：新版本已通过 SHA512 校验且该版本安装重试次数 `< 3`；
     2. **后端活跃任务与审批等待分级判定（解决 M6，防 `waiting_person` 与被动会话监听 SSE 永久阻塞更新）**：调用 `GET http://127.0.0.1:<port>/api/desktop/runtime/busy`（设计模式对齐 **OpenMausBot** `electron/update-when-quiet-main.mjs` + `server/move-waits.ts`）：
        - **显式排除被动会话监听 SSE**：实查 `frontend/src/services/sessionWatch.ts` / `backend/app/api/sessions.py:82-131`（`GET /api/sessions/{session_id}/events`）只要加载了会话（包括窗口最小化到托盘常驻期间）就会持续保持长连接；若统计全部活跃 SSE 连接数作为硬阻塞，空闲自动更新将**永远无法触发**。因此忙碌探针**明确排除被动 `session-watch` SSE 订阅**，仅统计真实工作负载；
        - **硬阻塞（仅真实工作活跃时持续等待，直至结束）**：正在生成/流式输出的聊天轮次（活跃 `POST /api/chat` 生成流计数 > 0，不含被动 `/api/sessions/{id}/events` 监听流）、`task_runs.status == 'running'` > 0、`InProcessTaskRunner.active_job_count > 0`（在途进程内后台任务）、定时维护巡检锁正被持有、`desktop_work_items.status IN ('queued', 'claimed')` > 0（在途本机工具/worker 执行）、`schedule_confirm_claims.status == 'unknown'` > 0（外部写入回执尚在途中）；
        - **有上限等待（严禁无限阻塞）**：对于 `task_runs.status IN ('waiting_person', 'waiting_resource')` 及 `schedule_confirm_claims.status == 'open'` 的待审批卡片/提问，参考 OpenMausBot `server/move-waits.ts`（`WAIT_CEILING_MS = 30 * 60_000`）：**按「自更新器首次观测到该等待项起满 30 分钟」作为明确阻塞上限**——未满 30 分钟时视作忙碌并推迟安装，超过 30 分钟后该等待项不再阻塞自动更新（用户是否在前台操作、是否缩至托盘或系统空闲由下方第 4 项统一判定，避免两套条件冲突；因所有聊天消息与未点击确认卡均持久化于 SQLite，重启升级后依然可正常继续点击确认，不会丢失状态）；
     3. **工具工人空闲**：`tool_worker` 无正在执行的终端/文件任务且 `result_outbox` 无未回报的 `inflight/` / `pending-results/` 文件；
     4. **用户非活跃编辑态**：主窗口已隐藏到托盘超过 2 分钟 **或** Windows 锁屏（`powerMonitor` `lock-screen`） **或** 系统空闲 `powerMonitor.getSystemIdleTime() >= 600`（10 分钟）且前端输入框无未发送草稿；
     5. **安装前内存单飞锁门（`hold`）**：向后端发 `POST /api/desktop/runtime/hold-for-update` 获取**纯内存态、单飞、带 60 秒自动过期 TTL 的 `hold_token`**（绝不持久化到 SQLite，进程崩溃重启自动归零，防永久死锁新请求），暂停新作业领取并二次复查全部硬阻塞项仍为 0；若失败或被取消则带 `hold_token` 调用 `POST /api/desktop/runtime/release-update-hold` 精确释放。
   - **空闲静默安装与兜底说明（M7，已定）**：
     - 桌面第一版在 `electron-builder.yml` 中**省略 `publisherName`** 跳过签名校验，`hold` 成功后按序释放单实例锁（`releaseSingleInstanceLock(app)`）、调用 `stopAllForQuit()` 优雅关闭 `tool_worker` 与后端（完成 WAL checkpoint），并调用 **`autoUpdater.quitAndInstall(true, true)`** 执行 per-user NSIS `/S` 静默覆盖安装与自动重启（同时记录 `update-when-quiet.json`，若此前窗口隐藏在托盘，重启后按 `reopenedOutOfSight()` 保持安静驻留托盘）。
     - **实机验证与兜底**：`win-10` 须在未签名每用户环境下实机验证上述 `/S` 静默安装与重启链路；**仅当**实测在特定 Windows 安全策略或 SmartScreen/MOTW 策略下被系统阻断时，保留退回 `quitAndInstall(false, true)` 交互安装器的受控兜底分支并在日志/状态中记录原因。
   - **主动更新覆盖入口**：用户在托盘或桌面设置页点击「立即重启并更新」时，可主动覆盖忙碌等待——若检测到仍有活跃任务，弹窗提示「当前有任务正在执行，可选择等待完成后自动更新，或确认中断后立即更新」。
6. **可选开机启动（`desktop/src/main/loginItem.js`）**（移植 `Nod` `desktop/main/login-item.mjs`）：
   - 默认值：**关闭（`false`）**。
   - 仅在打包态（`app.isPackaged`）写入 Windows 注册表当前用户启动项：`app.setLoginItemSettings({ openAtLogin: enabled, args: ['--background'] })`。
   - **写后回读核验**：调用 `app.getLoginItemSettings({ args: ['--background'] }).executableWillLaunchAtLogin` 核对结果，若不一致则自动回滚 `settings.json` 并向前端返回错误提示（移植 `Nod` `main.mjs` 回滚逻辑）。
   - **严禁误用 Rowboat Squirrel Stub**：NSIS 安装版可执行文件始终位于固定路径 `<installDir>\Omni-Butler.exe`，无版本化子目录，不可套用 Squirrel 的上一级 stub 路径逻辑。

---

### 2.6 前端明亮改版、最左侧空机器人列与未来多机器人演进边界

前端视觉体系、WCAG AA 色值校核、Token 定义、三栏布局、现有 12+ 组件改造清单以及未来多机器人演进边界已完整独立成文：[`docs/plans/windows-desktop-design.md`](./windows-desktop-design.md)。核心要点摘要如下：
- **桌面版与网页版共用同一套明亮界面（L5，已定）**：Windows 桌面版与保留的虚拟机网页版**共用同一份改版后的 `frontend/` 代码与样式**，不拆分两套视觉主题；仅按 `/api/capabilities` 与 `window.omniDesktop` 门控知识库与桌面专属设置面板的显隐。
- **配色与气泡**：极浅灰白画布 `#FCFCFC`、浅灰侧栏 `#F7F7F7`、更浅留空机器人轨 `#F3F3F3`、极淡分割线 `rgba(20,20,20,0.08)`；助手回复左侧浅灰圆角块 `#EEEEEE`（文字 `#141414`），用户消息右侧深黑圆角块 `#070707`（文字 `#FCFCFC`）；底部白底微浮起长圆角输入条（单行 `22px`、多行 `18px`）；品牌蓝 `#4462F6` 仅用于圆形发送按钮、主确认动作与焦点环。
- **三栏布局与空机器人列**：最左侧独立 `56px` `<BotRail />`（本版留空，无假内容） + `248px` `<SessionSidebar />`（保留会话列表与设备/记忆/产物/审计/桌面设置/账号入口，知识库仅在 `/api/capabilities` 返回 `kb_enabled: true` 时显示） + 自适应主对话区 + 按需右侧抽屉。
- **确认卡与测试回归**：全部 8 类卡片统一为白底 `12px` 圆角轻卡片；严格保留 `[data-mode="desktop"]`、`data-desktop-confirm="1"` 等属性与 `preload.js` 注入契约，保证 `desktopCard.test.mjs` 与 `writeConfirmCard.test.mjs` 全绿。
- **未来多机器人演进**：前端已预留独立 `<BotRail />` 轨道与 `activeBotId = "default"` 状态边界，未来只需在后端增加 `bots` 表与 `sessions.bot_id` / `memories.bot_id` 可空外键并在 `<BotRail />` 渲染列表即可平滑升级，本版绝不提前实现任何多机器人后端或群聊逻辑。

---

## 3. 有序实施切片拆分（`win-1` 至 `win-10`）

各切片按依赖关系依次提交为独立可审查、可测试的 PR（或顺序叠栈）；所有切片均须保持 VM/Docker 现有路径回归全绿。

```text
win-1 (SQLite并发加固 & Windows路径)
  └── win-2 (零Docker解耦: LocalBlobStore + 纯任务体/进程内Runner + 静态托管)
        ├── win-3 (去登记 + 本地自动建设备 + 撤销/UPDATE重建 + tool_worker对接)
        │     └── win-6 (桌面壳核心: 单实例 + 本机标识/首启口令 + 后端/worker守护 + 启动等待窗)  [可与 win-4/win-5 并行]
        │           └── win-7 (托盘常驻 + 关闭最小化 + 系统通知 + 可选开机启动)
        └── win-4 (前端设计Token + 三栏含左侧空列 + 明亮主题改版)  [可与 win-3 并行]
              └── win-5 (确认卡/侧栏/设备重建/桌面设置页改造 & 前端单测回归)

win-5 + win-6 + win-7 汇合
  └── win-8 (确认卡 & tool_worker Windows 全链路回归 + TLA+ 核验)
        └── win-9 (PyInstaller四子命令共享运行时 + 内置 MinGit + NSIS per-user安装包)
              └── win-10 (electron-updater 无签名空闲静默安装验收)
```

---

### 切片 `win-1`：后端 SQLite 并发加固、Windows 路径适配与双模兼容

- **前置依赖**：无（从 `release` 拉出）
- **拟改动/新增文件**：
  - 改 `backend/app/core/config.py`（新增 `omni_data_dir`、`omni_audit_dir`、`omni_resource_dir`、`omni_delivery_dir` 配置项）
  - 改 `backend/app/core/db.py`（文件型 SQLite 保持默认 `NullPool`、`PRAGMA journal_mode=WAL`、`busy_timeout=15000`、`synchronous=NORMAL`、`journal_size_limit=67108864`、`timeout=30`、**显式不开启 `foreign_keys=ON`**；抽离统一 `begin_immediate(session)` 写事务入口——不挂载全局 `BEGIN IMMEDIATE`，必须在写入口首条读/写/flush 前调用，若检测到连接已处于非 `IMMEDIATE` 事务则**直接抛出显式异常，绝不隐式 `rollback()` 误丢已 `flush()` 写入或破坏 savepoint**，事务结束恢复 `raw.isolation_level = ""` 并以单测验证 savepoint 兼容；**扩展现有 `_sqlite_add_column_if_missing` 与 `init_db()` 补列清单**补齐 `messages.reasoning` 等缺列；新增 `run_with_sqlite_retry()` 与 `TRUNCATE -> PASSIVE` WAL checkpoint 辅助函数）
  - 改 `backend/app/api/chat.py`（在调用 `task_run.begin_turn` 之前、派发 `asyncio.to_thread(_run_workflow_sync)` 之前以及返回 `StreamingResponse` 之前显式结束外层会话事务，彻底避免跨线程读写事务嵌套死锁）
  - 改 `backend/app/services/resume.py` 及全部 56 处 `.with_for_update()` 对应写入口模块（`loop_round.py` 14、`schedule_confirm.py` 10、`desktop_work.py` 7、`local_action.py` 6、`task_run.py` 5、`event_inbox.py` 4、`memory.py` 3、`api/calendar.py` 2、`mail_entry.py` 2、`call_owner.py` 1、`resume.py` 1、`watchdog.py` 1——统一在写事务第一条语句前调用 `db.begin_immediate(db)`；保持 `sessions.py` `get_events` 等只读轮询走默认 `BEGIN DEFERRED`）
  - 改 `backend/app/services/delivery_bind.py`（移除硬编码 `"/tmp/omni-deliveries"`，按三级回退解析 `OMNI_DELIVERY_DIR` -> `Path(OMNI_DATA_DIR) / "deliveries"` -> `Path(tempfile.gettempdir()) / "omni-deliveries"`，并同步更新对应默认目录单测断言）
  - 改 `backend/app/agents/harness/audit.py`（审计日志落盘支持 `OMNI_AUDIT_DIR` / `OMNI_DATA_DIR`）
  - 改 `backend/app/agents/tools/registry.py`（`ensure_hermes_path()` 支持 `OMNI_RESOURCE_DIR` / `sys._MEIPASS`）
  - 改 `backend/app/core/health.py`（在 SQLite 与 Postgres 下均保留 `checks["postgres"] = "ok"` 兼容 `test_health.py:25-47`，补充 `checks["db"]`、`checks["db_dialect"]`；直接复用 `main.py:71-73` 既有的 `/health` `app` 字段）
  - 增 `backend/tests/test_sqlite_concurrency.py`
- **开源复用来源（明确区分借鉴与无法直拷原因）**：
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`server/runtime/store.ts`）——**设计模式借鉴** `WAL` + `synchronous=NORMAL` + `journal_size_limit=64MB` + `BEGIN IMMEDIATE` 与嵌套 `SAVEPOINT` 组合；因上游使用 Node `node:sqlite` + Zod JSON 单表模型而本仓使用 Python SQLAlchemy 2.0 关系模型，无法直接拷贝代码。
  - **FullDots**（`https://github.com/asasemahmed/FullDots`，**MIT**，`src/server/sqlite-runner.ts`）——**设计模式借鉴** `WAL` + `busy_timeout` + 写路径显式 `BEGIN IMMEDIATE`；因上游绑定 Node `node:sqlite` + RxJS CopilotKit 接口，无法直接拷贝。
  - **DS-Bot**（`https://github.com/Fei-Craft/DS-Bot`，**Apache-2.0**，`ds-bot/src/host/usage.js`）——**设计模式借鉴** `checkpointWal({ closing: true })` 关库先 `busy_timeout=0` + `TRUNCATE`、忙碌回退 `PASSIVE` 策略；因上游为 Node `node:sqlite` 无法直接拷贝。
- **验收标准**：
  1. 文件型 SQLite 启动后实测 `PRAGMA journal_mode == wal`、`PRAGMA busy_timeout == 15000`、`PRAGMA journal_size_limit == 67108864`、`NullPool` 生效；扩展后的 `init_db()` 能将缺少 `messages.reasoning` 的旧 SQLite 库自动补列。
  2. 8 线程并发交替触发 `chat`（含 `begin_turn` + `to_thread`）+ `resume` + `schedule_confirm` + `desktop_work` + `memory` 写操作，覆盖 `call_owner`/`mail_entry`/`calendar` `begin_nested()` savepoint，持续 200 次事务 **0 次 `database is locked` 失败、0 次死锁、事务结束正确恢复 `isolation_level`**；并单测断言在已开启非 `IMMEDIATE` 事务（隐式 `DEFERRED` 读或 `db.flush()` 后）再进入 `begin_immediate(db)` 时**抛出显式异常且绝不静默回滚**。
  3. 中文路径与含空格路径下的 SQLite 文件与审计目录均可正常初始化与写入。
  4. **双模覆盖**：`backend/tests/test_health.py` 与 **Postgres 路径**（验证 `begin_immediate` 在 Postgres 为严格 no-op、原 `.with_for_update()` 行锁与 FORCE RLS 单测）全量通过。
- **验证范围**：`pytest backend/tests -q`（同时覆盖 SQLite 文件库压测与 VM Postgres 回归）+ 新增缺列补齐与 savepoint 单测。

---

### 切片 `win-2`：后端零 Docker 解耦（`LocalBlobStore`、纯任务体与进程内执行器、Beat 定时映射与静态托管）

- **前置依赖**：`win-1`
- **拟改动/新增文件**：
  - 增 `backend/app/storage/local.py`（`LocalBlobStore`：目录穿越校验、`task-image/` 本地存取、`materialize` 只读契约 + `release_materialized` 严格 no-op + 可选 `materialize_copy()`）
  - 改 `backend/app/storage/factory.py`（按 `STORAGE_BACKEND=s3|local` 分发，延迟导入 `boto3`；保留 `test_blob_store.py` 现有 S3 断言不变）
  - 改 `backend/app/core/config.py`（新增 `storage_backend`、`local_blob_dir`、`kb_enabled`、`task_runner_mode`、`frontend_dist_dir`、`desktop_local_mode`）
  - 改 `backend/app/core/secrets_check.py`（仅在 `storage_backend == "s3"` 时校验 MinIO 默认凭据）
  - 增 `backend/app/tasks/job_body.py`、`backend/app/tasks/watchdog_body.py`、`backend/app/tasks/pulse_body.py`（抽离零 `celery` 依赖的纯业务任务体，消除顶层 `import celery` 崩溃）
  - 增 `backend/app/tasks/inproc_runner.py`（`ThreadPoolExecutor(max_workers=4)` 异步作业执行 + 替代 Celery `Request.on_accepted`/`on_failure` 钩子的线程级 `insert_delivery` / `bind_delivery` / `finally` `mark_exit` / `reset_delivery` + 进程内 Beat 调度器映射 `memory-schedule-pulse` 与 `watch-task-runs`（跳过 `recover-stale-document-ingests`）+ 定期 `PASSIVE` WAL checkpoint + 活跃任务计数与纯内存 60s TTL 单飞 `hold-for-update` 门控 + 优雅停机）
  - 改 `backend/app/services/resume.py`、`backend/app/services/delivery_bind.py`、`backend/app/services/loop_round.py` & `backend/app/tasks/{job,watchdog,pulse,ingestion}.py`（按 `TASK_RUNNER_MODE` 延迟导入 Celery 或交由 `InProcessTaskRunner`；修复 `delivery_bind.ensure_delivery()` 在 `inprocess` 模式下复用已绑定或签发 `request_id="inproc-..."` 合法 delivery）
  - 改 `backend/app/api/kb.py`、`backend/app/agents/tools/registry.py`、`backend/app/agents/workflow.py`（`KB_ENABLED=false` / `SANDBOX_ENABLED=false` 时在 `registry.model_rows()` 显式过滤 `"kb"` 与 `"sandbox"` 并屏蔽对应路由）
  - 增 `backend/app/api/capabilities.py`（`GET /api/capabilities` 与 `GET /api/desktop/runtime/busy`——**显式排除被动 `GET /api/sessions/{id}/events` 会话监听 SSE**，仅将活跃生成中的 `POST /api/chat` 流、在途进程内后台任务、本机工具/worker 执行及 `running`/`unknown` 计为硬阻塞，并与带时间戳的 `waiting_person`/`waiting_resource`/`open` 30 分钟等待上限区分——及 `POST /api/desktop/runtime/hold-for-update` / `POST /api/desktop/runtime/release-update-hold`）
  - 改 `backend/app/main.py`（改为 `lifespan` 管理启动顺序：在开放 HTTP 请求与启动 `InProcessTaskRunner`/看门狗**之前**，先调用 `publish_incarnation()` 再执行 `delivery_bind.reconcile_stale_deliveries(db, current_incarnation)` 批量将旧 `incarnation` 的 `exited_at IS NULL` 记录置为 `exited_at = now`；支持 `FRONTEND_DIST_DIR` 静态托管与 SPA Fallback；在 `DESKTOP_LOCAL_MODE=1` 下将 CORS `allow_origins` 严格收敛为当前 `http://127.0.0.1:<OMNI_PORT>`）
  - 增 `backend/tests/test_local_blob_store.py`、`backend/tests/test_inproc_runner.py`、`backend/tests/test_desktop_zero_docker_boot.py`
- **开源复用来源（明确区分借鉴与无法直拷原因）**：
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`server/static-files.ts`、`server/move-waits.ts`、`server/turn-watchdog.ts`）——**设计模式借鉴**（因上游服务端为 Node/TS `http.Server`，Python FastAPI 需按同模式重写）：`static-files.ts` 的 Windows 跨盘符路径穿越校验、Vite `/assets/` `immutable` vs `index.html` `no-cache` 缓存头与 `frame-ancestors 'none'`；`move-waits.ts` 的「排除被动监听流、仅真实活跃工作硬等待 + 审批停泊 30 分钟上限」；`turn-watchdog.ts` 的启动期进程生命周期清理原则（同时与 `win-10` 中 Electron 侧**最小改造移植**的 `electron/update-when-quiet.mjs` `hold`/`release` 协议成对对接）。
  - **FullDots**（`https://github.com/asasemahmed/FullDots`，**MIT**，`src/server/sqlite-runner.ts`、`src/server/turn-registry.ts`）——**设计模式借鉴**「活跃运行态只存进程内存 `active` Map 并在新进程启动时清理旧生命周期遗留记录，绝不因强杀永久卡死」原则；因上游依赖 RxJS/CopilotKit 无法直拷。
  - （注：`BlobStore` 协议与 `TaskRun`/`TaskDelivery` 状态机为 Omni-Butler 独有业务模型，无外部现成 Python 实现可直拷。）
- **验收标准**：
  1. 在**完全不启动 Docker、MinIO、Qdrant、Redis、Postgres**且未安装 `celery` 的环境下，注入桌面环境变量启动 `uvicorn app.main:app`，`/health` 与 `/health/ready` 均返回 `200`，且单测断言 `"celery" not in sys.modules`。
  2. 完成「登录 -> 创建会话 -> 发送文本与聊天图片 -> 触发工具调用（验证 `loop_round.py` `ensure_delivery()` 命中合法 delivery、不返回 `"stale"`，作业结束 `TaskDelivery.exited_at` 正确回写） -> 接收回复 -> 重启后聊天图片仍可读取」完整链路。
  3. **看门狗不误杀活跃任务 & 强杀崩溃启动清理单测（M4）**：(a) 在 `InProcessTaskRunner` 工作线程正在执行活跃作业期间运行 `watchdog_body.run_sweep()`，断言该作业不会被中止、抢占或误标 `TaskDelivery.exited_at`；(b) 模拟强杀断电遗留 `exited_at IS NULL` 且 `worker_incarnation` 为旧值的 `TaskDelivery` 行，在服务重启执行 `publish_incarnation()` -> `reconcile_stale_deliveries()`（早于请求与看门狗启动）后，断言旧记录已落库 `exited_at = now` 且 `call_owner.py:257` / `watchdog` 首轮即准确接管或失败收尾。
  4. `/api/chat` 触发后台 `run_job` 期间不阻塞并发的 `/health` 与 `/api/sessions` 请求；进程内调度器按周期触发 `memory-schedule-pulse` 与 `watch-task-runs`（`KB_ENABLED=false` 时不触发 `recover-stale-document-ingests`），停机时无残余线程；`hold-for-update` 60s 自动过期且不落盘。
  5. `FRONTEND_DIST_DIR` 指向构建好的 `frontend/dist` 时，访问 `http://127.0.0.1:<port>/` 与任意前端子路由可加载 SPA，Windows 跨盘符/目录穿越请求被拒绝，`/assets/*` 与 `index.html` 缓存头符合预期。
  6. VM Docker Compose 默认配置与 `test_blob_store.py` 等既有单测无回归。
- **验证范围**：新增零 Docker 启动集成测试 + `LocalBlobStore` 路径穿越/不误删单测 + `InProcessTaskRunner` 并发、delivery 生命周期、看门狗防误杀与优雅停机单测 + 全量 `pytest`。

---

### 切片 `win-3`：去掉登录后设备登记、本地自动建设备/多账号改绑、6 端点无 Cookie 鉴权与 `tool_worker` 对接

- **前置依赖**：`win-2`
- **拟改动/新增文件**：
  - 改 `backend/app/core/config.py`（新增 `omni_local_desktop_token`、`omni_local_device_label`、`omni_desktop_instance_id`）
  - 改 `backend/app/models/models.py` & `backend/app/core/db.py`（扩展现有 `_sqlite_add_column_if_missing` 与 `_postgres_add_column_if_missing` 补列 `desktop_devices.origin`）
  - 改 `backend/app/services/desktop_devices.py`（新增 `ensure_or_rebind_local_auto_device(db, user_id)`：按 `token_hash` 单事务处理——无行则 `INSERT`、活跃但归属旧账号则原子改绑 `user_id` 并取消旧账号残留 `queued`/`claimed` 工单、已撤销则保持撤销不自动复活；新增 `recreate_local_device(db, user_id)`：单事务 `UPDATE SET revoked_at=NULL, user_id=..., label=..., origin='local_auto'`；新增 `get_local_device_status(db)` 返回 `active | revoked | not_enrolled`）
  - 改 `backend/app/api/desktop.py` & `backend/app/api/auth.py`：
    - `DESKTOP_LOCAL_MODE=1` 下**关闭 `POST /api/desktop/devices`（返回 `404`）**，禁止浏览器获取明文 Token；
    - 仅在 `POST /api/auth/login` 成功后调用 `ensure_or_rebind_local_auto_device(db, user.id)`（并清除首次随机初始密码的 `bootstrap_password_pending` 标记）；
    - **6 端点统一鉴权依赖 `_resolve_desktop_caller`（M1）**：覆盖 `POST /api/desktop/propose`、`commit`、`finish`、`work/claim`、`work/reconcile`、`work/finish`——仅当 `DESKTOP_LOCAL_MODE=1` 时允许凭有效 `PackageProof`（`X-Omni-Package`）放行而不再强制 `omni_session` Cookie（若同时携带 Cookie 则校验同用户，并严格校验 `proof.user_id == target.user_id`）；`DESKTOP_LOCAL_MODE=0`（VM/网页）保持原 `Depends(get_current_user)` + `PackageProof` 双重校验不变；
    - 新增 `GET /api/desktop/local/binding`（明确区分状态码：首次登录前携带有效本机密钥但尚无绑定记录时返回 `409 detail="not_enrolled"`，已撤销或头缺失/无效时返回 `403`；而上述 6 个工作端点在缺头/无效/未绑定/已撤销时始终返回 `403`）、`GET /api/desktop/local/status`（供设置页顶部状态条判断本机设备状态）与 `POST /api/desktop/devices/local/recreate`（强制校验登录态 + Electron 主进程 30s 时效 HMAC 请求头 `X-Omni-Desktop-Signature` + `X-Omni-Desktop-Action: recreate`）。
  - 改 `desktop/tool_worker.py` & `desktop/result_outbox.py`（支持无 `DESKTOP_COOKIE` 启动、动态获取/刷新 `device_id`、区分 `409 not_enrolled` 2s 重试与 `403 revoked` 进入 `paused_revoked` 存活态不再 `SystemExit(0)`、支持 stdin `{"cmd": "resume"}` 与 `{"cmd": "rebind"}` 指令、修复 `result_outbox.py` 冻结路径解析）
  - 增 `backend/tests/test_local_auto_device.py`
- **开源复用来源**：
  - **Eigent**（`https://github.com/eigent-ai/eigent`，**Apache-2.0**，`electron/main/desktopIdentity.ts`）——本切片先在后端侧约定其注入的 `OMNI_DESKTOP_INSTANCE_ID` 与本地设备密钥边界；主进程生成文件落地在 `win-6`。
- **验收标准**：
  1. **6 端点双模鉴权矩阵通过（M1）**：`DESKTOP_LOCAL_MODE=1` 下 `propose`/`commit`/`finish`/`work/claim`/`work/reconcile`/`work/finish` 无 Cookie + 有效 `X-Omni-Package` 均正常放行，无/撤销 `X-Omni-Package` 均返 `403`；`DESKTOP_LOCAL_MODE=0` 下无 Cookie + 有效 `X-Omni-Package` 仍全部返 `401`。
  2. **多账号同机切换通过（M2）**：账号 A 登录后自动建 1 条 `local_auto` 设备记录；登出切换账号 B 登录后，同一行记录原子改绑 `user_id = B`（0 次 `IntegrityError`、0 次 `403`），账号 A 残留工单被取消，账号 B 可立即正常使用本机工具。
  3. `DESKTOP_LOCAL_MODE=1` 下调用旧 `POST /api/desktop/devices` 恒返回 `404`；首次登录前尚无本机设备绑定时，`tool_worker` 调 `GET /api/desktop/local/binding` 收到 `409 not_enrolled` 静默重试不崩溃，同时 6 个工作端点在缺头/无效/未绑定时均继续返回 `403`。
  4. 点击「撤销」后，`tool_worker` 收到 `403 revoked` 进入 `paused_revoked` 存活态停止执行；**重启软件或切换账号后仍保持已撤销状态**；点击「重新建立本机设备」（经 Electron IPC + HMAC）后单事务 `UPDATE` 复活原行，`tool_worker` 收到 stdin `resume` 立即恢复；浏览器直接 `fetch("/api/desktop/devices/local/recreate")` 被 `403` 拒绝。
  5. 外部或本机浏览器请求本地工具提议/提交/领取一律返回 `403`（`WebStillDenied`）。
- **验证范围**：`test_local_auto_device.py`（含 6 端点双模矩阵、首启自建、多账号改绑、409/403 分离、撤销持久化、UPDATE 重建、HMAC 校验、网页拒访）+ `backend/tests/test_desktop_surface.py` + `desktop` 既有 Python 单测。

---

### 切片 `win-4`：前端设计 Token 体系、三栏骨架（含最左侧空机器人列）与明亮主题改版

- **前置依赖**：`win-2`（依赖 `/api/capabilities` 控制知识库入口显隐；可与 `win-3` 并行）
- **拟改动/新增文件**：
  - 增 `frontend/src/styles/tokens.css`（完整 `--ob-*` 语义变量、滚动条标准属性 + WebKit 回退）
  - 改 `frontend/src/styles.css`（按 [`windows-desktop-design.md`](./windows-desktop-design.md) 全面重构为明亮风格：极浅灰白底 `#FCFCFC`、助手浅灰圆角块 `#EEEEEE`、用户右侧深黑圆角块 `#070707`/`#FCFCFC`、底部长圆角输入条、蓝色仅限发送等小控件、`content-visibility` 历史优化、显式过渡与 `prefers-reduced-motion`）
  - 增 `frontend/src/components/BotRail.tsx`（最左侧 `56px` 独立空机器人列占位组件，`aria-label="机器人"`）
  - 改 `frontend/src/App.tsx`（重构为 `<BotRail />` + `<SessionSidebar />` + `<main>` + 按需右侧抽屉；加载 `/api/capabilities`）
  - 改 `frontend/src/components/SessionSidebar.tsx`、`frontend/src/components/ChatWindow.tsx`、`frontend/src/components/Markdown.tsx`、`frontend/src/components/MessageActions.tsx`、`frontend/src/components/LoginPage.tsx`
  - 改 `frontend/src/store/useStore.ts`、`frontend/src/api/client.ts`（增加 `capabilities` 与预留 `activeBotId = "default"`；完整保留 `sessionChats`、`previewUrls` 与 `releasePreviewUrls` 契约且绝不新增 `enrollDevice` 导出）
- **开源复用来源**：
  - **DS-Bot**（`https://github.com/Fei-Craft/DS-Bot`，**Apache-2.0**，`ds-bot/src/shared/theme-palette.js`、`ds-bot/src/client/styles.js`、`docs/design/ui-standard.md`、`app/src/fonts.css`）——最小改造移植 DeepSeek 明亮 8 色派生体系、不下载 Webfont 的本地系统字体栈（Windows 含 `Microsoft YaHei UI`）、气泡/长圆角输入条尺寸及 `nth-last-child(-n+12)` `content-visibility` 规则（不引入群聊与活头像）。
  - 在线规范参考（非源码拷贝）：`google-gemini/demolab/skills/gemini-frontend-design`、`google-labs-code/design.md`、`GoogleChrome/modern-web-guidance`。
- **验收标准**：
  1. 视觉核验：极浅灰白底色 `#FCFCFC`、极淡分割线、助手浅灰圆角块、用户右侧深色圆角块、长圆角输入条、蓝色仅出现在发送键等小控件；无深色玻璃效果、无群聊入口；**桌面版与虚拟机网页版共用同一套明亮前端样式**（不维护第二套旧主题）。
  2. 最左侧可见 `56px` 独立空机器人列（无假头像/禁用占位），会话列表栏完整保留。
  3. 桌面模式下（`kb_enabled: false`）知识库入口自动隐藏；网页模式下（`kb_enabled: true`）知识库与全部既有功能完整保留。
  4. `npm run build`（Vite + TypeScript 严格检查）零错误通过；`composerLifecycle.test.mjs` 与全部 `frontend/tests/*.test.mjs` 通过；所有文本/控件色对满足 WCAG AA。
- **验证范围**：`frontend` TypeScript 编译 + Vite 打包 + 现有 `frontend/tests/*.test.mjs` + 桌面/网页双模式截图人工核验。

---

### 切片 `win-5`：前端确认卡、侧栏面板、设备重建与桌面设置页改造

- **前置依赖**：`win-3`、`win-4`
- **拟改动/新增文件**：
  - 改 `frontend/src/components/ScheduleCard.tsx`、`MailSendCard.tsx`、`ErrandCard.tsx`、`FollowupCard.tsx`、`MeetingBriefCard.tsx`、`AcknowledgeCard.tsx`、`UpcomingEvents.tsx`（统一为浅色白底 `12px` 圆角确认卡，**严格保留现有单测锁定的中文文案、class 与 props 签名**，如 `ScheduleCard` 的「待确认删除」「确认删除」「先不删」与 `schedule-form`/`schedule-meta`/`schedule-meet`，`MailSendCard` 的「已发送」「结果未知，未再次发送。」等）
  - 改 `frontend/src/components/MemoryPanel.tsx`、`ArtifactsPanel.tsx`、`ChartArtifact.tsx`、`DocumentArtifact.tsx`、`KnowledgeBasePanel.tsx`、`AuditPanel.tsx`、`ChangePasswordPanel.tsx`、`UserAdminPanel.tsx`（统一浅色抽屉、图表配色与原生 `<dialog>` 模态框）
  - 改 `frontend/src/components/DevicesPanel.tsx`（因 `desktop_devices.list_devices()` 过滤已撤销行，在弹窗顶部表格上方增设常驻「本机设备状态」条：读取 `GET /api/desktop/local/status` / `window.omniDesktop`，撤销后即便列表为空仍清晰显示「本机设备已撤销，本地工具已停用」与「重新建立本机设备」按钮，经 Electron IPC `desktop-recreate` 触发）
  - 增 `frontend/src/components/DesktopSettingsPanel.tsx`（开机启动默认关、系统通知开关、LLM Base URL 与 API Key 表单、当前版本与更新状态、主动「立即重启并更新」覆盖入口、本机设备状态快捷入口、打开日志目录；仅桌面环境可见）
  - 改 `frontend/src/components/ChatWindow.tsx`（精调 `[data-mode="desktop"]` 本地工具确认卡样式，严格保留全部 `data-*` 属性及 `<ErrandCard>`/`<FollowupCard>` 挂载点，绝不将 `scheduleCard.content`/`arguments` 写入 DOM）
- **开源复用来源**：
  - **DS-Bot**（`https://github.com/Fei-Craft/DS-Bot`，**Apache-2.0**，`docs/design/ui-standard.md` 卡片/对话框圆角与层级规范）——对齐统一轻卡片与原生对话框体验；不搬运其多 Bot 设置项。
- **验收标准**：
  1. 8 类确认卡与信息卡视觉统一，无「卡片套卡片」嵌套，按钮主次层级清晰。
  2. `frontend/tests/*.test.mjs`（含 `desktopCard.test.mjs`、`writeConfirmCard.test.mjs`、`scheduleCard.test.mjs`、`errandCard.test.mjs`、`followupCard.test.mjs`、`mailSendCard.test.mjs`、`composerLifecycle.test.mjs`）与 `backend/tests/test_desktop_surface.py` 100% 通过。
  3. 撤销本机设备导致设备列表为空时，`DevicesPanel.tsx` 顶部状态条仍稳定展示「重新建立本机设备」按钮并可一键恢复。
  4. 桌面设置页中开机启动默认关闭、系统通知开关与 LLM 配置可持久化；网页版不展示桌面专属设置页。
- **验证范围**：`node --test frontend/tests/*.test.mjs` + `npm run build` + `pytest backend/tests/test_desktop_surface.py` + 全卡片交互验收。

---

### 切片 `win-6`：桌面壳核心（单实例、本机标识、首启口令与密码找回、后端与 `tool_worker` 拉起与守护、启动等待窗）

- **前置依赖**：`win-3`（与 `win-4`/`win-5` 解耦，可并行开发；全量联调汇合在 `win-8`）
- **拟改动/新增文件**：
  - 重构 `desktop/main.js`（拆分为清晰主入口，彻底删除旧 `enrollOnce`/`enrollIfNeeded` 与硬编码 `5173`/`8001`；同时**保持或同步更新 `writeConfirmCard.test.mjs` 对主进程确认路径的源码契约**：保留 `ipcMain.handle("desktop-confirm", ...)`、`confirmViaWorker(parsed)`、`desktop.tool_worker`、向 worker `stdin.write` 且绝不在 `desktop/main.js` 中使用 `os.kill` 或 `taskkill /t` 杀 worker）
  - 增 `desktop/src/main/desktopIdentity.js`（原子生成/读取 `desktop-instance-id`、`local-device-secret`、`runtime-secrets.json` 含首次 20 位高熵随机 `ADMIN_PASSWORD` 与 LLM 配置项；启动检测并消费 `%APPDATA%\Omni-Butler\reset-admin-password.flag` 执行本机密码轮换）
  - 增 `desktop/src/main/singleInstance.js`（单实例锁、`second-instance` 唤醒与更新前幂等 `releaseSingleInstanceLock`）
  - 增 `desktop/src/main/backendSupervisor.js`（动态 `127.0.0.1` 端口分配、拉起 `omni-runtime.exe backend` 或开发态 `python -m uvicorn`、复用既有 `/health` `app` 字段校验、`1s/2s/4s` 退避重启 + 60s 稳定清零 + 3 次连续失败报错、日志滚动脱敏、仅在 `stopAllForQuit()` 时用 `taskkill /pid /f /t`）
  - 增 `desktop/src/main/workerSupervisor.js`（拉起/守护 `tool_worker`、注入内置 `HERMES_GIT_BASH_PATH`、跟随后端启停、`409 not_enrolled` 等待与 `403 revoked` 暂停、通过 stdin `resume`/`rebind` 唤醒、**重启仅用 `stopWorkerForRestart` 不带 `/t`**、确认卡 IPC 与 `desktop-recreate` HMAC 转发）
  - 增 `desktop/src/main/startWindow.js`、`desktop/src/start/start.html`、`desktop/src/start/start.css`、`desktop/src/start/preload.js`（启动等待窗、慢启动继续等待、失败日志与重试、首次随机管理员初始口令及本机重置口令一次性交接与复制按钮）
  - 改 `desktop/preload.js`（保留 `[data-mode="desktop"]` 确认按钮注入及安全 `contextBridge` 判定以兼容 `vm` 测试桩，新增最小 `window.omniDesktop` 只读桥接与 `desktop-recreate` IPC，**严禁暴露本地 Token 或口令文件**）
  - 增 `desktop/THIRD_PARTY_NOTICES.md`
  - 增 `desktop/tests/supervisor.test.mjs`、`desktop/tests/identity.test.mjs`
- **开源复用来源**：
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`electron/single-instance.mjs`、`electron/server-supervisor.mjs`）——**最小改造移植**单实例激活与更新前幂等解锁、以及 60 秒稳定期清零退避与 `pause()`/`resume()`。
  - **Eigent**（`https://github.com/eigent-ai/eigent`，**Apache-2.0**，`electron/main/desktopIdentity.ts`）——**最小改造移植**至 `desktopIdentity.js`。
  - **OpenSuperBot**（`https://github.com/wolfqing/OpenSuperBot`，**MIT**，`desktop/src/supervisor.ts`）——**局部移植**崩溃退避窗口与 `StringDecoder` UTF-8 行缓存至 `backendSupervisor.js`（Node `fork/postMessage` 逻辑改为 Python `spawn`）。
  - **Goose**（`https://github.com/aaif-goose/goose`，**Apache-2.0**，`ui/desktop/src/gooseServe.ts`）——**设计模式借鉴**（原仓为 Rust 后端 + Electron Forge）随机回环端口、`windowsHide: true` 与退出期 `taskkill /pid /f /t`。
  - **FullDots**（`https://github.com/asasemahmed/FullDots`，**MIT**，`desktop/index.html`、`desktop/src/renderer.ts`）——**最小改造移植**启动等待页与失败操作页。
  - **DS-Bot**（`https://github.com/Fei-Craft/DS-Bot`，**Apache-2.0**，`app/src/start-window.mjs`）——**最小改造移植**无闪白 `painted` 后显窗与主窗交接。
  - **nanoMuse**（`https://github.com/nano-muse/nanoMuse`，**GPL-3.0**，`harness/desktop/src/host-start.ts`）——**因 GPL-3.0 Copyleft 严禁复制源码**；仅独立实现「慢启动不强杀活进程 + 允许继续等待 + 尾部日志 Token 打码」理念。
- **验收标准**：
  1. 双击启动先展示明亮启动等待窗；首次干净数据库时一次性展示高熵随机初始管理员口令（支持复制，首次登录成功后清除）；丢失口令时放置 `reset-admin-password.flag` 重启或运行 `omni-runtime.exe reset-admin-password` 可正常重置并登录；后端就绪后无缝切换至主窗口（加载 `http://127.0.0.1:<port>/`）。
  2. 重复打开软件不启第二个实例，而是激活并聚焦已有窗口。
  3. 人为 kill 本地 Python 后端进程：监督器按 `1s/2s/4s` 自动拉起，页面自动恢复可用；人为制造连续 3 次启动失败：停止死循环并展示清晰错误与「重试 / 打开日志」入口。
  4. 模拟慢启动（后端延迟 50s 就绪）：等待窗提示继续等待且不强杀后端，就绪后正常进入主界面。
  5. `writeConfirmCard.test.mjs`、`desktopCard.test.mjs` 与 `test_desktop_surface.py` 全量通过。
- **验证范围**：`desktop/tests/supervisor.test.mjs`（假时钟单测退避、60s 清零、连续失败熔断）、`desktop/tests/identity.test.mjs`（含首次口令与 flag 重置）+ `node --test frontend/tests/*.test.mjs` + 真实 Electron 冒烟测试。

---

### 切片 `win-7`：托盘常驻、关闭最小化、托盘到点提醒与密码重置、可开关系统通知与可选开机启动

- **前置依赖**：`win-6`
- **拟改动/新增文件**：
  - 增 `desktop/src/main/trayManager.js`、`desktop/resources/tray/icon.ico`（右键菜单含「打开」「检查更新」「重置本机管理员密码」「退出」）
  - 增 `desktop/src/main/settingsStore.js`（`.tmp -> rename` 原子读写 `settings.json`）
  - 增 `desktop/src/main/loginItem.js`（Windows 可选开机启动 + 写后回读校验 + 失败回滚）
  - 增 `desktop/src/main/notifications.js`（可开关 Windows 系统通知 + `setAppUserModelId` + 聚焦抑制/TTL/点击唤起 + Windows `ToastEnabled` 探测）
  - 改 `desktop/main.js` & `desktop/preload.js`（绑定关闭隐藏至托盘且保持隐藏窗口/事件桥存活、`--background` 静默启动、`session-end` 真退出、托盘密码重置二次确认与结果复制窗、桌面设置 IPC）
  - 增 `desktop/tests/loginItem.test.mjs`、`desktop/tests/trayLifecycle.test.mjs`、`desktop/tests/notifications.test.mjs`
- **开源复用来源**：
  - **LobsterAI**（`https://github.com/netease-youdao/LobsterAI`，**MIT**，`src/main/trayManager.ts`）——**最小改造移植**托盘创建、打包/开发图标路径解析与菜单更新。
  - **DS-Bot**（`https://github.com/Fei-Craft/DS-Bot`，**Apache-2.0**，`app/src/shell.mjs`、`app/src/notifications.mjs`）——**最小改造移植**关窗隐藏、Windows `session-end` 真退出与 `createNotifications`（聚焦抑制、TTL 清理、点击单次唤起）。
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`electron/desktop-notifications.mjs`）——**最小改造移植** Windows 注册表 `ToastEnabled` 探测与 HRESULT 拒发识别。
  - **Hermes**（`https://github.com/NousResearch/hermes-agent`，**MIT**，`apps/desktop/electron/minimize-to-tray.ts`）——**设计模式借鉴** Windows `blur()` + `setSkipTaskbar(true)` / 恢复 `show()` + `focus()` 与 `.tmp -> rename` 原子配置落盘。
  - **Nod**（`https://github.com/n8n-io/nod`，**Apache-2.0**，`desktop/main/login-item.mjs` & `desktop/main/main.mjs`）——**最小改造移植** Windows `setLoginItemSettings({ openAtLogin, args: ['--background'] })` + `executableWillLaunchAtLogin` 核对回滚。（明确**不复用** Rowboat `login_item.ts` 的 Squirrel stub，因本仓为 NSIS。）
- **验收标准**：
  1. 点击窗口右上角关闭 `×`：窗口隐藏到系统托盘，任务栏图标消失；Python 后端与进程内任务、工具工人继续正常响应。
  2. **托盘态到点提醒验收（M5）**：窗口缩小到托盘后，模拟或等待 `memory-schedule-pulse`（每周日程提醒）与 `watch-task-runs`（进展通知）到点触发——后端准时写入提醒消息/确认卡并推送事件，弹出 Windows 系统通知（关闭通知开关时不弹窗但记录仍落库），点击通知后恢复并聚焦主窗口直接定位到该提醒。
  3. 托盘菜单点击「重置本机管理员密码」经原生二次确认后，成功轮换 `admin` 口令并弹出可复制的新密码。
  4. 单击托盘图标或右键「打开」：主窗口立刻恢复并获得键盘焦点；仅点击托盘右键「退出」时停止 `tool_worker` 与后端（任务管理器 0 残留子进程）。
  5. 开机启动默认关闭；在设置中开启后，Windows 启动项正确写入 `--background`，关闭后清除；静默启动时直接进托盘不弹窗。
- **验证范围**：`loginItem.test.mjs`、`trayLifecycle.test.mjs`、`notifications.test.mjs` + Windows 实机托盘/到点提醒/注销/重启验收。

---

### 切片 `win-8`：确认卡与常驻 Python `tool_worker` Windows（含内置 MinGit）全链路回归及形式化不变式核验

- **前置依赖**：`win-5`、`win-6`、`win-7`
- **拟改动/新增文件**：
  - 核查并微调 `desktop/tool_worker.py`、`desktop/path_guard.py`、`desktop/file_state_disk.py` 与 `packages/hermes_basic_tools/vendor/terminal_backends/process_registry.py`（持久化非 PTY 后台任务直接复用已 vendor 的 `windows_detach_flags()` 含 `CREATE_BREAKAWAY_FROM_JOB`，确保 Windows 盘符路径、反斜杠、中文目录名、`HERMES_GIT_BASH_PATH` 内置 MinGit 优先 + 系统 Git Bash 回退及 `adopt_processes()` -> `recover_from_checkpoint()` 正常）
  - 增 `backend/tests/test_desktop_e2e_local_mode.py`（模拟本地模式 + `tool_worker` 真实读写/patch/terminal/process_manage 确认卡全链路、异常重启恢复 `result_outbox`）
  - 核验 `verification/desktop/Desktop.tla`（显式注释本地模式下 `WebEnroll` 被 404 关闭且浏览器既无 `PackageProof` 也无 HMAC）与 `verification/desktop/ProcessLifecycle.tla`（重跑 TLC 模型检验）
- **开源复用来源**：直接复用本仓库已 vendor 的 `packages/hermes_basic_tools`（源自 `NousResearch/hermes-agent@b8fc393`，MIT，含 `_subprocess_compat.py:192-217` `windows_detach_flags()`、`vendor/pm/shell.py` `HERMES_GIT_BASH_PATH` 解析与 `local.py` MinGit `usr/bin/bash.exe` 支持）与既有 `desktop/tool_worker.py`，无需重写工具内核。
- **验收标准**：
  1. 桌面端全流程实测通过：`read_file`/`search` 只读工具自动领取并回报；`write_file`、`patch`、`terminal`、`process_manage` 四类危险操作弹出统一浅色确认卡，点击确认后成功执行并续跑同一 `TaskRun`（`ContinueSameJob`），重复点击不会二次执行（`SameActionOnce`）。
  2. **Git Bash 双环境验收（H1）**：在**未安装 Git 的 Windows 机器**（走内置 `resources/mingit`）与**已安装 Git for Windows 的机器**（校验优先用内置 `bash.exe`，且模拟删除内置目录时能自动回退系统 Git Bash）上，终端与文件工具均全部通过。
  3. 强杀 `tool_worker` 进程（触发 `stopWorkerForRestart` 无 `/t`）：监督器自动重启，`result_outbox` 对账（`reconcile`）不丢结果、不重复执行；后台非 PTY 子进程存活、持续记录输出并被新 worker 接管（`ProcessLifecycle.tla` 不变式成立）。
  4. 撤销设备后上述所有本地工具调用立即被拒绝；网页浏览器打开 `http://127.0.0.1:<port>/` 同样无法触发本机工具或 `recreate`（`WebStillDenied` 成立）。
- **验证范围**：`test_desktop_e2e_local_mode.py` + `frontend/tests/*.test.mjs` + `backend/tests/test_desktop_surface.py` + TLC 重跑 `Desktop.tla` / `ProcessLifecycle.tla` + Windows 无 Git / 有 Git 双机验收。

---

### 切片 `win-9`：Windows Python 3.11 运行时 + 内置 MinGit 打包链与 `electron-builder` NSIS（`perMachine: false`）安装包构建

- **前置依赖**：`win-8`
- **拟改动/新增文件**：
  - 增 `backend/requirements-desktop.txt`（经实查核验的精简桌面依赖：`fastapi`、`uvicorn[standard]`、`python-multipart`、`pydantic`、`pydantic-settings`、`sqlalchemy`、`bcrypt`、`itsdangerous`、`cryptography`、`PyYAML`、`httpx`、`openai`、`langgraph`、`python-docx`、`openpyxl`、`pypdf`、`pymupdf`；剔除 `celery`/`redis`/`boto3`/`qdrant-client`/`psycopg`/`ragas`/`datasets`/`langchain-openai`/`docker`/`pytest`）
  - 增 `desktop/runtime_entry.py`（`omni-runtime.exe backend | tool-worker | py -c ... | reset-admin-password` 四子命令统一入口）
  - 改 `packages/hermes_basic_tools/vendor/tools/file_operations.py`（冻结态 `getattr(sys, "frozen", False)` 时，令 `_python_interpreter_cmd()` 返回带 `py` 子命令的 shell 命令串 `f'"{sys.executable}" py'`，使 `:767` 的 `f"{py} -c ..."` 路由至 `omni-runtime.exe py -c ...`）
  - 增 `desktop/scripts/setup-mingit.mjs`（固定版本 MinGit x64 ZIP 下载 + SHA256 校验 + 离线/镜像覆盖 + 裁剪 `doc/man/vim/perl5/git-gui` + `dev/shm` 目录创建 + `bash.exe` 自检，输出至 `desktop/resources/mingit/`）
  - 增 `desktop/pyinstaller/omni_runtime.spec` & `desktop/scripts/build-python-runtime.py`（基于 **Python 3.11** 构建 `onedir` 共享运行时）
  - 增 `desktop/electron-builder.yml`（NSIS `perMachine: false`, `oneClick: false`, `allowElevation: false`, `packElevateHelper: false`，**显式省略 `publisherName`**，`extraResources` 映射 `frontend/`、`runtime/`、`mingit/`、`tray/`）
  - 改 `desktop/package.json`（引入 `electron-builder` 与构建脚本 `setup:mingit`、`build:python`、`build:frontend`、`dist:win`）
  - 增 `.github/workflows/desktop-windows-build.yml`（Windows runner + Python 3.11 自动化打包产出 `.exe` 与 `latest.yml`，仅在实施阶段创建）
- **开源复用来源**：
  - **LobsterAI**（`https://github.com/netease-youdao/LobsterAI`，**MIT**，`scripts/setup-mingit.js`）——**最小改造移植** `resources/mingit` 准备、裁剪、离线/镜像环境变量与 `bash.exe` 探测脚本。
  - **Eigent**（`https://github.com/eigent-ai/eigent`，**Apache-2.0**，`scripts/preinstall-deps.js`）——**最小改造移植** `installMinGit()` 的官方 MinGit 固定版本 + 硬编码 SHA256 校验 + 版本标记逻辑（不采用其 `uv` 零散 venv 打包）。
  - **Goose**（`https://github.com/aaif-goose/goose`，**Apache-2.0**，`ui/desktop/electron-builder.nsis.yml`）——**配置最小改造移植** per-user NSIS 参数与安装器/ZIP 通道标记。
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`electron-builder.yml`）——**参考配置** GitHub Releases `publish` 与无签名省略 `publisherName` 写法。
  - **OpenCode**（`https://github.com/anomalyco/opencode`，**MIT**）——原 Electron 构建配置已删，不直接复用。
- **验收标准**：
  1. 在**未安装 Python、未安装 Git、未安装 Docker、普通非管理员 Windows 账户**且用户名为中文的 Windows 10/11 干净测试机，以及**已安装 Git for Windows 的 Windows 10/11 测试机**上，双击 `Omni-Butler-<version>-win-x64-setup.exe` 均**不触发 UAC 提权弹窗**，成功安装至 `%LOCALAPPDATA%\Programs\Omni-Butler\`。
  2. 记录实际安装包体积与二次冷启动时间并与预估值（*预估安装包 ~95–130 MB 含 MinGit、二次冷启动目标 `<= 5 秒`；均以 `win-9` 打包实测为准*）对照归档。
  3. 完整跑通：启动等待窗 -> 使用随机初始口令登录 -> 桌面设置填 LLM Key -> 聊天（含发图） -> 日程/本机写文件（含 `file_operations.py` 冻结态 `py -c`）与终端命令（验证内置 MinGit `bash.exe`）确认卡 -> 缩小托盘 -> 到点提醒通知 -> 单实例唤醒 -> 托盘退出 -> 卸载后 `%APPDATA%\Omni-Butler` 数据完整保留。
- **验证范围**：Windows 干净虚拟机（无 Python / 无 Git / 无 Docker / 普通用户权限 / 中文路径）与已装 Git 机器双环境端到端安装与冒烟验收。

---

### 切片 `win-10`：`electron-updater` 无签名空闲静默自动更新（`update-when-quiet`）与发布校验

- **前置依赖**：`win-9`
- **拟改动/新增文件**：
  - 改 `desktop/package.json`（引入 `electron-updater`）
  - 增 `desktop/src/main/autoUpdater.js`（GitHub Releases 默认源 + `OMNI_UPDATE_FEED_URL` 可配置源、`.installer-channel` 门控、定时 + 电源唤醒静默检查与下载、`powerSaveBlocker` 防休眠中断、SHA512 校验、状态推送前端桌面设置页）
  - 增 `desktop/src/main/updateWhenQuiet.js`（空闲状态机：后端 `/api/desktop/runtime/busy` 区分硬阻塞与 `waiting_person`/`waiting_resource`/`open` 30 分钟等待上限 + `tool_worker` 空闲 + 窗体隐藏 >= 2 分钟 / 锁屏 / 系统空闲 >= 10 分钟 + 内存单飞 60s TTL `hold-for-update` 锁门 + 同版本最多 3 次重试 + `releaseSingleInstanceLock` + `stopAllForQuit()` + `quitAndInstall(true, true)` 静默安装重启 + `reopenedOutOfSight()` 托盘静默重开；保留系统策略拦阻时退回交互安装器的受控兜底分支）
  - 改 `desktop/main.js` & `desktop/src/main/trayManager.js`（接入「检查更新」菜单项、主动「立即重启并更新」覆盖入口与安装前 `stopAllForQuit()` 回调）
  - 增 `desktop/tests/updateWhenQuiet.test.mjs`
- **开源复用来源**：
  - **OpenMausBot**（`https://github.com/milind-soni/OpenMausBot`，**Apache-2.0**，`electron/updater.mjs`、`electron/update-when-quiet.mjs`、`electron/single-instance.mjs`、`server/move-waits.ts`）——**最小改造移植**无签名省略 `publisherName` 保持 per-user NSIS 静默 `/S` 安装、`powerSaveBlocker`、单版本 3 次重试、内存 `hold()`/`release()`、更新前释放单实例锁；**设计模式借鉴** `move-waits.ts` 的 `WAIT_CEILING_MS = 30min` 等待上限。
  - **Goose**（`https://github.com/aaif-goose/goose`，**Apache-2.0**，`ui/desktop/src/utils/autoUpdater.ts`）——**最小改造移植** `electron-updater` GitHub feed 配置与安装器/ZIP 通道隔离。
- **验收标准**：
  1. **无签名每用户静默安装实测（M7）**：CI 断言生成的 `resources/app-update.yml` 不含 `publisherName`；搭建本地 Generic HTTP Feed 指向 mock `latest.yml` + vNext 未签名 per-user NSIS 安装包，在普通非管理员 Windows 10/11 测试机实测旧版后台检查、下载、SHA512 校验并在空闲时执行 `quitAndInstall(true, true)`（NSIS `/S`）完成静默升级并自动重启至 vNext，历史 SQLite 会话、记忆与本机设备记录完整保留。（若特定环境受系统策略/SmartScreen 阻断，验证并记录兜底交互安装器分支生效。）
  2. **忙碌阻断、被动 SSE 豁免与 `waiting_person` 上限测试（M6）**：
     - **被动会话监听 SSE 不阻断更新**：主窗口已加载会话并缩至托盘（`sessionWatch.ts` 保持 `GET /api/sessions/{id}/events` 长连接打开）且无真实生成/任务执行时，`/api/desktop/runtime/busy` 不视其为忙碌，空闲静默更新正常触发；
     - **仅真实活跃工作阻断更新**：活跃生成中的 `POST /api/chat` 流、运行中进程内后台任务（`running` / `active_job_count > 0`）、在途本机工具/worker 执行或未知回执确认卡（`unknown`）严格阻断更新，绝不中断任务；
     - 仅剩用户长期未点的 `waiting_person` / `waiting_resource` / `open` 卡片时，超过 30 分钟等待上限（测试用假时钟加速）后不再无限卡死，顺利完成空闲静默更新且重启后卡片记录仍在 SQLite 中可继续操作；
     - 用户点击「立即重启并更新」可主动覆盖等待并提示确认；进程崩溃重启后内存 `hold` 锁自动清零不永久锁死。
  3. 非安装器解压版（无 `.installer-channel`）不错误拉取 NSIS 安装包更新；如未来接入 `WIN_CSC_LINK` 代码签名证书，同一套 `update-when-quiet` 路径无缝复用。
- **验证范围**：`updateWhenQuiet.test.mjs`（覆盖硬阻塞推迟、`waiting_person` 30 分钟上限放行、手动覆盖、60s TTL 释放、hold 竞争回滚、3 次失败熔断）+ Windows 实机 `v0.1.0 -> v0.1.1` 无签名 per-user 本地 HTTP Feed 静默升级演练。

---

## 4. 风险清单与形式化验证不变式影响矩阵

### 4.1 关键工程风险与缓解策略

| 风险 | 影响 | 确定缓解措施 |
|---|---|---|
| **Windows Defender 首次扫描 PyInstaller 产物导致冷启动极慢（15–60s）** | 若启动超时直接杀进程，用户永远进不去软件 | 1) 采用 `onedir` 而非 `onefile` 消除每次临时解压触发重复扫描；2) 启动等待窗不因慢启动强杀活进程，45s 后提供「继续等待」按钮；3) 正式发布接入代码签名证书。 |
| **SQLite `DEFERRED` 锁升级或全局 `BEGIN IMMEDIATE` 导致 `database is locked` 死锁** | 后台任务、轮询与 `/api/chat` 外层/内层嵌套会话并发时报错 | `win-1` 启用 `NullPool` + WAL + `busy_timeout=15000` + 仅在 56 处 `.with_for_update()` 对应写入口使用按需 `begin_immediate(session)`（绝不全局挂载，保持只读轮询 `DEFERRED` 与 `begin_nested()` savepoint），同时收短 `chat.py` 外层会话持锁窗口，并以 8 线程并发压测纳入 CI 门禁。 |
| **用户卸载/升级丢失聊天记录或数据库损坏** | 严重数据事故 | 1) 数据严禁放在安装目录，统一落在 `%APPDATA%\Omni-Butler\data\`；2) NSIS 设置 `deleteAppDataOnUninstall: false`；3) 退出与更新前强制执行 `PRAGMA wal_checkpoint(TRUNCATE)` 并等待后端优雅退出。 |
| **Windows 僵尸 Python 进程残留或误杀独立后台非 PTY 子进程** | 再次启动占锁或破坏 `ProcessLifecycle.tla` `NonPtySurvivesWorkerCrash` | 严格区分 `stopWorkerForRestart()`（仅杀 worker 单进程，不带 `/t`）与 `stopAllForQuit()`（仅在托盘退出/关机/更新前 `taskkill /pid /f /t`），持久化后台命令复用已 vendor 的 `windows_detach_flags()`，并为后端与 worker 注入 `OMNI_PARENT_PID` 父进程失联 5s 自退守护。 |
| **无 Git 的干净 Windows 机器终端/文件工具报错（H1）** | `terminal` / `file_operations` / `process_manage` 在普通用户机器上无法运行 | 安装包内置经固定版本 + SHA256 校验与裁剪的精简 MinGit（`resources/mingit`），`workerSupervisor` 优先注入 `HERMES_GIT_BASH_PATH`，缺失时自动回退系统 Git Bash；`win-8`/`win-9` 强制在无 Git 与有 Git 双环境验收。 |
| **无代码签名证书时的静默更新或 SmartScreen 拦截（M7）** | 部分 Windows 安全策略或企业 EDR 可能阻断未签名 `/S` 静默升级 | 第一版参考 OpenMausBot 省略 `publisherName` 保持每用户 NSIS `/S` 空闲静默安装并在 `win-10` 实机验证；若实测或特定终端被系统策略阻断，保留退回交互安装器与手动「立即重启并更新」兜底；具备预算后一键切入 EV/OV `WIN_CSC_LINK` 代码签名。 |
| **GPL-3.0 开源许可误抄（如 `nanoMuse`）** | 法律合规风险 | 明确列入 §1 禁止清单，所有移植模块严格限定 MIT / Apache-2.0，拷贝源码前二次核对对应 Commit `LICENSE` 并在 `THIRD_PARTY_NOTICES.md` 登记归属。 |
| **VM Docker / 网页版回归破坏** | 影响开发、评测与线上网页入口 | 所有桌面行为均由显式开关门控（默认值全部保持 VM Postgres / S3 / Redis / Celery / KB / Sandbox），每个切片合并前必须通过现有后端与前端测试集。 |

### 4.2 `verification/desktop/` 形式化不变式影响核查

| TLA+ 模型与不变式 | 本次改造是否触及 | 保持成立的工程保证 |
|---|---|---|
| `Desktop.tla` — `SameActionOnce` | 触及 `tool_worker` 对接方式（`win-3`, `win-8`） | 保留 `ScheduleConfirmClaim` / `ToolCallEffect` 唯一约束与 SQLite 按需 `begin_immediate` 串行化写入，同一 `confirm_token` 绝不重复提交。 |
| `Desktop.tla` — `ContinueSameJob` | 触及进程内任务执行器（`win-2`, `win-8`） | `InProcessTaskRunner` 严格复用 `resume.py` 的 `dispatch_token` / `dispatch_epoch` / `intent_version` 领用与续跑状态机，且修复 `delivery_bind.ensure_delivery()` 在 `inprocess` 模式下正常签发。 |
| `Desktop.tla` — `WebStillDenied` | 触及去掉登录后设备登记（`win-3`, `win-6`） | 本地模式下关闭 `POST /api/desktop/devices`（404）、收敛 CORS 到 `127.0.0.1:<OMNI_PORT>`、`local/recreate` 强制校验主进程 30s HMAC；`OMNI_LOCAL_DESKTOP_TOKEN` 绝不写入 Cookie、不通过 HTTP 返回、不暴露给渲染层 JS；浏览器请求恒无 `PackageProof` 与 HMAC。 |
| `ProcessLifecycle.tla` — `NonPtySurvivesWorkerCrash` / `NonPtyOutputPersistedFromStart` / `StdinRequiresLivePty` / `NoPidReuseKill` | 触及 Windows 打包运行与 `tool_worker` 守护（`win-6`, `win-8`, `win-9`） | 持久化后台任务直接复用已 vendor 的 Hermes `windows_detach_flags()`（`CREATE_BREAKAWAY_FROM_JOB`）；`stopWorkerForRestart()` 严禁使用 `/t`，仅在托盘显式「退出」/关机/更新前调用 `stopAllForQuit()` 清理进程树，崩溃重启 `tool_worker` 后通过 `adopt_processes()` -> `recover_from_checkpoint()` 接管存活子进程。 |

---

## 5. `grok-4.7-high` 对抗审查（`interrogate`）修订记录

本计划初稿完成后，已由 `grok-4.7-high` 对照仓库 `release` 分支逐行实查执行全面对抗审查，共发现 **7 项 P0 级阻塞隐患**、**11 项 P1 级重要缺口** 与 **7 项 P2 级精准度修正**，已全部核实并直接修订进本文档与 [`windows-desktop-design.md`](./windows-desktop-design.md)：

| 严重级别 | 审查发现摘要 | 已落实到计划的修订方案 |
|---|---|---|
| **P0-1** | 全局 `BEGIN IMMEDIATE` 会因 `chat.py` 外层 `get_db_scoped` 事务与 `begin_turn` / `asyncio.to_thread` 嵌套 `SessionLocal()` 导致必现死锁 | 取消全局 `BEGIN IMMEDIATE` 与 `QueuePool`；改用 `NullPool` + WAL + `busy_timeout=15000` + 56 处写入口按需 `begin_immediate(session)`（保护 `begin_nested()` savepoint）+ 收短 `chat.py` 外层事务窗口（§2.1、`win-1`）。 |
| **P0-2** | `loop_round.py:367-370` 调用 `delivery_bind.ensure_delivery()` 在非 eager 模式下返回 `None`，会导致 `inprocess` 全部工具调用卡死 `"stale"` | 在 `inprocess` 模式下进程启动调用一次 `publish_incarnation()`，并由 `ensure_delivery()` 签发 `request_id="inproc-..."` 合法 delivery（§2.2、`win-2`）。 |
| **P0-3** | 干净安装无 `.env` 时 `ADMIN_PASSWORD=""` 致 `bootstrap.py:69-74` 仅记警告日志、保留 `admin.password_hash` 未设置（`None`），用户无法登录且无注册入口 | 首启由 `desktopIdentity.js` 生成 20 位高熵随机初始口令落盘 `runtime-secrets.json` 并一次性在启动/登录交接区展示复制（非向导），首次登录后清除（§2.2、`win-6`；第二轮按 M2 补齐托盘与本地找回重置机制）。 |
| **P0-4** | `desktop_devices.token_hash` 存在无条件 `UniqueConstraint` 致重建 `INSERT` 抛 409 `IntegrityError`；且 `tool_worker` 对 401/403 直接 `SystemExit(0)` 混淆登录前与已撤销 | 仅登录成功建卡；`recreate_local_device` 单事务 `UPDATE` 复用原行；严格分离 `409 not_enrolled`（2s 重试）与 `403 revoked`（`paused_revoked` 存活态，stdin `resume` 唤醒）（§2.3、`win-3`）。 |
| **P0-5** | 本地模式下旧 `POST /api/desktop/devices` 仍可被本机浏览器（含 `SameSite=Lax` 跨端口）换取明文 Token，破坏 `WebStillDenied` | `DESKTOP_LOCAL_MODE=1` 时关闭 `POST /api/desktop/devices`（404）、收紧 CORS 到 `127.0.0.1:<OMNI_PORT>`、`local/recreate` 增加主进程 30s HMAC 签名头与 IPC 通道（§2.3、`win-3`）。 |
| **P0-6** | 重启 `tool_worker` 若用 `taskkill /pid /f /t` 会连杀非 PTY 后台任务，违反 `ProcessLifecycle.tla` `NonPtySurvivesWorkerCrash` | 拆分为 `stopWorkerForRestart()`（无 `/t`）与 `stopAllForQuit()`（仅退出/更新用 `/t`），并在 `process_registry.py` 复用已 vendor 的 Hermes `windows_detach_flags()`（§2.4、`win-6`、`win-8`）。 |
| **P0-7** | `tasks/{job,pulse,watchdog,ingestion}.py` 顶层 `import celery` 会在精简包直接 `ImportError`；且 `requirements-desktop.txt` 遗漏 `langgraph`/`bcrypt`/`itsdangerous`/`python-multipart` 并误列无用的 `defusedxml` | 抽离零 `celery` 依赖的 `tasks/{job,watchdog,pulse}_body.py` 并按需延迟导入 Celery；补齐并核对精确依赖清单，新增 `"celery" not in sys.modules` 单测（§2.2、§2.4、`win-2`、`win-9`）。 |
| **P1-1 ~ P1-11** | `test_health.py` 强断言 `checks["postgres"]`；无 `ON DELETE CASCADE` 不宜盲开 `foreign_keys=ON`；SQLite 缺 `messages.reasoning` 等列需扩展既有 `init_db()` 差量补列；`LocalBlobStore.materialize()` 只读契约；`registry.model_rows()` 显式过滤与设置页 LLM 配置；`file_operations.py` 冻结态 `sys.executable -c` 需 `py` 子命令；`busy` 遗漏 `schedule_confirm_claims` 且 `hold` 须内存 60s TTL；未签名更新策略（第二轮按 M7 调整为省略 `publisherName` 保持空闲静默安装并保留受阻兜底）；前端 `useStore.ts` / 缺失组件与全部既有单测文案/源码断言护栏；字体与 `BotRail` `aria-label` 一致性；开源复用映射表与 LICENSE 核验修正 | 已逐条完整修订至 §1、§2.1–§2.5、`win-1`–`win-10` 及 [`windows-desktop-design.md`](./windows-desktop-design.md)。 |
| **P2-1 ~ P2-7** | `.with_for_update()` 精确 56 处分布、`win-6` 与 `win-5` 依赖解耦、二次冷启动口径、SQLite `continuation_due=true` 版本确认、`delivery_bind` 单测断言更新、禁止 `client.ts` 导出 `enrollDevice` | 已全部同步更新。 |

### 5.2 第二轮代码对照审查修订记录（H1 / M1–M7 / L1–L6）

在 PR #135 第二轮代码对照审查后，以下 3 项产品决策、6 项代码级漏洞与 6 项准确度修正均已逐条闭环落入两份计划文档：

| 编号 | 审查发现 / 产品决定 | 已落实修订位置 |
|---|---|---|
| **H1** | Windows 终端与文件工具依赖 Git Bash（`local.py` `_find_bash`、`pm/shell.py`、`file_operations.py`、`tool_worker.py`） | §1、§2.4、`win-8`、`win-9`：整合 Eigent `preinstall-deps.js`（固定版本 + SHA256）与 LobsterAI `setup-mingit.js`（裁剪与镜像覆盖）内置精简 MinGit，优先注入 `HERMES_GIT_BASH_PATH`、缺失时回退系统 Git Bash；补充无 Git / 有 Git 双环境验收与含 MinGit 体积预估。 |
| **M1** | `desktop.py` 6 个端点（`propose`/`commit`/`finish`/`work/claim`/`work/reconcile`/`work/finish`）强依赖 `get_current_user`，去 Cookie 会返 401 | §2.3、`win-3`：显式列出全部 6 个接口，新增 `_resolve_desktop_caller` 在 `DESKTOP_LOCAL_MODE=1` 下凭有效 `PackageProof` 放行，VM/网页模式保持 Cookie + Package 双验并补双模矩阵单测。 |
| **M2** | 同机多账号切换会撞 `token_hash` 唯一约束或返 403；首次随机管理员口令丢失会锁死 | §2.2、§2.3、`win-3`、`win-6`、`win-7`：切换账号登录时单事务原子改绑 `local_auto` 行 `user_id` 并取消旧账号残留工单；提供托盘「重置本机管理员密码」与 `reset-admin-password.flag` / `omni-runtime.exe reset-admin-password` 本机找回路径。 |
| **M3** | `begin_immediate` 规则中「跳过已有事务」与「不恢复 `isolation_level`」自相矛盾且与 `resume.py` 冲突；隐式 `rollback()` 还会误丢已 `flush()` 写入（如 `call_owner.py:64,74`）并破坏 savepoint | §2.1、`win-1`：对齐 FullDots/Goose/DS-Bot/OpenMausBot 写事务纪律——必须在写入口首条读/写/flush 前调用 `begin_immediate`；若连接已处于非 `IMMEDIATE` 事务则直接抛出显式异常（严禁隐式回滚），事务结束恢复 `raw.isolation_level = ""` 并以单测覆盖 `begin_nested()` savepoint 与 Postgres 路径。 |
| **M4** | `celery_app.py` 信号钩子、`delivery_bind.install_parent_hooks`、`job.py` `claim_mailbox`/`mark_exit` 缺失进程内映射，且 `call_owner.py:257` 仅检查 `exited_at is not None` 致强杀后 `exited_at IS NULL` 永久遗留 | §2.2、`win-2`：逐一对照列出全部 Celery 钩子与 `InProcessTaskRunner` 线程级 `publish_incarnation`/`insert_delivery`/`finally mark_exit` 替代方案；新增后端启动期（服务请求与看门狗前）`reconcile_stale_deliveries()` 批量将旧 `incarnation` 遗留记录写回 `exited_at = now`（由启动清理全权负责），并补「看门狗不误杀活跃任务 + 强杀重启清理」单测。 |
| **M5** | `celery_app.py` Beat 定时任务与托盘态到点提醒路径需逐一盘点与验收 | §2.2、§2.5、`win-2`、`win-7`：完整列出 3 个 `beat_schedule` 任务与 `meeting_followup` 映射；`win-7` 增加隐藏窗口/事件桥常驻与「缩至托盘后到点提醒仍正常触发并弹通知」验收项。 |
| **M6** | `waiting_person` 长期未点与被动 `session-watch` SSE 长连接（`GET /api/sessions/{id}/events`）会永久阻塞自动更新 | §2.5、`win-2`、`win-10`：对齐 OpenMausBot `electron/update-when-quiet-main.mjs` + `server/move-waits.ts`，显式排除被动会话监听 SSE、仅在活跃生成流/在途后台任务/本机工具执行时硬阻塞，对 `waiting_person`/`waiting_resource`/`open` 设 30 分钟等待上限（`WAIT_CEILING_MS`），并保留手动「立即重启并更新」覆盖入口。 |
| **M7** | 无代码签名证书时仍保持空闲静默安装 | §1、§2.5、`win-9`、`win-10`：参考 OpenMausBot 省略 `publisherName` 跳过 Authenticode 校验、保持每用户 NSIS `/S` 静默安装与重启，并在 `win-10` 实测（保留系统策略拦阻退回交互安装器兜底说明）。 |
| **L1–L6 & 开源依据** | 修正 56 处 `with_for_update()` 精确分布（L1）、复用 `db.py` 现有 `_sqlite_add_column_if_missing`（L2）、复用 `main.py` 既有 `/health` `app` 字段（L3）、统一 Python 3.11 + 修正 `bootstrap.py` 空密码描述 + 明确 `DevicesPanel` 顶部状态条重建入口（L4）、桌面与网页共用同一明亮前端（L5）、标注体积与启动时间为预估值（L6），并补齐 `win-1`/`win-2`/单实例/通知/静态托管/MinGit/PyInstaller 开源依据与「代码移植 vs 设计模式借鉴」区分 | 已全面同步修订至 §0.1、§1、§2.1–§2.6、`win-1`–`win-10` 与 [`windows-desktop-design.md`](./windows-desktop-design.md)。 |
