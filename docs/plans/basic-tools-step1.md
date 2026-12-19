# Omni-Butler 基本工具第一步实施计划

- **日期**：2026-12-15
- **基线提交**：Omni-Butler `release` (`40c60c3`)
- **上游参照**：`NousResearch/hermes-agent` 提交 `b8fc393c2430d8dd4d9faa051d0696919653a320`
- **本 PR 状态**：仅含本计划文档，保持未合并，等操作者确认后再决定是否合并。后续代码实施 PR 遵循 2026-11-19 连续分刀规则（`docs/envisioned-product/2026-11-19/plan.md:41-42`，父代理审查通过后可直接合并切片，无需每次再问操作者）。

---

## 本轮修订摘要

本轮仅修订桌面登记识别规则（上一轮已拍板的其余设计全部保留）：

- **去掉“库里有效桌面登记超过一条就全工具报错”的限制**：现有桌面程序在丢失本地凭证后会重新调用 `desktop_devices.enroll` 新增一条 `DesktopDevice`，旧记录不会自动作废，导致同一台电脑下可能留存多条未吊销登记。本轮将规则改为仍按单台电脑使用来设计（不做多台电脑挑选），但不再因历史残留登记超过 1 条而报错；点击确认和常驻 worker 领取免确认任务时，均由当前运行桌面程序携带自己的登记，服务端核验该登记归属当前用户且未作废后就把任务交给它，旧登记直接忽略；仅当桌面程序没有有效登记或所带登记已作废时才说明当前无法执行。确认核验继续按 `confirm_token` 查记录，核对 `action`、对应原请求的 `fingerprint`（仅含规范参数，发卡时不预写猜测的历史 `device_id`）与电脑编号 `device_id`（首次 `commit` 校验所带登记有效后写入 `claim.device_id`，`finish` 与重复 `commit` 均核对同一 `claim.device_id`）。

<details>
<summary>上一轮修订摘要（保留项）</summary>

1. **落定两项原待定策略**：空目录白名单改定为“放行当前系统用户本就可访问的普通路径，同时维持 Hermes 原生硬拒绝与受保护写路径拦截（按读/写分别对齐 Hermes 源码）”；只读观测操作（`read_file`、`search_files` 及 `process_manage` 的 `list`/`poll`/`log`/`wait`）不再每次弹确认卡，`handoff` 直接返回拒绝不弹卡，其余写/执行/发输入/杀进程操作保留每次确认。
2. **明确单机模型与无确认任务的主动领取通道**：不引入多台电脑挑选分支；新增 `ToolCall.state = "awaiting_desktop"`、`DesktopWorkItem` 持久化表与常驻 worker 主动领取只读任务的协议（将 `TaskRun` 停在既有 `waiting_resource` 状态，不新增 `TaskRun` 状态），并注明这是新设计。
3. **取消短命确认进程，统一收口到单一常驻 worker**：删除 `desktop/confirm_local.py`（不再保留作转发入口），确认卡点击后的执行与后台进程托管全部由常驻 `desktop/tool_worker.py` 承接，并移除涉及旧短命进程的测试项。
4. **加固后台进程跨崩溃存活、日志落盘与交互输入边界**：worker 每次启动（含首次启动）都执行 `recover_from_checkpoint()` 让后台子进程脱离宿主连带终止且不设置 `is_worker_process() = True`；把 `output_log` 落盘接在 `spawn_local` 的非 PTY 管道分支（不抢在 `if use_pty:` 之前），并修正 `_no_pty_reason` 提示语；明确区分非 PTY 后台命令（启动即写日志文件，崩溃后子进程存活且持续写盘）与 PTY 后台命令（`pty=true` 才允许 `write`/`submit`/`close`，worker 崩溃关闭 master fd 时子进程按 OS 语义收到 SIGHUP/ConPTY 关闭，崩溃前输出靠 tee 日志留存）。
5. **补齐执行中崩溃的防丢防重机制**：工具执行前先落盘 `inflight` 记录，重启后若仅有开始记录而无结果，只读操作允许自动重做一次（注明为本产品新增，且服务端不因租约过期二次派发避免与本地重放撞车），变更类操作禁止重做并上报结果丢失提示；同时在 `commit_local` 禁止对已处于 `unknown` 的 claim 二次返回 `kind="armed"`。
6. **收窄确认校验改动面并补齐 `write_scope` 与指纹闭合**：仅取消旧版对 `local_target` 非空的强制校验并将允许动作集合逐步切换为六个新工具；明确 `write_scope` 改按单表判定桌面 scope、指纹按服务端规范 `payload_json` 计算、提交与完成阶段核对 `confirm_token`/`action`/`device_id`/`fingerprint` 并直接读取服务端 `payload_json`。
7. **纠偏并补全 Hermes 文件拷贝清单、shim 细节、切片独立性与实测加载门**：把不存在的 `utils/atomic_io.py` 修正为 `utils/files.py`（配 `utils/atomic_rename.py` 与 PyYAML 适配），逐项补齐评审查出的全部顶层/懒导入缺口（`pm/shell.py`、`approval/gate.py`、`approval/detection/__init__.py`、`tool_search_catalog.py` 的 `snowballstemmer` 回退、`process_registry.py` 的 `completion_notices`/`session_client_env`、`backends.py` 顶层导入清理、`deferral.py` 的 `toolsets`/`connectors`、`file_tools.py` 的 `registry.register`），理顺各切片独立可合并顺序，并要求用独立环境的真实导入测试验证清单完整无缺。
8. **补足面向后续 Windows 桌面端的兼容性约束**：保留 Hermes 原生 Windows 分支，禁止硬编码 `python3` 启动名，禁止使用 `os.kill(pid, 0)` 探活而改用 Hermes 跨平台 `_pid_exists` / `pid_exists_stdlib`，纳入 Windows Git Bash 发现与目录 ACL 模块，并为后续 Windows 改造留出 stdio UTF-8 编码备忘。

</details>

---

## 1. 目标、范围与源头规则

### 1.1 目标

用 Hermes 的六个基本通用工具替换现有的 `desktop.open` 和 `desktop.run`，每轮都提供给模型：

1. `read_file`
2. `write_file`
3. `patch`
4. `search_files`
5. `terminal`
6. `process_manage`

将分散的工具注册合并为单一配置表；对变更与执行类操作保留共用桌面确认卡，对只读观测类操作通过桌面常驻程序免确认执行；打通完整参数下发、真实结果回传、大输出截断落盘与崩溃恢复链路；并为后续接入外部工具预留不隐藏六个基本工具的 `tool_search` 设计。

### 1.2 源头规则（硬约束）

- **拷贝优先，就地适配**：实施阶段必须直接打开 `NousResearch/hermes-agent@b8fc393c2430d8dd4d9faa051d0696919653a320` 对应源文件拷贝入库并就地适配，不得仅按本计划转述重写。
- **源码优先于计划**：若本计划中的参数名、阈值、错误格式或内部实现细节与该 Hermes 提交源码不一致，**以 Hermes 源码为准**。
- **克制裁剪与保留跨平台分支**：仅剔除确实无法迁入本产品的部分，并在第 5.3 节逐项登记理由；**不得**因第一步在 Linux 上运行而删掉 Hermes 源码中已有的 Windows 兼容分支。

### 1.3 明确不做的范围

- Skills、MCP、Browser、Hermes 其余核心工具（`memory`、`todo_list`、`delegate_task`、`execute_code`、`cronjob_manage`、`vision_analyze`、`image_generate`、`text_to_speech`、`clarify`、`session_search`、`kanban_*`、`computer_use`、`manage_connections`）。
- 编辑前 checkpoint（`agent/checkpoints/manager.py`）。Hermes 自身对 `device="user"` 已跳过本地 checkpoint（`agent/tool_executor.py:1057-1058`），且六个工具函数本身不直接调用 checkpoint。
- Windows 桌面端打包与改造（留待第一步基本工具完成后再做；本计划仅确保工具层与进程协议不引入阻塞后续 Windows 化的设计）。
- 活体产品验收（等全部实施切片合完后再统一执行）。

### 1.4 显式产品能力损失：`desktop.open` 下线

删除 `desktop.open` 会直接失去“用操作系统默认 GUI 应用在用户屏幕上打开文件（`xdg-open`）”的能力。`read_file` 只把文本内容读回给模型，不会在用户屏幕上弹出文件窗口。若后续产品仍需要“在用户屏幕上打开文件”，须在后续步骤作为独立小工具重新引入，或由用户确认后经 `terminal` 显式执行，不可默认 `read_file` 替代了该体验。

---

## 2. 仓库现状盘点（`release` `40c60c3`）

### 2.1 工具注册分裂在两处

| 位置 | 当前内容 | 问题 |
| --- | --- | --- |
| `backend/app/agents/harness/constitution.yaml:84-90` | `omni.allowed_tools` 仅列 5 个工具：`kb`、`web`、`web_fetch`、`calendar`、`sandbox`（全 `tool_effect: read`） | 不含需要确认的工具与本地工具 |
| `backend/app/agents/tools/registry.py:13-44` | `ToolSpec(name, risk, execute, effect, description, local, parameters)`；`ensure_builtin_tools()` 只注册上述 5 个 | 无法表达 `runner`、分动作确认策略、`visibility`、`device_bound` |
| `backend/app/services/loop_round.py:40-74, 247-285` | `CONFIRM_ONLY = ("mail.send", "errand.place", "desktop.open", "desktop.run")`；`_MODEL_TOOL_NAMES` 点转下划线；`job_tools()` 拼装两处工具并对 `CONFIRM_ONLY` 写死一句描述和空 `{"type": "object"}` schema；`claim_call()` 硬编码判断 `CONFIRM_ONLY` 与 `_CALENDAR_WRITES` | 工具名、描述、参数 schema、确认开关散落在多个元组和字典中 |
| `backend/tests/test_loop_job.py:300-315, 880-901` | 锁死 9 个模型可见工具名（`kb`, `web`, `web_fetch`, `calendar`, `sandbox`, `mail_send`, `errand_place`, `desktop_open`, `desktop_run`） | 替换后需更新为 13 个工具名（禁网模式 11 个） |
| `backend/tests/test_tool_contract.py:620-627` | 断言注册表里的 5 个内置工具全是 `effect == "read"` | 单表合并后需按 `runner`/`effect` 更新契约测试 |

### 2.2 确认卡、状态机、设备绑定、参数裁切与结果丢弃链条

1. **参数被裁切且塞进 DOM**：
   - `backend/app/services/schedule_confirm.py:40-41, 97-104, 166-168`：`_ACTIONS` 只有 `desktop.open`/`desktop.run`；`write_parts()` 只提取 `device_id`、`local_target`、`local_args`；`write_scope()` 靠 `"local_target" in parts` 返回 `desktop:user:{user_id}`，否则落入日历 scope（`:179-180`）。
   - `backend/app/services/loop_round.py:1468-1523`（`_card_body`）与 `:1551-1571`（`_stored_arguments`）：只对 `{"desktop.open", "desktop.run"}` 生成 `mode="desktop"` 确认卡，并把 `local_target`/`local_args` 写进 `Message.schedule_card`。
   - `frontend/src/components/ChatWindow.tsx:378-389` 与 `desktop/preload.js:44-60`：把参数全部放进 HTML `data-*` 属性，点击确认时从 DOM 读回再发给服务端。迁移到 `write_file` 或 `patch` 后，大段文件内容不能经 DOM 属性往返。
2. **确认校验强依赖 `local_target` 且仅认旧两项，且 `commit_local` 会重放已 `unknown` 许可**：
   - `backend/app/services/local_action.py:39, 90-123`：`LOCAL_ACTIONS = ("desktop.open", "desktop.run")`；`parse_local_action()` 同时强制校验动作名在 `LOCAL_ACTIONS` 中、`device_id` 为整数、`local_target` 非空（`local_target` 是旧版目标路径/程序名，与设备编号 `device_id` 相互独立）。
   - `backend/app/services/local_action.py:216-223`：对已经处于 `unknown` 的 claim 再次调用 `commit_local` 时会重放旧许可，若桌面端不做状态区隔存在重复执行风险。
   - `backend/app/tasks/job.py:735-743`（`_reject_uninvoked`）只对 `{"desktop.open", "desktop.run"}` 从模型参数 `row.arguments` 读取整数 `device_id` 并检查 `DesktopDevice`；新工具的 Hermes schema 不含 `device_id`，且 `backend/app/services/desktop_devices.py:21-30` 的 `enroll` 每次重新登记都会新增一条 `DesktopDevice` 而不会自动作废旧行，因此不能靠模型传参绑定，也不能在库中存在多条未作废记录时报错。
3. **无确认本地只读调用当前没有停靠点**：
   - `backend/app/tasks/job.py:650-713`（`_one_pass`）：凡 `claim_call()` 返回 `False` 的调用都会在服务端直接进 `begin_read` → `_invoke` → `gateway.invoke`，随后被 `local_tool_denial`（`surface.py:20-23`, `gateway.py:182-185`）拒绝，永远到不了桌面端。
   - `backend/app/models/models.py:182-191, 216-217`：`TOOL_CALL_STATES` 的数据库 `CheckConstraint` (`ck_tool_calls_state`) 仅有 8 个值（`pending`, `running`, `awaiting_confirm`, `result`, `rejected`, `expired`, `cancelled`, `unknown`），没有“等待桌面免确认执行”状态；`reconcile_parked_writes`（`loop_round.py:942-968`）也仅处理 `waiting_person` + `awaiting_confirm` + `claim_token`。
4. **真实输出在四个环节被丢弃或伪造**：
   - `desktop/executor.py:6-24`：`perform()` 只返回 `bool`，`run_argv()` 不采集 stdout/stderr。
   - `desktop/confirm_local.py:37-54`：调 `/api/desktop/finish` 时不发输出字段。
   - `backend/app/api/desktop.py:56-65`：`LocalRequest` 设了 `ConfigDict(extra="ignore")` 且只有 7 个字段，工具参数字典和执行结果正文都会被静默丢弃。
   - `backend/app/services/local_action.py:247-282, 299-351`（`finish_local` / `_resume_same_job`）不接收结果；`backend/app/services/loop_round.py:704-725`（`store_desktop_result`）写死 `text = f"已写入：{request_id}"`；`lookup_desktop_write`（`:727-794`）和 `reconcile_parked_writes`（`:942-1050`，由 `backend/app/tasks/watchdog.py:104-108` 调用）只认 `claim.status == "written"` 后写入 `已写入：{marker}`；`note_unknown`（`:892-894, 920`）对未列入排除表的工具会直接写死 `已写入：{marker}` 或 `结果未知`；`ScheduleConfirmClaim`（`backend/app/models/models.py:90-117`）既无参数载荷列也无结果正文列。
5. **短命子进程与无主动拉取机制**：
   - `desktop/main.js:129-176` 每次 `desktop-propose` / `desktop-confirm` 都硬编码 `spawn("python3", ["-m", "desktop.confirm_local", ...])`（`PYTHONPATH` 指仓库根），执行完立即退出，导致后台进程注册表、PTY 与 stdin 管道无法存活，且桌面端只在用户点击确认时联系服务端，没有面向无确认只读任务的领活机制。
   - `desktop/actions.js:1` 硬编码 `["desktop.open", "desktop.run"]`；`desktop/preload.js:3-30` 硬编码两个测试探针按钮。
6. **验证锚点与迁移基线**：
   - `verification/desktop/Desktop.tla` + `check.py` 与 `verification/desktop-open/DesktopOpen.tla` + `check.py` 存在源码字符串锚点（如 `def open_with_xdg`、`打开测试文件`、`if not perform(`），替换旧工具与下线 `desktop/confirm_local.py` 时须同步升级。
   - 当前最新数据库迁移为 `backend/alembic/versions/0026_call_owner.py`。

---

## 3. 第一步新增/替换与 Hermes 源码映射

### 3.1 模型可见工具清单变化

模型每轮可见工具从 9 个变为 **13 个**（`web_constraint == "forbid"` 时去掉 `web` 和 `web_fetch`，为 **11 个**）：

- **保留（7 个）**：`kb`、`web`、`web_fetch`、`calendar`、`sandbox`、`mail_send`（内部 `mail.send`）、`errand_place`（内部 `errand.place`）。
- **删除（2 个）**：`desktop_open`（`desktop.open`）、`desktop_run`（`desktop.run`）。
- **新增（6 个，内部名与模型名一致，无点号）**：`read_file`、`write_file`、`patch`、`search_files`、`terminal`、`process_manage`。

### 3.2 六个工具与 Hermes `b8fc393c` 精确映射

| 工具名 | 确认策略（已定） | Hermes Schema 位置 | Hermes 主实现位置 | 核心依赖模块 |
| --- | --- | --- | --- | --- |
| `read_file` | **免确认**（只读） | `tools/file_tools.py:1274` (`READ_FILE_SCHEMA`) | `tools/file_tools.py:668` (`read_file_tool`) | `file_operations.py`, `file_operations_common.py`, `file_operations_native.py`, `file_tools_read_tracking.py`, `file_state.py`, `read_extract.py`, `binary_extensions.py`, `agent/file_safety.py`, `agent/redact.py` |
| `search_files` | **免确认**（只读） | `tools/file_tools.py:1403` (`SEARCH_FILES_SCHEMA`) | `tools/file_tools.py:1125` (`search_tool`) | `file_operations_search.py`, `agent/search_policy.py`, `agent/file_safety.py`, `agent/redact.py` |
| `write_file` | **每次确认** | `tools/file_tools.py:1296` (`WRITE_FILE_SCHEMA`) | `tools/file_tools.py:930` (`write_file_tool`) | `file_tools_write_guards.py`, `file_tools_read_tracking.py`, `file_operations_lint.py`, `file_operations.py`, `file_state.py`, `agent/file_safety.py`, `utils/path_safety.py` |
| `patch` | **每次确认** | `tools/file_tools.py:1314` (`PATCH_SCHEMA`) | `tools/file_tools.py:1026` (`patch_tool`) | `fuzzy_match.py`, `patch_parser.py`, `file_tools_write_guards.py`, `file_tools_read_tracking.py`, `file_operations_lint.py`, `file_state.py` |
| `terminal` | **每次确认**（前台与后台启动均确认） | `tools/terminal_tool.py:1800` (`TERMINAL_SCHEMA`) | `tools/terminal_tool.py:1655` (`terminal_tool`) | `terminal_tool_background.py`, `terminal_tool_guards.py`, `terminal_tool_result.py`, `terminal_hints.py`, `terminal_backends/environment*.py`, `terminal_backends/local*.py`, `terminal_backends/sudo.py`, `terminal_backends/lifecycle.py`, `approval/gate.py` (`check_preconfirmed_command_guards`), `approval/floors.py`, `approval/detection/*` |
| `process_manage` | **按动作分流**：`list`/`poll`/`log`/`wait` **免确认**；`write`/`submit`/`close`/`kill` **每次确认**；`handoff` **直接拒绝不弹卡** | `tools/process_manage_tool.py:10` (`PROCESS_SCHEMA`) | `tools/process_manage_tool.py:86` (`_handle_process`) | `terminal_backends/process_registry*.py`, `tools/process_registry_access.py`, `tools/process_registry_stdin.py`, `tools/process_registry_wait_policy.py`, `tools/process_registry_handoff.py`, `terminal_backends/fd_wait.py`, `terminal_backends/pty_query_responder.py` |

### 3.3 澄清两个容易误判的“能不能拷贝”点

1. **终端后端无需另写**：Hermes 默认终端后端就是 `local`（`terminal_backends/local.py` + `terminal_backends/environment.py`）。第一步直接拷贝并固定走 `local` 后端即可，不需要重写执行器。
2. **读追踪键无需另造**：在无 hosted scope（`current_sandbox_key()` 为空）时，Hermes 的 `_PerAgentTracker`（`tools/file_tools_read_tracking.py:37-65`）本身直接以 `task_id` 作键。Omni-Butler 直接把 `TaskRun.id` 序列化为 `task_id` 传入即可；只需额外补跨重启落盘回水，无需推翻 tracker 结构。

### 3.4 “先拷贝再改”带来的范围放大（明确 IN 与 OUT）

| 工具/特性 | 范围判定 | 具体边界与理由 |
| --- | --- | --- |
| `patch` 模糊匹配（`tools/fuzzy_match.py`） | **IN** | 策略 1 为精确匹配，失败时按空白/缩进级联回退，保留原文件避免魔改 `patch_replace`。 |
| `patch` V4A 多文件格式（`tools/patch_parser.py`） | **Schema OUT / 解析器保留** | 发给模型的 `PATCH_SCHEMA` 仅保留 Hermes 基础的 replace 形态（`path`, `old_string`, `new_string`, `replace_all`），**不拷贝** `_patch_schema_overrides` 的 OpenAI 专用动态 V4A 注入。底层保留 `patch_parser.py` 不拆代码，但 `desktop/path_guard.py` 必须同时校验 `_collect_v4a_header_paths` 抽出的全部路径防止绕过。 |
| `process_manage` 9 动作 vs 最小 4 动作（`log`/`wait`/`submit`/`kill`） | **8 动作 IN / `handoff` 仅返拒绝** | 拷贝 `PROCESS_SCHEMA` 带入 9 个枚举动作：`list`、`poll`、`log`、`wait`、`kill`、`write`、`submit`、`close`、`handoff`。前 8 个均在常驻 worker 上工作（`list`/`poll`/`log`/`wait` 免确认；`write`/`submit`/`close`/`kill` 走确认卡；只有 `pty=true` 启动的活会话支持 stdin，非 PTY 或恢复态返回 `{"status": "error", "error": ...}`）。`handoff` 在服务端派发前直接返回 Hermes 原生 JSON `{"error": "handoff is only available to a running subagent with a live parent; you are not one."}`（`tools/process_registry_handoff.py:23-24`），不弹确认卡也不依赖 `agent.subagents.registry`。 |
| `write_file` / `patch` 自动语法检查（`file_operations_lint.py`） | **IN** | 仅用 Python 标准库与本机可选 linter（无则跳过），零新增第三方依赖。 |
| `read_file` 文档提取（`tools/read_extract.py`） | **stdlib IN / `anydoc` OUT** | `.ipynb`、`.docx`、`.xlsx`、`.db`、`.sqlite`、`.sqlite3` 纯标准库直接可用。PDF/旧 Office/EPUB 依赖 `firecrawl-anydoc`，第一步不加该依赖；因无 Hermes `pm` 安装器，`_anydoc()` 捕获 `ImportError` 后缓存返回 `None`，不联网 pip，回退到二进制文件拒读提示。 |
| `terminal` 超时转后台与 `&` 自动转后台 | **IN** | 前台默认 180s、上限 `FOREGROUND_MAX_TIMEOUT = 600`（超过自动转受管后台进程）；前台超时杀进程树、返回退出码 `124` + 部分输出 + `hermes_timed_out: True`（`terminal_backends/environment.py:565-572`）。 |
| `terminal` 异步推送（`notify`/`watch_patterns`/`heartbeat`） | **OUT（原生降级）** | Omni-Butler 无网关主动推送通道；`async_delivery_supported()` 为 `False` 时 Hermes 自身已自动降级。 |
| 编辑前 checkpoint（`agent/checkpoints/manager.py`） | **OUT** | 第一步不拷贝、不接入，见 1.3 节。 |

---

## 4. 核心架构设计

### 4.1 统一单表工具注册（注册表形状、参数校验、确认附着）

将 `constitution.yaml` 的工具列表、`backend/app/agents/tools/registry.py` 和 `loop_round.py` 的 `CONFIRM_ONLY` / `_MODEL_TOOL_NAMES` / `_CALENDAR_WRITES` / `_LOOKUP_WRITES` 合并为**单一注册表**（`backend/app/agents/tools/registry.py` 中的 `ToolRow`，兼容现有 `ToolSpec` 读取）：

```python
@dataclass(frozen=True)
class ToolRow:
    name: str                          # 内部规范名，如 "read_file"、"mail.send"
    model_name: str                    # 发给模型的 provider-safe 名称，如 "read_file"、"mail_send"
    description: str                   # 工具描述（6 个基本工具直接取 Hermes *_SCHEMA["description"]）
    parameters: dict[str, Any]         # JSON Schema（6 个基本工具直接取 Hermes *_SCHEMA["parameters"]）
    runner: Literal["server", "package"]
    effect: Literal["read", "write"]   # 对齐 harness 宪法策略
    confirm: Literal["never", "always", "conditional"]
    visibility: Literal["always", "deferred"]
    device_bound: bool                 # 6 个 package 工具全为 True
    execute: Callable[..., Any] | None # 仅 runner="server" 持有；runner="package" 为 None
    confirm_predicate: Callable[[dict[str, Any]], bool] | None = None
    pre_dispatch_refusal: Callable[[dict[str, Any]], str | None] | None = None  # 如 process_manage(action="handoff")
```

单一数据源派生规则：

- `LOCAL_ACTIONS`、`CONFIRM_ONLY`、`schedule_confirm._ACTIONS`、`job_tools()`、`claim_call()`、`is_package_tool()`、`is_device_bound()` 全部从单表查询，彻底消除散落在 `loop_round.py`、`local_action.py`、`schedule_confirm.py`、`job.py` 的硬编码工具名集合（特别注意同步改造 `loop_round.py:892-894, 920` 的 `note_unknown`，禁止新桌面工具落入写死 `已写入：{marker}` / `结果未知` 的兜底分支）。
- **已定确认策略表项**：
  - `read_file`、`search_files`：`confirm="never"`、`effect="read"`。
  - `write_file`、`patch`、`terminal`：`confirm="always"`、`effect="write"`（`terminal` 无论 `background` 为 `false` 还是 `true` 均每次确认）。
  - `process_manage`：`confirm="conditional"`：
    - `action in {"list", "poll", "log", "wait"}` → `confirm_predicate` 返回 `False`（免确认，走只读领活通道）。
    - `action in {"write", "submit", "close", "kill"}` → `confirm_predicate` 返回 `True`（每次确认，走确认卡）。
    - `action == "handoff"` → `pre_dispatch_refusal` 直接返回 `{"error": "handoff is only available to a running subagent with a live parent; you are not one."}`，不发确认卡也不下发桌面端。
- **表面隔离不变**：所有 `runner="package"` 行等价于旧 `local=True`，`gateway.invoke()` 在 Web 面上仍经 `local_tool_denial` 拒绝执行。
- **参数校验提前到发卡/派发前**：在 `save_turn` / `_reject_uninvoked` 阶段调用拷贝的 `tools/arg_validation.py`（`check_tool_args` + `flag_unknown_args`）。缺必填参数直接落 `ToolCall.state="result"` 返回错误 JSON 给模型，不建 `ScheduleConfirmClaim` 也不入桌面领活队列。

### 4.2 单机桌面登记识别与确认校验改造（保留全套核验，仅改旧两处）

#### 单台电脑的桌面登记识别（认当前运行桌面程序带来的登记）

第一步按**用户仅在一台电脑上使用桌面端**设计，不引入在多台电脑之间挑选的逻辑。同时考虑现有桌面端实现：当本机保存的凭证丢失时，桌面程序会重新调用 `backend/app/services/desktop_devices.py:enroll` 新增一条 `DesktopDevice`，旧记录不会自动作废，因此同一台电脑在数据库里可能留有多条未作废的登记。按以下规则处理：

- **派发前前置检查（`backend/app/tasks/job.py:735-743`，`_reject_uninvoked`）**：不再从模型参数 `row.arguments` 读取 `device_id`（Hermes 六个原生 JSON Schema 不含该字段），改为调用 `desktop_devices.list_devices(db, user_id=user_id)` 检查当前用户是否存在有效的 `DesktopDevice`（`revoked_at IS NULL`）：
  - **有效登记为 0 条**：桌面程序尚未登记或全部登记均已作废，直接返回工具错误（说明当前无法执行），不发确认卡也不入领活队列。
  - **存在 1 条或多条有效登记**：均正常放行，不在派发阶段按历史记录猜测或挑选某一条 `device_id`；遗留的旧登记忽略，不因此报错。
- **执行与领活阶段认当前运行桌面程序自带的登记**：
  - **确认卡通道（`/api/desktop/commit`、`/api/desktop/finish`）**：用户点击确认时，当前运行中的桌面程序（`desktop/main.js` → 常驻 `desktop/tool_worker.py`）附带自身的 `x-omni-package` 凭证（经 `recognize_package` 解析出 `PackageProof(device_id, user_id)`）和本地保存的 `device_id`。服务端校验该登记归属当前用户、未作废（`_live_label`，`revoked_at IS NULL`）且 `req.device_id == proof.device_id`；首次 `commit` 将 claim 从 `open` 转为 `unknown` 时，将 `proof.device_id` 写入 `ScheduleConfirmClaim.device_id`，并把任务交给当前桌面程序执行。库中遗留的其余旧登记忽略，不因此报错。
  - **只读主动领取通道（`/api/desktop/work/claim`、`/api/desktop/work/reconcile`、`/api/desktop/work/finish`）**：常驻 `desktop/tool_worker.py` 在三个接口上都携带当前桌面程序自身的 `x-omni-package` 凭证与 `device_id`，服务端均先核验该登记归属当前用户、未作废且 `req.device_id == proof.device_id`（遗留旧登记直接忽略，不因此报错）。其中 `work/claim` 将当前用户处于 `status == "queued"` 的 `DesktopWorkItem` 分配给它并记录 `DesktopWorkItem.device_id = proof.device_id`；`work/reconcile` 仅对 `device_id == proof.device_id` 且不在本机 `inflight/` 与 `pending-results/` 中的 `claimed` 记录重置回 `queued` 并清空 `device_id`；`work/finish` 要求 `item.device_id == req.device_id == proof.device_id` 才允许原子结单。
- **明确拒执行边界**：仅当桌面程序没有登记（服务端查无任何未作废登记，或当前桌面程序本地未持有登记凭证），或者当前桌面程序带来的这条登记已经作废（`revoked_at IS NOT NULL`，注意 `desktop/main.js:93-94, 120-121` 在本地 token 文件仍存在时不会自动重新登记）或不属于当前用户时，服务端/桌面端才拒绝并明确说明当前无法执行。桌面 worker 执行前仍核对响应中的 `device_id == enrolled_device_id`。

#### 确认校验的精确改造点（绝不删空确认校验）

旧版 `backend/app/services/local_action.py:90-109`（`parse_local_action`）与 `schedule_confirm.py:97-104, 166-168` 有两处绑定旧语义的限制：其一要求 `local_target` 非空（旧版目标路径/程序名，与设备编号 `device_id` 相互独立），其二仅允许 `("desktop.open", "desktop.run")`。

改造原则是**只改这两处，并闭合 `write_scope` 与指纹校验，其余确认核验一概保留**：

1. **改动的两处**：
   - 取消新工具确认请求中对 `local_target` 非空的强制要求（新工具使用完整结构化 `arguments`，存放在发卡时落库的 claim 记录中）。
   - 允许动作集合改为单表中启用的确认动作集合（迁移期间 Slice 2–3 兼容旧两项，Slice 4 移除 `desktop.open`，Slice 5 移除 `desktop.run`，最终仅保留六个新工具）。
2. **完整保留并闭合的确认核验**：
   - `write_parts(action, body)` 对六个新工具返回规范化的 `{"arguments": canonical_args}`（不在发卡时把猜测的历史 `device_id` 混入指纹）；`write_fingerprint()` 对完整规范 `payload_json` 求哈希，保留 `(user_id, action, fingerprint)` 唯一索引对同一请求的去重能力，同时保证不同参数的两次 `write_file` 绝不会撞到同一个 open claim（`models.py:93-100`, `schedule_confirm.py:972-987`）。
   - `write_scope()` 不再靠 `"local_target" in parts` 判定，而是查单表 `is_package_tool(action)` 显式返回 `f"desktop:user:{user_id}"`，避免落入日历 scope 导致 409。
   - `commit` 与 `finish` 必须先核验当前桌面程序带来的登记归属当前用户、未作废且 `req.device_id == proof.device_id`，再按 `confirm_token` 查到对应 `ScheduleConfirmClaim` 记录，依次核对：`claim.user_id == current_user.id`、`claim.action == req.action`、`claim.scope == f"desktop:user:{user_id}"`、`claim.fingerprint == req.fingerprint`（直接比对已存指纹，验证本次确认对应原来那次请求，不拿客户端传参重算指纹）。
   - **电脑编号绑定与防二次触发执行**：`commit_local`（`local_action.py:216-223`）仅在 claim 首次由 `open` 转为 `unknown` 时，在同一事务内写入 `claim.device_id = proof.device_id` 与 `remote_request_id`，返回 `kind="armed"` 并附带从 `ScheduleConfirmClaim.payload_json` 取出的完整参数；对已处于 `unknown` 或 `written` 的重复 `commit` 及随后的 `finish`，还必须严格核对 `claim.device_id == req.device_id == proof.device_id`（`finish` 同时核对 `claim.remote_request_id == req.request_id`）；重复 `commit` 返回 `kind="already_armed"` / `"finished"`（非 armed），桌面 worker 仅对 `kind == "armed"` 且本地不存在同 `request_id` 的 `inflight`/`pending-results` 记录时才启动执行。

### 4.3 双通道派发、后端停靠机制与三类故障修复

#### 通道划分与后端循环停靠机制

随着只读观测操作免确认，服务端 `_one_pass`（`backend/app/tasks/job.py:650-713`）按单表分流到两条通道，均由同一个常驻 `desktop/tool_worker.py` 执行：

| 通道 | 适用工具/动作 | 服务端停靠与唤醒机制 | 桌面端触发方式 |
| --- | --- | --- | --- |
| **通道 A：确认卡通道** | `write_file`、`patch`、`terminal`（前台与后台）、`process_manage`（`write`/`submit`/`close`/`kill`） | 沿用现有确认流：`ToolCall.state = "awaiting_confirm"`、`TaskRun.status = "waiting_person"`、`open_cards` 发摘要确认卡。 | 用户点击确认 → `desktop/main.js` 通知常驻 `tool_worker.py` 调 `POST /api/desktop/commit` 领 armed license → 执行 → `POST /api/desktop/finish` 回传真实结果并唤醒任务。 |
| **通道 B：只读主动领取通道**（**本计划新增机制**，Hermes 与当前代码均无） | `read_file`、`search_files`、`process_manage`（`list`/`poll`/`log`/`wait`） | 在 `_one_pass` 进入 `begin_read` 之前新增 `runner == "package" and not needs_confirm` 分支：幂等写入一条 `DesktopWorkItem`（`status="queued"`，入队时 `device_id` 为空，保存完整参数）、将 `ToolCall.state` 置为新状态 `"awaiting_desktop"`、将 `TaskRun.status` 停靠到既有的 `"waiting_resource"`（不修改锁定的 5 个 `TaskRun` 状态集合），直接 `return "leave"`，**不调用 `open_cards` 也不进入 `gateway.invoke`**。 | 常驻 `desktop/tool_worker.py` 后台线程持当前桌面程序自己的 `PackageProof` 认证 token 与本地 `device_id` 主动向新接口 `POST /api/desktop/work/claim` 长轮询/轮询领取 `status="queued"` 任务（服务端校验登记归属当前用户、未作废且 `req.device_id == proof.device_id` 后，写入 `device_id = proof.device_id` 并置为 `claimed`） → 执行 → 调 `POST /api/desktop/work/finish` 原子落库 `DesktopWorkItem.status="done"` + `result_text`，写入 `ToolCall.result`（`state="result"`），并经 `continue_job`（以及扩展 `backend/app/services/resume.py:67-78` 的 `dispatch_task` 支持在只读项全量完成时唤醒 `waiting_resource`）推动任务继续下一轮。 |

#### 数据库变更（Alembic 迁移 `0027_desktop_tool_io.py`）

1. 更新 `ToolCall.state` 的 `CheckConstraint`（`ck_tool_calls_state`，`backend/app/models/models.py:182-191`）：新增 `"awaiting_desktop"` 状态值。
2. 在 `ScheduleConfirmClaim`（`backend/app/models/models.py:90-117`）新增三个可空列：
   - `device_id: Integer | None`（首次 `commit` 时写入当前运行桌面程序带来的 `DesktopDevice.id`；发卡处于 `open` 态时为空）
   - `payload_json: Text | None`（发卡时落库的完整规范化工具参数 JSON）
   - `result_text: Text | None`（确认执行后落库的真实工具输出正文）
3. 新增只读领活持久化表 `DesktopWorkItem`：
   - 字段：`request_id`（主键）、`user_id`、`device_id`（可空，入队 `queued` 时为空，`work/claim` 时写入当前桌面程序带来的 `proof.device_id`）、`task_run_id`、`tool_call_id`（加唯一约束防同一 `ToolCall` 建两条工作项）、`action`、`payload_json`、`status`（`queued`/`claimed`/`done`/`failed`）、`result_text`、`created_at`、`claimed_at`。
   - **防双执行与防卡死协同**：每台电脑仅有一个活跃常驻 worker，`POST /api/desktop/work/claim` 核验当前桌面程序登记归属当前用户且未作废后，只领取归属当前用户且 `status == "queued"` 的记录，记录 `device_id = proof.device_id` 并置为 `claimed`，不因租约过期在 worker 存活时并发二次派发（避免与本地 `inflight` 恢复撞车）。为闭合“拿到 `work/claim` 响应后、写入 `inflight/{request_id}.json` 前即崩溃”的空档，worker 每次启动恢复时先带自身登记向 `POST /api/desktop/work/reconcile` 上报本机现存的 `inflight/` 与 `pending-results/` ID 集合：服务端核验登记有效后，对归属当前用户、`device_id == proof.device_id`、状态为 `claimed` 且**不在**这两组集合中的只读记录，说明旧 worker 尚未动手便已崩溃，安全重置回 `queued` 并清空 `device_id` 重新领取一次（仍守住最多一次重做）；`work/finish` 同样要求登记未作废且 `item.device_id == req.device_id == proof.device_id`；若桌面端未登记、登记已作废或长期失联超时，watchdog 将其置为 `failed` 并拒绝迟到 `work/finish`。
4. 唤醒与巡检对齐（`resume.py`、`task_run.py`、`watchdog.py`）：
   - `backend/app/services/resume.py:67-78`（`dispatch_task`）当前仅唤醒 `waiting_person`，需扩展为当 `TaskRun.status == "waiting_resource"` 且所有 `awaiting_desktop` 调用已落 `result` 时通过 `continue_job` 唤醒；`apply_intent`（`task_run.py:548-549`）在用户发新消息打断 `waiting_resource` 时须将未完成 `DesktopWorkItem` 标为取消，避免迟到回执污染新轮次。
   - `backend/app/tasks/watchdog.py` 同步巡检 `waiting_resource` + `awaiting_desktop` 任务：若对应 `DesktopWorkItem.status == "done"`（说明 `work/finish` 已落库 `result_text` 但唤醒前崩溃），直接将 `result_text` 写回 `ToolCall.result` 并经 `continue_job` 唤醒。

#### 参数存放、执行前落盘与三类故障恢复

1. **确认前完整参数不进 DOM**：
   - `ToolCall.arguments` 与 `ScheduleConfirmClaim.payload_json`（只读通道为 `DesktopWorkItem.payload_json`）保存完整规范化参数；对于六个新工具，`Message.schedule_card` 与 `ChatWindow.tsx` DOM 仅承载 `confirm_token`、`action`、`fingerprint` 与短摘要 `summary`（路径、行段、字节数、命令前 200 字符），不提前猜测写入历史 `device_id`。同步改造桌面端点击链路（`desktop/actions.js`、`desktop/preload.js:30-58` 与 `desktop/main.js:171-175`）：新工具确认卡不再按 `data-device-id` 非空才挂载确认按钮，点击后仅向 `desktop-confirm` 提交 `{confirm_token, action, fingerprint}`，由 `desktop/main.js` 直接转发给常驻 `desktop/tool_worker.py` 并由其自动附带当前运行桌面程序的 `package-token`（`x-omni-package`）与 `loadDeviceId()`（若本地无登记凭证或服务端因已作废拒收，则明确提示当前无法执行）；过渡期内旧 `desktop.open`/`desktop.run` 卡片仍保持原有 `data-device-id`/`data-local-target` 路径直到 Slice 4/5 分别下线。
   - `LocalRequest`（`backend/app/api/desktop.py:56-65`）显式声明 `fingerprint: str | None = None`、`tool_result: str | None = None`、`arguments: dict[str, Any] | None = None`，不再因 `extra="ignore"` 丢弃字段。
2. **执行前先写 `inflight` 日志，执行后写 `pending-results` 再发 HTTP**：
   - 常驻 `desktop/tool_worker.py` 在真正调用 Hermes 工具**之前**，先以 `utils/files.py:atomic_json_write` 写入 `<state_dir>/inflight/{request_id}.json`（0600 权限，含 `request_id`、`channel`（`confirm`/`work`）、`confirm_token`、`action`、`mutating: bool`、`device_id`、`arguments`、`started_at`）。
   - 工具执行完成后（包括捕获异常转成的 `tool_error(...)` JSON，经 `agent/redact.py` 脱敏与 `tools/results.py:maybe_persist_tool_result` 截断落盘），先原子写入 `<state_dir>/pending-results/{request_id}.json`（0600 权限），再删除 `inflight/{request_id}.json`。
   - 调用 `/api/desktop/finish` 或 `/api/desktop/work/finish` 回传 `request_id` 与 `tool_result`；服务端在**同一数据库事务**内把状态置为 `written`/`done` 并写入 `result_text`（服务端再做长度硬顶 128 KB 兜底与二次脱敏），随后唤醒任务写入 `ToolCall.result`（彻底移除 `store_desktop_result` 中写死的 `已写入：{request_id}`）。收到 HTTP 200 后，worker 删除 `pending-results/{request_id}.json`。
3. **三类故障窗口的精确收敛规则**：
   - **故障窗口 A（服务端已落库 `written`/`done` 与 `result_text`，但唤醒任务崩溃）**：`lookup_desktop_write`（`job.py:654` → `loop_round.py:727`）与 watchdog 巡检均直接读取 `claim.result_text` / `DesktopWorkItem.result_text` 写入 `ToolCall.result`（仅兼容历史旧行 `result_text is None` 时回退 `已写入：{marker}`）。
   - **故障窗口 B（桌面端已生成 `pending-results/{request_id}.json`，但回传 HTTP 未送达服务端）**：服务端对 `status == "unknown"` 的所有 `LOCAL_ACTIONS` 保持原状（`lookup_desktop_write`、`note_unknown`、`reconcile_parked_writes` 均不伪造输出、不重发 `kind="armed"`）。worker 重连或重启后扫描 `pending-results/*.json`，按原 `request_id` 幂等补发回传接口，服务端对已落库的同 `request_id` 幂等返回 200。
   - **故障窗口 C（worker 在执行完成前或写入 `pending-results` 前崩溃，重启后磁盘上只有 `inflight/{request_id}.json` 而无 `pending-results/{request_id}.json`）**：
     - **只读无副作用操作**（`mutating == False`：`read_file`、`search_files`、`process_manage` 的 `list`/`poll`/`log`/`wait`）：worker 启动恢复时**自动重做一次**（并在日志中打标），把结果写入 `pending-results` 后回传服务端。**注：只读操作自动重做一次是 Omni-Butler 新增的容错行为，Hermes 本身不会自动重做中断的工具调用。**
     - **变更/有副作用操作**（`mutating == True`：`write_file`、`patch`、`terminal`、`process_manage` 的 `write`/`submit`/`close`/`kill`）：**禁止重做**；直接生成明确的失联结果写入 `pending-results/{request_id}.json` 并回传服务端，说明该操作在桌面进程崩溃前可能已经执行完成但输出已丢失，请模型先用只读工具检查现状再决定下一步，并清理该 `inflight` 记录。

### 4.4 统一常驻本地 worker、后台进程跨崩溃存活与交互输入边界

#### 废除短命确认进程，统一为单一常驻 worker

- **彻底删除 `desktop/confirm_local.py`**（既不让它执行工具，也不保留为转发壳），参照 Hermes 的单一常驻进程模型，由 `desktop/main.js` 维护唯一一个常驻 Python 进程 `desktop/tool_worker.py`（通过 stdin/stdout JSON-RPC 与 `main.js` 通信，同时自身运行后台线程负责通道 B 的只读领活与崩溃恢复补发）。
- 前端与 `desktop/preload.js` 仍保留确认卡展示与确认按钮；点击确认后 `main.js` 直接向常驻 `tool_worker.py` 发送确认执行指令，不再每次 `spawn` 新的短命 Python 子进程。
- **启动解释器不写死 `python3`**：`desktop/main.js` 按平台/环境变量解析 Python 可执行文件（Linux/macOS 默认 `python3`，Windows 默认 `python`，支持环境变量覆盖）；第一步在 Linux 上仍默认用 `python3`。

#### 后台命令输出落盘、崩溃存活与 PTY 交互的精确边界

严格对照 Hermes `terminal_backends/process_registry.py:788-835, 1055-1104`、`process_registry_ownership.py:19-54`、`process_registry_checkpoint.py:86-175`、`process_registry_output_log.py` 与 `tools/process_registry_stdin.py:31-69`，按以下四条规则适配（消除 PTY 与 `output_log` 互斥导致的隐藏冲突）：

1. **每次启动都先调用 `recover_from_checkpoint()`（首次启动也不例外）**：
   - `process_registry_checkpoint.py:97` 在检查 `processes.json` 是否存在之前即设置 `self._jobs_outlive_host = True`。
   - 一旦置位，`_owns_job()`（`process_registry_ownership.py:24-38`）返回 `False`，所有新启动的后台命令均通过 `start_new_session=True` 独立于宿主进程组启动，不纳入 owner-death supervisor。
   - **禁止为此把 `is_worker_process()` 设为 `True`**，因为 `process_registry.py:789-790` 会在 `is_worker_process() == True` 时令 `worker_output_log()` 返回路径并使 `if use_pty and log is None:` 为假，从而禁用全部 PTY。
2. **明确区分非 PTY 与 PTY 两条后台路径（不在 `if use_pty:` 之前抢先开启 `output_log`）**：
   - **非 PTY 后台命令（`terminal(background=true)` 默认 `pty=false`）**：在 `spawn_local` 走过 `if use_pty:` 之后的管道分支（`process_registry.py:808-835`）中，**始终**创建 `<state_dir>/logs/process-output/{session_id}.log`（统一约定 `<state_dir>` 即 `hermes_constants.get_hermes_home()`，默认 `~/.omni-butler/desktop-state/`，确保与 `process_registry_output_log.py:50-53` 的 `adoptable_log` 目录校验严格一致；通过 `open_output_log(log)` 重定向子进程 stdout+stderr，并用 `record_exit_command(log, safe_command)` 写 `.exit` 文件），在 `_track_started` 首次写 `processes.json` **之前**赋值 `session.output_log`。这样无论 worker 何时崩溃，后台子进程既不会被连带杀掉也不会遇到 `SIGPIPE`，并持续向日志文件写入输出；新 worker 启动经 `recover_from_checkpoint()` 即可从日志与 `.exit` 文件找回崩溃前后的完整输出与退出码。
   - **适配 `_no_pty_reason`（`tools/process_registry_stdin.py:38-39`）**：Hermes 原版见 `session.output_log` 非空时会返回非空原因，使调用方 `stdin_unavailable_error`（`:66-69`）输出“改用 `pty=true` 也无济于事”。需将 `:38-39` 改为仅当 `is_worker_process()` 为真时才返回该原因，否则返回空串 `""`，从而让 `stdin_unavailable_error` 自动落入其自身的标准提示（`started without stdin (terminal background=true without pty=true). Relaunch it with terminal(background=true, pty=true) to send input.`）。
   - **PTY 后台命令（`terminal(background=true, pty=true)`）**：直接走 `_spawn_local_pty` 保留活 PTY master fd，使 `write`/`submit`/`close` 在常驻 worker 存活期间跨多次确认完整可用。`_pty_reader_loop`（`process_registry.py:1055-1104`）在读到每块字节时同步追加写入独立旁路日志 `<state_dir>/logs/process-output/{session_id}.pty.log`（**不**将其填入 `session.output_log`，避免 `process_registry_checkpoint.py:128-132` 因无 `.exit` 文件而误判已退出进程为 `running` 并强制报 `lost`）。同时如实注明 OS 物理限制：当持有 PTY master fd 的 worker 进程本身崩溃时，POSIX 关闭 master fd 会向子进程发 SIGHUP（Windows 关闭 ConPTY 控制台），因此**跨 worker 崩溃持续运行并持续写日志仅对非 PTY（`pty=false`）后台命令成立**；PTY 后台命令在 worker 崩溃前已读到的输出可从旁路 `.pty.log` 保留，崩溃后不再具备活 stdin（符合 Hermes `process_registry.py:788` 自身注释）。
3. **交互输入（`write`/`submit`/`close`）严格遵循 Hermes 的 PTY 规则**：
   - 在 Hermes `spawn_local`（`process_registry.py:820-825`）中，非 PTY 后台命令固定绑定 `stdin=subprocess.DEVNULL`，不能接收后续打字输入；只有以 `terminal(background=true, pty=true)` 启动且处于活态的会话才接受 `process_manage` 的 `write`/`submit`/`close`。
   - 对非 PTY 会话或重启后 `detached=True` 恢复态会话调用 `write`/`submit`/`close`，均由 `process_registry.py:1877` + `tools/process_registry_stdin.py:58-69` 返回 `{"status": "error", "error": ...}` 明确拒绝（其中 `detached` 恢复态走 `process is None` 分支，返回 `"recovered after a restart"` 提示）。
   - 重启收养时按 `pid + host_start_time` 校验防 PID 复用，活体探活沿用 Hermes 跨平台 `_pid_exists`（`gateway/status.py:921-952` + `hermes_cli/_subprocess_compat.py:1034` `pid_exists_stdlib`），**严禁**使用在 Windows 上会发送 `CTRL_C_EVENT` 中断目标进程的 `os.kill(pid, 0)`。
4. **跨重启文件读基线回水**：
   - 每次 `read_file`、`write_file`、`patch` 执行后，将当前 `task_id` 在 `_read_tracker` 与 `FileStateRegistry` 中的轻量状态以 `utils/files.py:atomic_json_write` 落盘到 `<state_dir>/file-state/{task_id}.json`，worker 重启后按 `task_id` 懒加载回水，维持过期写/防脏覆盖守卫。

### 4.5 跳过 Hermes 审批弹窗后，受保护文件与命令守卫策略

| 守卫层级 | Hermes 源码位置 | 覆盖目标 | 第一步策略（明确判定） |
| --- | --- | --- | --- |
| **1. 硬拒绝层（按读/写对齐 Hermes）** | 读拦截：`agent/file_safety.py:570-577, 621-625` (`get_read_block_error`)；写拦截：`tools/file_tools_write_guards.py:35-38, 118-163` (`_check_sensitive_path`)、`agent/file_safety.py:293-315` (`get_write_denied_error`)；终端底线：`approval/gate.py:1466-1474` (`check_preconfirmed_command_guards`) | 读拒绝：伪文件系统/设备、Hermes 凭据库、项目 `.env`；写拒绝：`/etc/`、`/boot/`、`/dev/`、`docker.sock`、SSH 私钥（`~/.ssh/id_rsa`）、`authorized_keys`、`.env`、过期覆盖、二进制误写；终端硬底线命令与扫描未完成命令 | **继续拒绝**。产品确认卡与空目录白名单均不覆盖硬拒绝底线。 |
| **2. 终端危险命令审批弹窗** | `tools/terminal_tool.py:1268-1279` | 需人确认的普通危险 shell 命令 | **跳过 Hermes 交互弹窗**。用户已在产品确认卡上确认本次命令，桌面 worker 调用 `terminal_tool(..., force=True)` 跳过 Hermes CLI/网关弹窗，同时保留 `check_preconfirmed_command_guards` 底线检查。 |
| **3. 受保护指令文件与启动/SSH 配置文件（写保护）** | `tools/file_tools_write_guards.py:177-178, 353-363` (`_check_protected_instruction_write`，审批辅助函数 `:270-350`)、`:375-429` (`_check_approval_required_write`) | `AGENTS.md`、`CLAUDE.md`、`SOUL.md`、`.cursorrules`、项目 `.hermes/*`；以及 `~/.ssh/config`、`.bashrc`、`.zshrc`、`.profile`、`.bash_profile`、`.zprofile` | **第一步写入保持拒绝（fail-closed）**。不给 Hermes 注入放行回调，无独立高危审批通道时沿用 Hermes 原生拒绝返回（`BLOCKED: ...`）。空目录白名单放行也不豁免此类文件的写入（读操作沿用 Hermes 原生策略）。 |

### 4.6 结果截断、全文落盘与预览

直接拷贝并接入 `tools/results.py`（`truncate_head_tail` 与 `maybe_persist_tool_result`）：

- **终端内联截断**：`terminal_tool_result.py` 保留 Hermes 40% 头 / 60% 尾截断（`HEAD_RATIO = 0.4`，`DEFAULT_MAX_BYTES = 50_000`）与 `strip_ansi`、`redact_terminal_output`，超限时写入脱敏 spill 文件并返回 `full_output_path`、`output_total_chars`、`truncation_note`、`exit_code`。
- **通用大结果落盘与预览**：工具返回前统一经过 `maybe_persist_tool_result`（阈值 `DEFAULT_RESULT_SIZE_CHARS = 100_000`，预览 `DEFAULT_PREVIEW_SIZE_CHARS = 1_500`，`PINNED_THRESHOLDS = {"read_file": float("inf")}` 因为 `read_file` 自带 100K 分页与 `next_offset`）。
- **落盘目录与安全**：全文保存在本机受限目录 `<state_dir>/tool-outputs/`（使用 `hermes_dir_acl.py:make_user_dir(..., mode=0o700)` 建目录、0600 写文件，经 `utils/spill_safety.py` 脱敏与写回字节校验），向模型返回 `<persisted-output>` 块（含本机路径、总大小、预览），模型可按需再用 `read_file` 分页读取。写盘失败回退 `_inline_truncated`。超过 24 小时未访问的旧文件定期清理。
- **服务端边界兜底**：回传接口对入库 `result_text` 设硬长度上限（128 KB）并再跑一次脱敏。

### 4.7 目录白名单强执方案（空清单策略已定）

在拷贝代码之外的统一边界层 `desktop/path_guard.py` 中强执目录白名单：

1. **空清单规则（已定）**：当允许访问的目录清单为空时，`path_guard.py` 直接放行当前系统用户权限范围内可访问的普通路径，将系统关键目录、密钥与受保护文件拦截交给 Hermes 原生读/写守卫执行（具体读/写分工见 4.5 节表，**不**在 `path_guard.py` 里误拦 Hermes 本允许读取的普通文件）。
2. **非空清单规则**：
   - 先做 `~` 展开（对齐 `terminal_backends/workspace_paths.py:_expand_tilde`），相对路径按当前任务 `workdir` 解析。
   - 对已存在路径调用 `os.path.realpath()`；对新建路径沿父目录向上找到最近已存在的祖先目录 `realpath()` 后再拼接剩余段，防 `..` 穿越与符号链接逃逸。
   - 用 `os.path.commonpath([resolved, allowed_root]) == allowed_root` 校验，避免 `/tmp/work` 误匹配 `/tmp/work2` 前缀漏洞。
3. **六个工具的检查点**：
   - `read_file`、`write_file`：检查 `path`；写前再次核验目标及父目录无指向白名单外的符号链接。
   - `patch`：检查 `path`；若含 V4A `patch` 字符串，须对 `_collect_v4a_header_paths()` 抽出的每个路径（含重命名源与目标）逐一检查。
   - `search_files`：检查 `path`（含默认 `.`），且不跟随指向白名单外的符号链接。
   - `terminal`：检查 `workdir`（含默认工作目录）。**明确边界**：仅校验 `workdir` 无法阻断 shell 命令体内部访问白名单外路径；对命令体做强目录隔离需依赖 OS 级沙箱（Linux Landlock/bubblewrap、macOS Seatbelt），不能依赖解析 bash 字符串。
   - `process_manage`：校验目标 `session_id` 归属当前 `task_id` 且其 `workdir` 在允许范围内。

### 4.8 面向后续外部工具的 Tool Search 设计（不隐藏六个基本工具）

复用 Hermes `tools/deferral.py` + `tools/tool_search_catalog.py` 设计，与 4.1 节统一单表结合：

- **可见性分级**：单表字段 `visibility ∈ {"always", "deferred"}`。现有 7 个旧工具 + 6 个基本工具共 13 个永久为 `"always"`，**任何配置都不得隐藏六个基本工具**（写进单测与 TLA+ 不变式）。
- **零成本懒激活**：当单表中 `deferred` 工具数为 0（整个第一步期间）时，不向模型暴露 `tool_search`、`tool_describe`、`tool_call` 三个桥接工具。
- **接入外部工具时自动开启**：一旦单表存在 ≥1 个 `visibility="deferred"` 工具，工具拼装器自动追加 `tool_search`（无状态内存目录，BM25 + rarest-token gate + 词项覆盖下限；在拷贝的 `tools/tool_search_catalog.py` 中对第 14 行的 `import snowballstemmer` 做 `try/except ImportError` 适配，缺依赖时回退为标准库正则分词，第一步不新增 `snowballstemmer` 依赖）、`tool_describe`、`tool_call`（先经 `arg_validation.py` 校验，再复用确认/领活与截断链路）。

### 4.9 面向后续 Windows 桌面端的兼容性约束（第一步仅保留兼容，不做 Windows 版）

桌面端后续将在第一步完成后移植到 Windows。第一步不做 Windows 打包、不改现有 Linux 启动脚本，但在工具拷贝与 worker 协议层必须守住以下五条约束：

1. **保留 Hermes 原生 Windows 代码**：拷贝和适配 Hermes 源文件时，完整保留 `_IS_WINDOWS`、`winpty`、`ntpath`、`windows_hide_flags()`、`windows_hardline.py`、`process_registry_wsl.py` 等 Windows 分支，不得按 Linux-only 剪裁。
2. **不硬编码 `python3`**：`desktop/main.js` 拉起 `desktop/tool_worker.py` 时通过平台感知/可配置解析选择解释器（Linux 继续用 `python3`，Windows 兼容 `python`）。
3. **禁止 `os.kill(pid, 0)` 探活**：Hermes 源码（`gateway/status.py:921-952`）明确指出 Windows 下 `os.kill(pid, 0)` 会向目标进程组发送 `CTRL_C_EVENT` 导致进程被中断。探活逻辑必须直接沿用 Hermes 的 `_pid_exists` + `hermes_cli/_subprocess_compat.py:1034`（`pid_exists_stdlib`，Windows 走 `ctypes` `OpenProcess`，POSIX 走安全路径）。
4. **把 Windows shell 发现与目录 ACL 纳入拷贝清单**：拷贝 `pm/shell.py`（Windows Git Bash 查找，自动剔除 `System32\bash.exe` WSL 桩与 `WindowsApps\bash.exe` 别名）与 `hermes_dir_acl.py`（`make_user_dir`，处理 Windows 提权进程 DACL 与防重解析点劫持）；如写适配替代也必须保留 Windows 分支。
5. **留给后续 Windows 改造的编码备忘**：中文 Windows 默认控制台/管道编码通常为 CP936/GBK 而非 UTF-8，`desktop/main.js` 与 `desktop/tool_worker.py` 之间通过 stdio 传递 JSON 文本时可能出现中文乱码；后续做 Windows 桌面端时，须参照 Hermes 启动逻辑（`hermes_cli/stdio.py:36-42` 默认 `encoding="utf-8", errors="replace"` 并调用 `reconfigure(encoding=encoding, errors=errors)`，以及 `hermes_cli/stdio.py:47-65` `configure_windows_stdio` 在第 65 行设置 `PYTHONUTF8=1`）在 worker 启动入口强制把 stdio 切为 UTF-8。

明确**无需**为 Windows 改动第一步做法的部分：4.4 节的非 PTY 后台输出落盘、每次启动调 `recover_from_checkpoint()`、PTY 专属 stdin 规则（注：Windows ConPTY 在 worker 崩溃时与 POSIX PTY 同理关闭控制台）、4.3 节的执行前 `inflight` 落盘日志、状态目录布局、`0600`/`0700` 权限调用、下线旧 `xdg-open` 以及现有 Linux 桌面启动脚本。

---

## 5. 代码布局、完整拷贝清单与不拷贝清单

### 5.1 仓库模块布局与 `PYTHONPATH` 规则

拷贝的 Hermes 模块以顶层包名（`tools`、`agent`、`utils`、`terminal_backends`、`approval`、`gateway`、`pm`、`hermes_constants` 等）相互导入。因此仓根共享目录 `packages/hermes_basic_tools/` 下设两个搜索根：

- `packages/hermes_basic_tools/vendor/`：按 Hermes 原相对目录存放自 `NousResearch/hermes-agent@b8fc393c` 拷贝并最小适配的文件（文件头标注来源 commit SHA）。
- `packages/hermes_basic_tools/shims/`：极薄宿主替代层，同样按顶层包名组织。
- **搜索路径约定**：后端、桌面端 `desktop/main.js` 以及纯净环境导入测试统一将 **`packages/hermes_basic_tools/vendor` 与 `packages/hermes_basic_tools/shims` 两个目录同时加入 `PYTHONPATH`**（`vendor` 在前、`shims` 在后，避免顶层包名无法解析）。
- `desktop/tool_worker.py`：Electron 托管的唯一常驻本地 Python worker（承接确认卡执行、只读领活、`inflight`/`pending-results` 恢复与 `process_registry` 托管）。
- `desktop/path_guard.py`：位于拷贝源码之外的目录白名单强执边界。
- `desktop/result_outbox.py`：`inflight/{request_id}.json` 与 `pending-results/{request_id}.json` 原子持久化与断线补发。

### 5.2 完整拷贝文件清单（经 AST 核对 `NousResearch/hermes-agent@b8fc393c`）

| 分组 | Hermes 源路径（均来自 `b8fc393c`，全部已核实存在） | 作用与必须做的就地适配 |
| --- | --- | --- |
| **文件工具入口与状态/守卫** | `tools/file_tools.py`、`tools/file_tools_read_tracking.py`、`tools/file_tools_write_guards.py`、`tools/file_state.py`、`tools/skill_provenance.py` | 4 个文件工具 schema 与主入口、按 `task_id` 追踪读基线、敏感路径/受保护文件/过期写守卫、文件状态表（补落盘回水钩子）、`is_background_review` 依赖。 |
| **文件底层操作、搜索与校验** | `tools/file_operations.py`、`tools/file_operations_common.py`、`tools/file_operations_native.py`、`tools/file_operations_search.py`、`tools/file_operations_lint.py`、`tools/binary_extensions.py`、`tools/fuzzy_match.py`、`tools/escape_drift_autocorrect.py`、`tools/patch_parser.py`、`tools/read_extract.py` | 读写/补丁/搜索（rg + grep/find 回退）、9 策略模糊匹配与转义纠偏、V4A 解析、stdlib 语法检查与 `.ipynb`/`.docx`/`.xlsx`/`.sqlite` 提取。 |
| **路径安全、平台事实、权限与脱敏** | `agent/file_safety.py`、`agent/search_policy.py`、`agent/runtime_cwd.py`、`agent/runtime_self_protection.py`、`agent/turn_lineage.py`、`agent/delegation_context.py`、`agent/deadline.py`、`agent/secret_scope.py`、`utils/path_safety.py`、`utils/files.py`、`utils/atomic_rename.py`、`utils/text.py`、`utils/spill_safety.py`、`hermes_dir_acl.py`、`hermes_scope.py`、`hermes_platform/host/__init__.py`、`hermes_platform/host/facts.py`、`hermes_platform/host/darwin_pci.py`、`hermes_cli/home_data_layout.py`、`agent/redact.py`、全部 18 个 `agent/redact_*.py` 子模块（`redact_approval_display.py`、`redact_browser_input.py`、`redact_command_segments.py`、`redact_connstr.py`、`redact_control_split.py`、`redact_credential_stores.py`、`redact_db_url.py`、`redact_discord.py`、`redact_headers.py`、`redact_hermes_home.py`、`redact_partial_keys.py`、`redact_pattern_shape.py`、`redact_phone_policy.py`、`redact_secret_sources.py`、`redact_spaced_cfg.py`、`redact_structured.py`、`redact_vault_values.py`、`redact_zhipu.py`）以及 4 个 `agent/redaction/*.py`（`cdp_path.py`、`exact_stream.py`、`field_dumps.py`、`url.py`） | 敏感路径拒绝、原子写（`utils/files.py` + `utils/atomic_rename.py`，**适配说明**：`utils/files.py:20` 的 `hermes_yaml` 由 `shims/hermes_yaml.py` 基于仓内已有 `PyYAML` 承接，不新增 `ruamel.yaml`）、Windows 仅本人可访问目录 ACL（`hermes_dir_acl.py`）、OS 事实（含 `host/__init__.py` 的 `machine_name` 与 `darwin_pci.py`）、完整凭证脱敏链。 |
| **参数校验、结果截断与 Tool Search** | `tools/arg_validation.py`、`tools/arg_coercion.py`、`tools/results.py`、`session_rules/media.py`、`tools/deferral.py`、`tools/tool_search_catalog.py`、`tools/context.py` | 必填/未知参数校验与类型修正、40/60 头尾截断与 `<persisted-output>` 落盘、延迟工具检索目录（**适配点**：`tools/tool_search_catalog.py:14` 把 `import snowballstemmer` 改为 `try/except ImportError` 并回退标准库正则分词）。 |
| **终端工具、Local 后端与 Shell 发现** | `tools/terminal_tool.py`、`tools/terminal_tool_background.py`、`tools/terminal_tool_guards.py`、`tools/terminal_tool_result.py`、`tools/terminal_hints.py`、`tools/tool_backend_helpers.py`、`terminal_backends/environment.py`、`environment_foreground.py`、`environment_output.py`、`environment_processes.py`、`environment_session_env.py`、`environment_wait.py`、`terminal_backends/local.py`、`local_env_policy.py`、`local_pythonpath.py`、`local_secret_handoff.py`、`terminal_backends/workspace_paths.py`、`terminal_backends/config.py`、`terminal_backends/backends.py`、`terminal_backends/hosted_scope.py`、`terminal_backends/fd_wait.py`、`terminal_backends/lifecycle.py`、`terminal_backends/sudo.py`、`terminal_backends/sudo_askpass.py`、`terminal_backends/sudo_password_note.py`、`terminal_backends/teardown_scope.py`、`terminal_backends/terminal_scope.py`、`terminal_backends/env_passthrough.py`、`terminal_backends/streams.py`、`pm/shell.py`、`hermes_cli/_subprocess_compat.py` | `terminal` 主入口与 local 后端、复合后台命令改写（`sudo.py:_rewrite_compound_background`；禁用交互密码弹窗）、Windows 隐藏窗标志与跨平台 `pid_exists_stdlib`（`_subprocess_compat.py`）。**必须做的三处就地适配**：(1) `terminal_backends/backends.py:13-19` 删除 `device`/`docker`/`modal`/`managed_modal`/`ssh`/`tools.managed_tool_gateway` 顶层导入，仅保留 `local` 分支；(2) `pm/shell.py:35-36` 移除顶层 `pm.paths`/`pm.lock` 导入，令 `_staged_bash()` 直接返回 `None`，完整保留 `windows_bash_candidates`、`posix_bash_candidates` 与 `_bash_starts`；(3) `terminal_backends/local.py:801` 的 `pm.environments` 由最小 shim 承接。 |
| **进程管理与跨崩溃恢复** | `tools/process_manage_tool.py`、`tools/process_registry_access.py`、`tools/process_registry_handoff.py`、`tools/process_registry_stdin.py`、`tools/process_registry_wait_policy.py`、`terminal_backends/process_registry.py`、`process_registry_checkpoint.py`、`process_registry_output_log.py`、`process_registry_env_log.py`、`process_registry_env_scope.py`、`process_registry_ownership.py`、`process_registry_results.py`、`process_registry_termination.py`、`process_registry_wait.py`、`process_registry_wsl.py`、`terminal_backends/pty_query_responder.py` | `process_manage` 全动作路由、活 PTY/stdin 管理与明确拒因、`processes.json` 检查点与 `logs/process-output/*.log/.exit` 持久化、等待时限（`process_registry_wait.py`）、Windows WSL 判定（`process_registry_wsl.py`）、PTY 查询应答。**必须做的两处就地适配**：(1) `process_registry.py:808-835` 非 PTY 管道分支恒开启 `open_output_log` + `record_exit_command`，不放在 `if use_pty:` 之前；`_pty_reader_loop` 旁路 tee 到 `.pty.log`；(2) `tools/process_registry_stdin.py:38-39` 仅在 `is_worker_process()` 为真时才返回非空原因，否则返 `""`。 |
| **预确认命令硬底线守卫** | `approval/gate.py`、`approval/floors.py`、`approval/provenance.py`、`approval/context.py`、`approval/detection/__init__.py` 及全部 24 个 `approval/detection/*.py`（`ansi_c.py`、`applescript.py`、`config_set.py`、`deny_projection.py`、`env_split.py`、`fetch_exec.py`、`git_options.py`、`grep_spans.py`、`hermes_store.py`、`home_fold.py`、`parser_budget.py`、`patterns.py`、`pipe_launchers.py`、`quoted_args.py`、`quoted_newlines.py`、`remote_vcs.py`、`self_repo_guard.py`、`shell_heredoc.py`、`shell_tokens.py`、`sudo_stdin.py`、`variation_selectors.py`、`windows_hardline.py`、`wmic.py`、`wrappers.py`） | 支撑 `terminal_tool(..., force=True)` 跳过弹窗后仍保留完整的命令硬底线与扫描不完整拒绝（含 Windows 硬底线检测）。**必须做的就地适配**：`approval/gate.py:41-44` 删除未使用的 `approval.gateway_wait`/`approval.prompt`/`approval.smart` 顶层导入（保留 `check_preconfirmed_command_guards` 与无通道 fail-closed 返回）。 |

**极薄宿主替代层（`packages/hermes_basic_tools/shims/`）**：每项对应具体的未拷贝 Hermes 模块与符号，全部保留 Windows 兼容：

1. `gateway/status.py`：直接搬入 Hermes `gateway/status.py:921-952` 的跨平台 `_pid_exists(pid)`（调用 `hermes_cli._subprocess_compat.pid_exists_stdlib` 与 POSIX 可选 `psutil` 僵尸检查）；`gateway/systemd_scope.py`、`gateway/bridged_env.py`、`gateway/session_context.py`（导出 `get_session_env` 返 `{}`）、`gateway/session_finite.py` 提供无网关空实现。
2. `agent/runtime_session_store.py`：提供 `is_worker_process() -> bool` 恒返 `False`（避免拖入 Hermes 网关会话库，同时确保不禁用 PTY）。
3. `agent/model_metadata.py`：提供 `CHARS_PER_TOKEN = 4`、`get_cached_context_length`、`get_model_context_length` 轻量实现（避免拖入 15 个 LLM 供应商元数据模块）。
4. `agent/completion_notices/rendering.py`：提供 `process_registry.py:35-36` 顶层导入的 4 个符号（`format_process_notification`、`heartbeat_output_tail`、`is_child_process_notification`、`should_surface_notification`）轻量实现，避免拖入 `agent.subagents`。
5. `agent/session_client_env.py`（`toolchain_environ() -> {}`）、`agent/runtime_scope.py`（`bind_profile_scope` 空上下文管理器，满足 `teardown_scope.py:19`）、`agent/secret_sources/registry.py`（`bootstrap_token_names() -> frozenset()`，满足 `local_env_policy.py:12` 而不拖入 `agent.provider_registry`）。
6. `persistence/__init__.py`：提供 `STORE_FAILURES = (OSError, ValueError)`（满足 `process_registry_results.py:15` 而不拖入 `persistence/*`）；`terminal_backends/credential_files.py`：提供空实现桩（满足 `tools/results.py` 懒导入而不拖入 `agent.provider_media` / `agent.skill_utils`）。
7. `hermes_constants.py` / `hermes_constants_scratch.py`：提供 `get_hermes_home()`、`get_process_hermes_home()`、`get_hermes_dir()`（统一指向 `<state_dir>`，默认 `~/.omni-butler/desktop-state/`，测试可覆盖环境变量）、`get_subprocess_home()`（返 `Path.home()`）、`get_default_hermes_root()`、`project_venv_dir()`、`named_profile_home()`、`hermes_home_key()` 与 scratch 时间戳辅助函数。
8. `hermes_yaml.py`：基于仓内已有 `PyYAML` 提供 `utils/files.py:20` 所需的最小 YAML 读写封装，不引入 `ruamel.yaml`。
9. `hermes_agent/compat/loaded_modules.py`：提供 `rebind_loaded_modules(...)` 空操作（满足 `approval/detection/__init__.py:27-29`，无需拖入 `finder.py`/`moves.py`）。
10. `tools/__init__.py`、`tools/registry.py`、`tools/toolsets.py`、`tools/connectors/__init__.py`、`tools/connectors/search.py`：
    - `tools/registry.py`：提供 `tool_error()`、`_bound_json_error_result()`、`_MAX_TOOL_ERROR_CHARS`（满足 `results.py:48`）以及含 `register(...)` 方法的最小 `registry` 对象（满足 `file_tools.py:1266, 1503-1526` 等导入期注册调用；产品真实单表注册表在 `backend/app/agents/tools/registry.py`）。
    - `tools/__init__.py`：导出 `check_file_requirements`（满足 `file_tools.py` `check_fn` 引用）。
    - `tools/toolsets.py`：导出 `_HERMES_CORE_TOOLS`（含六个基本工具）、`CLIENT_SURFACE_TOOLSETS`、`TOOLSET_SESSION_PLATFORMS`（满足 `deferral.py:33`）。
    - `tools/connectors/__init__.py` & `search.py`：导出 `CONNECTOR_BATCH_SENTINEL`、`is_connector_name`（返 `False`）及空连接器集合函数（满足 `deferral.py:38-40`）。
11. `hermes_cli` 轻量桩：`active_sessions._FileLock`（跨平台文件锁，POSIX `fcntl` + Windows `msvcrt`，供 `processes.json.lock` 使用）、`process_identity`（进程组跟踪，兼容 Windows）、`config`（导出 `get_hermes_home`、`cfg_get`、`get_config_path` 等）、`config_backend`（导出 `get_config_backend`、`ConfigBackendUnavailable`，满足 `approval/context.py:19` 与 `teardown_scope.py:21`）、`config_defaults` / `config_read_errors` / `profile_env` / `_startup_fast`；`pm/user_facing.py`（`user_facing_path` 原样透传 PATH）与 `pm/environments.py`（无 pm 虚拟环境时返空）。
12. `agent/i18n.py`（`t` 返原文）、`tools/skill_lock.py`、`tools/skill_manager_guards.py`、`utils/__init__.py`（导出 `env_var_enabled`、`is_truthy_value`，并从 `utils/files.py` 转导出 `atomic_json_write` 与 `unlink_files_older_than`）。

**清单完备性硬门（实测加载证明）**：在每个引入拷贝文件的切片（Slice 1、3、4、5）单测与 CI 中，启动一个**纯净 Python 子进程**（`PYTHONPATH` 仅设 `packages/hermes_basic_tools/vendor` + `packages/hermes_basic_tools/shims`，不挂载 Hermes 源码仓库），逐一 `importlib.import_module` 导入该切片已引入的全部拷贝模块并执行冒烟调用，用真实运行证明零缺失依赖、零未解析导入。

### 5.3 明确不拷贝的 Hermes 文件/片段及理由

| 不拷贝项（Hermes 路径/片段） | 理由 |
| --- | --- |
| 非 local 终端后端（`terminal_backends/docker.py`, `ssh.py`, `modal.py`, `daytona.py`, `singularity.py`, `vercel_sandbox.py`, `macos_open.py`, `device.py`, `managed_modal.py`, `tools/managed_tool_gateway.py`） | Omni-Butler 桌面端直接在用户本机执行，无远程容器/SSH/云沙箱调度。 |
| Hermes 交互审批传输与智能审批器（`approval/prompt.py`, `approval/gateway_wait.py`, `approval/smart.py`, `approval/human_wait.py`, `approval/yolo.py`, `agent/terminal_approval_batch.py`） | Omni-Butler 使用自己的产品确认卡与服务端 claim 状态机，不弹 Hermes CLI/网关弹窗，也没有 guardian LLM 与 `--yolo`。 |
| 异步完成通知、网关运行时与会话权威库（`agent/completion_notices/*`, `gateway/*` 完整运行时, `persistence/*`, `agent/runtime_session_store.py` 全文, `agent/subagents/*`） | Omni-Butler 无 Hermes 网关推送通道；所需符号已由 `shims/` 精确承接。 |
| 其余 Hermes 工具、LSP 诊断与 LLM 供应商元数据子树（Skills, MCP, Browser, `memory`, `todo_list`, `delegate_task`, `execute_code`, `cronjob_manage`, `vision`, `image_generation`, `tts`, `clarify`, `session_search`, `kanban`, `computer_use`, `connectors`, `agent/lsp/*`, `agent/model_metadata_*.py`） | 明确不在第一步范围内；`file_operations_lint.py` 保留 stdlib linter，LSP 分支懒导入失败自动跳过。 |
| 34 行历史搬迁转发 shim（`tools/file_tools_paths.py`, `tools/terminal_tool_backends.py`, `tools/terminal_tool_lifecycle.py`, `tools/terminal_tool_macos_open.py`, `tools/terminal_tool_sudo.py`, `tools/process_registry_awaiting.py`, `tools/tool_search.py`, `tools/checkpoint_manager.py`）及 `hermes_agent/compat/finder.py`/`moves.py` | Hermes 历史搬迁壳文件，直接拷贝实际目标模块即可。 |
| 编辑前 checkpoint（`agent/checkpoints/manager.py`） | 不在第一步范围，且 Hermes 对 `device="user"` 本身跳过它。 |
| `firecrawl-anydoc`、`ruamel.yaml`、`snowballstemmer` 与 `pm.ensure_import("doc-extract")` 自动安装路径 | 第一步不新增第三方解析/分词库，禁止工具运行时在用户机器后台执行 `pip`。 |
| `tools/file_tools.py:_patch_schema_overrides` 动态 V4A Schema 注入 | 仅针对 OpenAI 家族主模型优化；Omni-Butler 当前以基础 replace schema 统一对外暴露。 |

---

## 6. 连续分刀实施切片（每片独立可合入 `release`）

按 2026-11-19 连续分刀规则拆成 5 个可独立合入 `release` 的垂直切片，每片无前向跨片依赖、单独合入后主干立即可跑：

| 切片 | 核心改动 | 独立验收门 |
| --- | --- | --- |
| **Slice 1 (`bt-registry`)** | 合并 `registry.py`、`constitution.yaml`、`loop_round.py` 为 `ToolRow` 单表（含 `confirm="never"/"always"/"conditional"` 与 `pre_dispatch_refusal`）；搭建 `packages/hermes_basic_tools/{vendor,shims}` 首批文件：`arg_validation.py`、`arg_coercion.py`、`deferral.py`、`tool_search_catalog.py`（含 `snowballstemmer` stdlib 回退）及对应最小 shims（`tools/registry.py`、`tools/toolsets.py`、`tools/connectors/*`、`agent/model_metadata.py`、`hermes_cli/config*`）；消除散落的 `CONFIRM_ONLY`/`LOCAL_ACTIONS` 硬编码（本片暂仍保留旧桌面工具运行，零行为回归）。 | 全部现有后端单测通过 + 纯净子进程导入冒烟（Slice 1 首批模块）+ 单表/参数校验/0-deferred 静默单测通过。 |
| **Slice 2 (`bt-io-protocol`)** | Alembic `0027_desktop_tool_io.py`：扩充 `ck_tool_calls_state` 增加 `"awaiting_desktop"`、为 `ScheduleConfirmClaim` 加 `device_id`/`payload_json`/`result_text`、新建 `DesktopWorkItem` 表；扩展 `LocalRequest`；按 4.2 节改造确认校验与登记识别（**新旧分流过渡兼容**：对旧 `desktop.open`/`desktop.run` 在 `_reject_uninvoked`、`write_parts`、`_card_body`、`commit`/`finish` 与 `data-device-id`/`data-local-target`/`data-local-args` 渲染上保持原按显式 `device_id` 校验与零回归直到 Slice 4/5 下线；对新工具分支实现并单测：`_reject_uninvoked` 仅在用户 0 条有效桌面登记时报错、存在多条未作废历史登记时放行且不提前选设备、发卡摘要不含 `device_id` 且指纹仅含规范 `payload_json`、去 `local_target` 强检、闭合 `write_scope`、`commit`/`work/claim` 时认当前桌面程序带来的有效登记并绑定 `device_id`、`finish`/重复 `commit`/`work/reconcile`/`work/finish` 严格核对已绑定 `device_id` 并阻止对 `unknown` claim 重放 `kind="armed"`）；改造 `_one_pass`（新增 `awaiting_desktop` + `waiting_resource` 分支）、`resume.py:dispatch_task`（支持唤醒 `waiting_resource`）、`note_unknown`、`store_desktop_result`、`lookup_desktop_write`、`reconcile_parked_writes` 及只读领活接口 `/api/desktop/work/claim`、`/api/desktop/work/reconcile`、`/api/desktop/work/finish`；拷贝 `tools/results.py`、`session_rules/media.py`、`utils/files.py`、`utils/atomic_rename.py`、`utils/spill_safety.py`、`hermes_dir_acl.py`、`shims/hermes_yaml.py`；新增 `desktop/result_outbox.py`（`inflight` + `pending-results`）。 | 旧 `desktop.open`/`desktop.run` 仍可运行零回归 + 正常回传 + `waiting_resource` 唤醒测试 + 故障窗口 A/B/C（含 `work/claim` 后写 `inflight` 前崩溃的 `work/reconcile` 恢复、只读自动重做一次、变更不重做报失联）测试 + 重复 `commit`/`finish` 防双执行测试 + 多条未作废旧登记不阻断新工具分支测试 + 新工具摘要卡 DOM 不含大载荷测试通过。 |
| **Slice 3 (`bt-file-read-search`)** | 拷贝文件安全、脱敏、读追踪、只读/搜索模块与对应 shims；新增常驻 `desktop/tool_worker.py`（由 `desktop/main.js` 按非硬编码 Python 解析拉起，开启通道 B 只读领活线程与 `inflight`/`pending-results`/`file_state` 恢复）；新增 `desktop/path_guard.py`（空清单放行普通路径 + 非空清单强执）；在单表注册免确认的 `read_file` 与 `search_files`（本片暂不依赖尚未拷贝的 `process_registry_checkpoint.py`）。 | 纯净子进程导入冒烟（Slice 1–3 全模块）+ `read_file`/`search_files` 免确认领活端到端单测 + 空/非空白名单测试通过。 |
| **Slice 4 (`bt-file-write-patch`)** | 接入需确认的 `write_file` 与 `patch`（含 `file_state` 磁盘回水、模糊匹配、自动 lint、受保护文件 `AGENTS.md` 写拒绝）；同步改造 `ChatWindow.tsx`、`desktop/actions.js`、`desktop/preload.js`、`desktop/main.js` 使新工具确认卡不依赖 `data-device-id` 即可挂确认按钮，点击确认时由 `main.js` 直接发给常驻 `desktop/tool_worker.py` 并自动附带当前桌面程序自己的 `package-token` 与 `loadDeviceId()`（过渡期内仍保留 `desktop.run` 的旧通道直到 Slice 5 下线）；彻底移除 `desktop.open` 与旧打开探针；更新 `verification/desktop-open` 锚点。 | 写前读/防脏覆盖/跨重启回水/受保护文件写拒绝/V4A 白名单检查/无 `data-device-id` 新确认卡点击走 `tool_worker.py` 测试通过；旧 `desktop.open` 引用清零。 |
| **Slice 5 (`bt-terminal-process`)** | 拷贝终端、`local` 后端（清理 `backends.py` 非 local 导入）、`pm/shell.py`、`hermes_cli/_subprocess_compat.py`、`process_registry*` 与 `approval/*` 硬底线守卫；接入 `terminal`（`force=True` 跳过弹窗保留硬底线、前台与后台均确认）与 `process_manage`（`list`/`poll`/`log`/`wait` 免确认领活、`write`/`submit`/`close`/`kill` 走确认、`handoff` 直接拒绝不弹卡），并将二者加入新确认卡动作清单走 `tool_worker.py`；在 `desktop/tool_worker.py` 启动入口挂接 `process_registry.recover_from_checkpoint()`（首次启动也执行）；彻底删除 `desktop/confirm_local.py` 与 `desktop.run`；更新 `test_loop_job.py`（13 工具）与新 TLA+ 规约检查。 | 纯净子进程全量导入测试（全部拷贝模块 + 6 工具冒烟）+ 全套常驻 worker 跨确认/跨崩溃重启进程管理测试 + 大输出截断测试 + TLC 检验全绿；随后执行活体产品验收。 |

---

## 7. 测试、形式化验证与图示要求

### 7.1 必跑测试矩阵

1. **单表注册、分流策略与导入完备性测试**：
   - 13 个工具名均满足 provider 正则；`web_constraint="forbid"` 时精确剔除 `web`、`web_fetch` 留 11 个；6 个基本工具的 `visibility` 永远为 `"always"`。
   - 确认策略精确匹配：`read_file`、`search_files`、`process_manage(list|poll|log|wait)` 不弹确认卡走只读领活（`ToolCall.state="awaiting_desktop"`，`TaskRun.status="waiting_resource"`）；`write_file`、`patch`、`terminal`（含 `background=false` 与 `background=true`）、`process_manage(write|submit|close|kill)` 均弹确认卡；`process_manage(handoff)` 不弹卡直接返回 Hermes 原生拒绝 JSON。
   - 0 个 deferred 工具时不暴露 `tool_search`/`tool_describe`/`tool_call`；注入 1 个虚拟 deferred 工具时自动开启且六个基本工具仍保持直出。
   - `arg_validation`：缺必填参数直接返错误不建 claim、不入领活队列。
   - **纯净环境导入冒烟测试**：仅将 `packages/hermes_basic_tools/vendor` 与 `packages/hermes_basic_tools/shims` 加入 `PYTHONPATH`（无 Hermes 仓库），逐一导入清单中全部模块并跑通 6 工具最小调用，验证清单完整无缺。
2. **桌面登记识别、确认核验与安全守卫测试**：
   - 仅在桌面程序没有登记（库中 0 条有效记录或本地未带登记凭证）或者所带登记已作废/不属于当前用户时报错或拒绝；当同一用户库中存在 2 条及以上未作废的历史 `DesktopDevice`（模拟本机丢登录态后重新 `enroll`）时，六个新工具仍正常发卡、确认执行与免确认领活，服务端按当前运行桌面程序带来的登记派活并忽略旧登记；`PackageProof.device_id` 与请求 `device_id` 或已绑定 claim / `DesktopWorkItem` 的 `device_id` 不匹配时，`commit`/`finish`/`work/claim`/`work/reconcile`/`work/finish` 均拒绝。
   - 确认核验：不传 `local_target` 可正常通过；按 `confirm_token` 查记录并核对 `action`、电脑编号 `device_id` 与对应原请求的 `fingerprint`，篡改任一项均返回 409；执行参数严格来自服务端 `payload_json`；对已 `unknown` claim 重复 `commit` 不再返回 `kind="armed"`。
   - `desktop/path_guard.py` 与 Hermes 守卫按读/写精确对齐测试：
     - **空允许清单**：普通用户路径读写均放行；`read_file` 对 Hermes 读拦截目标（设备/proc、Hermes 凭据库、项目 `.env`）拒绝，对普通可读文件放行；`write_file`/`patch` 对系统关键目录（`/etc/hosts`）、密钥（`~/.ssh/id_rsa`、`.env`）以及受保护文件（`AGENTS.md`、`CLAUDE.md`、`SOUL.md`、`.cursorrules`、`.hermes/*`、`~/.ssh/config`、`~/.bashrc`）照旧拒绝。
     - **非空允许清单**：拦截绝对/相对/`~`/`..` 穿越、前缀碰撞（`/tmp/work` vs `/tmp/work2`）、白名单外符号链接、新建父目录逃逸及 V4A 多路径头。
   - `terminal` 经 `force=True` 跳过交互弹窗但仍被 `check_preconfirmed_command_guards` 拦住硬底线命令。
3. **参数、结果与三类故障恢复测试**：
   - 确认卡 DOM 与 `Message.schedule_card` 仅含摘要，不含 100KB `write_file.content`；`commit` 下发完整参数逐字节一致写入。
   - 真实输出回到 `ToolCall.result`（不再出现 `已写入：{request_id}`）；5MB 终端输出在包侧落盘 `<state_dir>/tool-outputs/` 返回 `<persisted-output>` 预览；敏感 token 经 `agent/redact.py` 脱敏。
   - 故障窗口 A：`finish_confirm` / `work/finish` 落库 `result_text` 后模拟崩溃，`lookup_desktop_write` 与 watchdog 巡检均恢复真实输出。
   - 故障窗口 B：`pending-results/{request_id}.json` 已落盘但回传 HTTP 丢包，服务端留在等待态不伪造结果；重启/重连补发幂等收敛到真实输出。
   - 故障窗口 C：磁盘仅有 `inflight/{request_id}.json` 而无结果文件时重启 worker：只读操作自动重做一次并回传真实输出；变更类操作不重做并回传明确失联提示。另验证“收到 `work/claim` 响应后、写 `inflight` 前崩溃”场景经重启 `work/reconcile` 归还队列一次且不并发双跑。
4. **常驻 worker 跨确认与跨崩溃进程测试**（不再包含已删除的旧短命确认进程测试）：
   - **PTY 交互全链路**：在常驻 `desktop/tool_worker.py` 内，确认 1 调 `terminal(background=true, pty=true)` 启动交互脚本 → 确认 2 调 `process_manage(action="submit")` 送输入 → 免确认调 `process_manage(action="log")` 与 `wait` 收到回显 → 确认 3 调 `process_manage(action="kill")` 结束。
   - **非 PTY 拒绝 stdin 测试**：确认 1 调 `terminal(background=true, pty=false)` 启动后台命令 → 确认 2 调 `process_manage(action="submit")`（及 `write`/`close`），验证返回 `{"status": "error", "error": ...}` 且提示改用 `pty=true` 重启（而非误报“隔离 worker 无法给伪终端”）。
   - **首次启动即抗崩溃 + 日志落盘恢复测试（非 PTY）**：worker 首次冷启动（无既有 `processes.json`）后启动 `terminal(background=true, pty=false)` 持续输出日志 → 强杀 `tool_worker.py` → 验证后台子进程**未**随 worker 一起死亡且持续写入 `logs/process-output/{session_id}.log` → 启动新 worker 后，免确认调 `process_manage(list|poll|log|wait)` 找回原进程并读到崩溃前后的完整日志，确认调 `kill` 正常终止；对该 `detached` 会话调 `submit` 返回 `{"status": "error", "error": ...}`（含 `"recovered after a restart"` 提示）。
   - **PID 复用防护**：篡改 checkpoint 中 `host_start_time` 后调 `kill`，确认绝不向无关进程发信号。
   - **跨重启 `file_state` 回水**：免确认 `read_file` → 杀并重启 worker → 外部进程改写文件 → 确认 `write_file` 触发过期覆盖拒绝。
5. **活体产品验收（延后执行）**：
   - 等 Slice 1–5 全部合入 `release` 后，起真实后端 + Electron 桌面端 + 真实模型做端到端验收。

### 7.2 形式化验证（TLA+ / TLC）与图示

旧的 `verification/desktop/check.py` 与 `verification/desktop-open/check.py` 锚定了将被删除的 `open_with_xdg`、`desktop/confirm_local.py` 与旧探针，须在 Slice 4–5 中替换并升级为两份 TLA+ 规约（配合 TLC 零错误通过及新源码锚点检查）：

1. **`verification/desktop/DesktopToolIO.tla`**：
   - 建模双通道（确认卡通道 `ScheduleConfirmClaim` + 只读主动领活通道 `DesktopWorkItem`）、`commit_local` 非重复武装、无重复租约派发、`inflight` 启动日志、`pending-results` 出站暂存、worker 崩溃与 watchdog 修复。
   - 必验不变式：`MutatingSingleExecution`（变更类请求至多执行一次 `perform`，重复 `commit` 与仅有 `inflight` 的崩溃恢复均绝不重做）、`ReadOnlyAtMostOneRetry`（只读请求仅在仅有 `inflight` 崩溃恢复时允许重做一次，且不会与服务端二次派发并发叠加）、`NoFabricatedOutput`（进入模型的 `ToolCall.result` 必来自真实回执或明确失联提示，绝不伪造成功）、`DeviceAffinity`（被确认或领取的任务只交给带来归属当前用户且未作废登记的运行中桌面程序，一旦 `commit` / `work/claim` 绑定 `device_id`，`finish` 与重复 `commit` 恒核对同一 `device_id`；遗留的未作废旧登记不阻断执行）、`BasicToolsAlwaysVisible`（六个基本工具永不在 deferred 集合内）。
   - 活性属性：`CrashRecoveryLiveness`（在 `pending-results`、`inflight` 或已落库 `result_text` 状态下，经重启或修复最终收敛）。
2. **`verification/desktop/ProcessLifecycle.tla`**：
   - 建模后台进程在 `pty=true/false`、`live/detached`、非 PTY 启动即写 `output_log`、worker 崩溃重启（`_jobs_outlive_host=TRUE`）与 `host_start_time` 校验下的状态迁移。
   - 必验不变式：`NonPtySurvivesWorkerCrash`（`pty=FALSE` 后台进程在 worker 崩溃时不连带终止且持续写 `output_log`）、`NonPtyOutputPersistedFromStart`（崩溃前后输出均可从 `output_log` 读回）、`StdinRequiresLivePty`（仅 `pty=TRUE ∧ attached="live"` 允许 `write`/`submit`/`close`，其余必返 `status="error"`）、`NoPidReuseKill`（`startTimeMatch=FALSE` 绝不发信号）。
3. **实施 PR 需配三张 Mermaid 图**：
   - 图 1：双通道端到端时序图（确认卡通道与只读主动领活通道，含 `inflight` → `pending-results` → 服务端落库及故障窗口 A/B/C 分支）。
   - 图 2：`ScheduleConfirmClaim` / `DesktopWorkItem` × `ToolCall` × `inflight` × `pending-results` 联合状态机图。
   - 图 3：后台进程生命周期图（`pty=false` 日志流会话跨 worker 崩溃转入 `detached` 收养态，与 `pty=true` 活交互会话在 worker 存活期跨确认交互及崩溃后的终止边界）。

---

## 8. 后续阶段延伸议题（第一步不阻塞）

原两项关键开放决策（空目录白名单策略、只读观测免确认）均已拍板并合入正文。以下事项留待第一步合完后再行讨论，不阻塞当前实施：

1. **受保护文件的高危双态确认卡**：是否通过独立高危告警确认样式允许写入 `AGENTS.md`、`~/.ssh/config` 或 shell rc（第一步保持 Hermes 原生 fail-closed 拒绝）。
2. **终端命令体 OS 级目录沙箱**：是否引入 Landlock / bubblewrap（Linux）或 Seatbelt（macOS）对 `terminal` 命令体访问路径做内核级隔离。
3. **在用户屏幕打开文件的专用工具**：若下线 `desktop.open` 后确有高频产品需求，是否在后续步骤作为独立小工具重新引入。
4. **Windows 桌面端移植**：在第一步全部合入后，按 4.9 节约束推进 Windows 桌面端启动脚本、PyWinPTY 打包与 stdio UTF-8 初始化。
