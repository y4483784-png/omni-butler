# Omni-Butler 基本工具第一步实施计划

- **日期**：2026-12-15
- **基线提交**：Omni-Butler `release` (`40c60c3`)
- **上游参照**：`NousResearch/hermes-agent` 提交 `b8fc393c2430d8dd4d9faa051d0696919653a320`
- **本 PR 状态**：仅含本计划文档，保持未合并，等操作者确认后再决定是否合并。后续代码实施 PR 遵循 2026-11-19 连续分刀规则（`docs/envisioned-product/2026-11-19/plan.md:41-42`，父代理审查通过后可直接合并切片，无需每次再问操作者）。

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

保留共用的桌面确认卡机制，把分裂的工具注册合进一张表，补齐真实参数与真实输出的端到端链路，接入大结果截断落盘与预览，并为后续外部工具预留 `tool_search` 设计（永不隐藏这六个基本工具）。

### 1.2 源头规则（硬约束）

- **拷贝优先，就地适配**：后续实施窗口必须直接打开 `NousResearch/hermes-agent@b8fc393c2430d8dd4d9faa051d0696919653a320` 的源文件拷贝进仓库并就地适配，不得凭本计划转述重写。
- **源码优先于计划**：若本计划中的参数名、阈值、错误格式或内部细节与该 Hermes 提交的源码不一致，**以 Hermes 源码为准**。
- **克制裁剪**：只剔除确实无法搬进本产品的部分，并在第 5.3 节逐项登记理由，不夸大“不能拷贝”。

### 1.3 明确不做的范围

- Skills、MCP、Browser、Hermes 其余核心工具（`memory`、`todo_list`、`delegate_task`、`execute_code`、`cronjob_manage`、`vision_analyze`、`image_generate`、`text_to_speech`、`clarify`、`session_search`、`kanban_*`、`computer_use`、`manage_connections`）。
- 编辑前 checkpoint（`agent/checkpoints/manager.py`）。Hermes 自身对 `device="user"` 已跳过本地 checkpoint（`agent/tool_executor.py:1057-1058`），且六个工具函数本身不直接调用 checkpoint。
- 安全限权最终产品策略（保留在开放决策中，本文仅讲清目录白名单的强执机制）。
- 活体产品验收（等全部实施切片合完后再统一执行）。

### 1.4 显式产品能力损失：`desktop.open` 下线

删除 `desktop.open` 会直接失去“用操作系统默认 GUI 应用在用户屏幕上打开文件（`xdg-open`）”的能力。`read_file` 只把文本内容读回给模型，不会在用户屏幕上弹出文件窗口。若后续产品仍需要“在用户屏幕上打开文件”，须在后续步骤作为独立小工具重新引入，或由用户确认后经 `terminal` 显式执行（如 `xdg-open` / `open`），不可默认 `read_file` 替代了该体验。

---

## 2. 仓库现状盘点（`release` `40c60c3`）

### 2.1 工具注册分裂在两处

| 位置 | 当前内容 | 问题 |
| --- | --- | --- |
| `backend/app/agents/harness/constitution.yaml:84-90` | `omni.allowed_tools` 仅列 5 个工具：`kb`、`web`、`web_fetch`、`calendar`、`sandbox`（全 `tool_effect: read`） | 不含需要确认的工具与本地工具 |
| `backend/app/agents/tools/registry.py:13-44` | `ToolSpec(name, risk, execute, effect, description, local, parameters)`；`ensure_builtin_tools()` 只注册上述 5 个 | 无法表达 `runner`、确认策略、`visibility`、`device_bound` |
| `backend/app/services/loop_round.py:40-74, 247-285` | `CONFIRM_ONLY = ("mail.send", "errand.place", "desktop.open", "desktop.run")`；`_MODEL_TOOL_NAMES` 点转下划线；`job_tools()` 拼装两处工具并对 `CONFIRM_ONLY` 写死一句描述和空 `{"type": "object"}` schema；`claim_call()` 硬编码判断 `CONFIRM_ONLY` 与 `_CALENDAR_WRITES` | 工具名、描述、参数 schema、确认开关散落在多个元组和字典中 |
| `backend/tests/test_loop_job.py:300-315, 880-901` | 锁死 9 个模型可见工具名（`kb`, `web`, `web_fetch`, `calendar`, `sandbox`, `mail_send`, `errand_place`, `desktop_open`, `desktop_run`） | 替换后需更新为 13 个工具名（禁网模式 11 个） |
| `backend/tests/test_tool_contract.py:620-627` | 断言注册表里的 5 个内置工具全是 `effect == "read"` | 单表合并后需按 `runner`/`effect` 更新契约测试 |

### 2.2 确认卡、设备绑定与结果丢弃链条

当前桌面链路不仅只认 `desktop.open` 和 `desktop.run`，而且**会把模型参数裁切、把真实执行输出全部丢掉**：

1. **参数被裁切且塞进 DOM**：
   - `backend/app/services/schedule_confirm.py:40-41, 97-104, 166-168`：`_ACTIONS` 只有 `desktop.open`/`desktop.run`；`write_parts()` 只提取 `device_id`、`local_target`、`local_args`；`write_scope()` 靠 `"local_target" in parts` 返回 `desktop:user:{user_id}`。
   - `backend/app/services/loop_round.py:1468-1523`（`_card_body`）与 `:1551-1571`（`_stored_arguments`）：只对 `{"desktop.open", "desktop.run"}` 生成 `mode="desktop"` 确认卡，并把 `local_target`/`local_args` 写进 `Message.schedule_card`。
   - `frontend/src/components/ChatWindow.tsx:378-389` 与 `desktop/preload.js:44-60`：把参数全部放进 HTML `data-*` 属性，点击确认时从 DOM 读回再发给服务端。若迁移到 `write_file`（几十 KB 文件内容）或 `patch`，DOM 传参会撑爆前端与 SSE 并泄露大段正文。
2. **设备绑定只覆盖旧两项**：
   - `backend/app/tasks/job.py:735-743`（`_reject_uninvoked`）只对 `{"desktop.open", "desktop.run"}` 检查 `device_id` 是否为当前用户的存活 `DesktopDevice`。
   - `backend/app/services/local_action.py:39, 90-123`：`LOCAL_ACTIONS = ("desktop.open", "desktop.run")`；`parse_local_action()` 拒绝其他工具名。
3. **真实输出在四个环节被丢弃或伪造**：
   - `desktop/executor.py:6-24`：`perform()` 只返回 `bool`，`run_argv()` 调 `subprocess.run(..., check=False)` 不采集 stdout/stderr。
   - `desktop/confirm_local.py:37-54`：调 `/api/desktop/finish` 时不发输出字段。
   - `backend/app/api/desktop.py:56-65`：`LocalRequest` 设了 `ConfigDict(extra="ignore")` 且只有 7 个字段，任何工具参数字典或执行结果都会被静默丢弃。
   - `backend/app/services/local_action.py:247-282, 299-351`（`finish_local` / `_resume_same_job`）不接收结果；`backend/app/services/loop_round.py:704-725`（`store_desktop_result`）写死 `text = f"已写入：{request_id}"`；`lookup_desktop_write`（`:727-794`）和 `reconcile_parked_writes`（`:942-1050`，由 `backend/app/tasks/watchdog.py:104-108` 调用）也只认 `claim.status == "written"` 后写入 `已写入：{marker}`，而 `ScheduleConfirmClaim`（`backend/app/models/models.py:90-117`）既无参数载荷列也无结果正文列。
   - `backend/app/tasks/job.py:654-657` 与 `loop_round.py:892-894`（`note_unknown`）、`:985` 硬编码了 `{"desktop.open", "desktop.run"}`。
4. **每次确认新起短命子进程**：
   - `desktop/main.js:129-176` 每次 `desktop-propose` / `desktop-confirm` 都新 `spawn("python3", ["-m", "desktop.confirm_local", ...])`（`PYTHONPATH` 指向仓库根），执行完立刻退出。这会导致内存态进程注册表、PTY 和 stdin 管道在确认结束瞬间消失。
   - `desktop/actions.js:1` 硬编码 `["desktop.open", "desktop.run"]`；`desktop/preload.js:3-30` 硬编码“打开测试文件 / 运行测试程序”两个探针按钮。
5. **面权限与验证锚点**：
   - `backend/app/agents/harness/surface.py:20-23`（`local_tool_denial`）、`gateway.py:182-199` 与 `desktop_channel.py:13-66`（`PackageProof`）保证本地工具不能从 Web 面直接执行。
   - `verification/desktop/Desktop.tla` + `check.py` 与 `verification/desktop-open/DesktopOpen.tla` + `check.py` 存在源码字符串锚点（如 `def open_with_xdg`、`打开测试文件`、`if not perform(`），替换旧工具时必须同步升级。
   - 当前最新数据库迁移为 `backend/alembic/versions/0026_call_owner.py`。

---

## 3. 第一步新增/替换与 Hermes 源码映射

### 3.1 模型可见工具清单变化

模型每轮可见工具从 9 个变为 **13 个**（`web_constraint == "forbid"` 时去掉 `web` 和 `web_fetch`，为 **11 个**）：

- **保留（7 个）**：`kb`、`web`、`web_fetch`、`calendar`、`sandbox`、`mail_send`（内部 `mail.send`）、`errand_place`（内部 `errand.place`）。
- **删除（2 个）**：`desktop_open`（`desktop.open`）、`desktop_run`（`desktop.run`）。
- **新增（6 个，内部名与模型名一致，无点号）**：`read_file`、`write_file`、`patch`、`search_files`、`terminal`、`process_manage`。

### 3.2 六个工具与 Hermes `b8fc393c` 精确映射

| 工具名 | Hermes Schema 位置 | Hermes 主实现位置 | 核心依赖模块 |
| --- | --- | --- | --- |
| `read_file` | `tools/file_tools.py:1274` (`READ_FILE_SCHEMA`) | `tools/file_tools.py:668` (`read_file_tool`) | `file_operations.py`, `file_operations_common.py`, `file_operations_native.py`, `file_tools_read_tracking.py`, `file_state.py`, `read_extract.py`, `binary_extensions.py`, `agent/file_safety.py`, `agent/redact.py` |
| `write_file` | `tools/file_tools.py:1296` (`WRITE_FILE_SCHEMA`) | `tools/file_tools.py:930` (`write_file_tool`) | `file_tools_write_guards.py`, `file_tools_read_tracking.py`, `file_operations_lint.py`, `file_operations.py`, `file_state.py`, `agent/file_safety.py`, `utils/path_safety.py` |
| `patch` | `tools/file_tools.py:1314` (`PATCH_SCHEMA`) | `tools/file_tools.py:1026` (`patch_tool`) | `fuzzy_match.py`, `patch_parser.py`, `file_tools_write_guards.py`, `file_tools_read_tracking.py`, `file_operations_lint.py`, `file_state.py` |
| `search_files` | `tools/file_tools.py:1403` (`SEARCH_FILES_SCHEMA`) | `tools/file_tools.py:1125` (`search_tool`) | `file_operations_search.py`, `agent/search_policy.py`, `agent/file_safety.py`, `agent/redact.py` |
| `terminal` | `tools/terminal_tool.py:1800` (`TERMINAL_SCHEMA`) | `tools/terminal_tool.py:1655` (`terminal_tool`) | `terminal_tool_background.py`, `terminal_tool_guards.py`, `terminal_tool_result.py`, `terminal_hints.py`, `terminal_backends/environment*.py`, `terminal_backends/local*.py`, `approval/gate.py` (`check_preconfirmed_command_guards`), `approval/floors.py`, `approval/detection/*` |
| `process_manage` | `tools/process_manage_tool.py:10` (`PROCESS_SCHEMA`) | `tools/process_manage_tool.py:86` (`_handle_process`) | `terminal_backends/process_registry*.py`, `tools/process_registry_access.py`, `tools/process_registry_stdin.py`, `tools/process_registry_wait_policy.py`, `tools/process_registry_handoff.py`, `terminal_backends/fd_wait.py` |

### 3.3 澄清两个容易误判的“能不能拷贝”点

1. **终端后端无需另写**：Hermes 默认终端后端就是 `local`（`terminal_backends/local.py` + `terminal_backends/environment.py`）。第一步直接拷贝并固定走 `local` 后端即可，不需要重写执行器。
2. **读追踪键无需另造**：在无 hosted scope（`current_sandbox_key()` 为空）时，Hermes 的 `_PerAgentTracker`（`tools/file_tools_read_tracking.py:37-65`）本身直接以 `task_id` 作键。Omni-Butler 直接把 `TaskRun.id` 序列化为 `task_id` 传入即可；需要额外补的只是跨重启落盘回水，而不是推翻 tracker 结构。

### 3.4 “先拷贝再改”带来的范围放大（明确 IN 与 OUT）

直接适配 Hermes 源码会自然带出比最小简报更宽的能力，下文明确划定哪些保留（IN）、哪些裁剪或不暴露（OUT）：

| 工具/特性 | 范围判定 | 具体边界与理由 |
| --- | --- | --- |
| `patch` 模糊匹配（`tools/fuzzy_match.py`） | **IN** | 策略 1 为精确匹配，失败时按空白/缩进级联回退，保留原文件避免魔改 `patch_replace`。 |
| `patch` V4A 多文件格式（`tools/patch_parser.py`） | **Schema OUT / 解析器保留** | 发给模型的 `PATCH_SCHEMA` 仅保留 Hermes 基础的 replace 形态（`path`, `old_string`, `new_string`, `replace_all`），**不拷贝** `_patch_schema_overrides` 的 OpenAI 专用动态 V4A 注入。底层保留 `patch_parser.py` 不拆代码，但 `desktop/path_guard.py` 必须同时校验 `_collect_v4a_header_paths` 抽出的全部路径（若开启目录白名单，或直接拒绝非 schema 的顶层 `patch` 参数）防止绕过。 |
| `process_manage` 9 动作 vs 最小 4 动作（`log`/`wait`/`submit`/`kill`） | **8 动作 IN / `handoff` OUT（保留错误返回）** | 拷贝 `PROCESS_SCHEMA` 会带入 9 个枚举动作：`list`、`poll`、`log`、`wait`、`kill`、`write`、`submit`、`close`、`handoff`。前 8 个均在常驻 worker 上完整工作（重收养后 `list`/`poll`/`log`/`wait`/`kill` 可用，`write`/`submit`/`close` 返回 `stdin_unavailable`）。`handoff` 留在 schema 与路由中但不接入子代理系统，调用时返回 Hermes 原生拒绝错误，避免分叉 `PROCESS_SCHEMA`。 |
| `write_file` / `patch` 自动语法检查（`file_operations_lint.py`） | **IN** | 仅使用 Python 标准库与本机可选 linter（无则跳过），提升写入反馈质量且零新增依赖。 |
| `read_file` 文档提取（`tools/read_extract.py`） | **stdlib IN / `anydoc` OUT** | `.ipynb`、`.docx`、`.xlsx`、`.db`、`.sqlite`、`.sqlite3` 纯标准库直接可用。PDF/旧 Office/EPUB 依赖外部 `firecrawl-anydoc`，第一步不加该依赖；因本仓库无 Hermes `pm` 模块，`_anydoc()` 首次导入即捕获 `ImportError` 并缓存返回 `None`，不会联网调用 `pip`，自动回退到二进制文件拒读提示。 |
| `terminal` 超时转后台与 `&` 自动转后台 | **IN** | 前台默认 180s、上限 `FOREGROUND_MAX_TIMEOUT = 600`（超过自动转为受管后台进程）；前台超时杀进程树、返回退出码 `124` + 部分输出 + `hermes_timed_out: True`（`terminal_backends/environment.py:565-572`）。 |
| `terminal` 异步推送（`notify`/`watch_patterns`/`heartbeat`） | **OUT（原生降级）** | Omni-Butler 无 Hermes 网关主动推送通道；`async_delivery_supported()` 返回 `False` 时，Hermes 自身 `_apply_async_support` 已自动降级并附带 `notify_unsupported` 提示，无需删参数。 |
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
    effect: Literal["read", "write"]   # 对齐 harness 宪法策略；6 个 package 工具按写/执行安全级别纳入审计
    confirm: Literal["never", "always", "conditional"]
    visibility: Literal["always", "deferred"]
    device_bound: bool                 # 6 个 package 工具全为 True
    execute: Callable[..., Any] | None # 仅 runner="server" 持有；runner="package" 为 None
    confirm_predicate: Callable[[dict[str, Any]], bool] | None = None  # 仅 calendar 等 conditional 使用
```

单一数据源派生规则：

- `LOCAL_ACTIONS`、`CONFIRM_ONLY`、`schedule_confirm._ACTIONS`、`job_tools()`、`claim_call()`、`is_device_bound()` 全部从单表查询，删除散落在 `loop_round.py`、`local_action.py`、`schedule_confirm.py`、`job.py` 的硬编码工具名集合。
- **确认附着规则**：在开放决策未拍板前，六个基本工具全部设 `confirm="always"`、`runner="package"`、`device_bound=True`、`visibility="always"`。
- **表面隔离不变**：所有 `runner="package"` 行等价于旧 `local=True`，`gateway.invoke()` 在 Web 面上仍经 `local_tool_denial` 拒绝执行。
- **参数校验提前到发卡前**：在 `save_turn` / `_reject_uninvoked` 阶段，直接调用拷贝的 `tools/arg_validation.py`（`check_tool_args` + `flag_unknown_args`）。缺必填字段（例如 `write_file` 缺 `content`）直接落 `ToolCall.state="result"` 返回错误 JSON 给模型，不建 `ScheduleConfirmClaim`，不向用户弹废卡。

### 4.2 六个新工具的设备绑定

Hermes 六个工具的原始 JSON Schema 均不包含 `device_id`，**不修改**这六个 Schema 来要求模型填整数设备 ID。改为服务端绑定并在全链路强检：

1. **绑定来源（在 `_reject_uninvoked` / `open_cards` 阶段解析 `device_id`）**：
   - 若请求来自桌面通道并携带已校验的 `PackageProof`，优先绑定 `proof.device_id`（需为该用户当前未吊销设备）。
   - 否则查询该用户当前存活的 `DesktopDevice`（`revoked_at IS NULL`，`backend/app/services/desktop_devices.py`）：
     - **0 台存活设备**：直接返回工具错误（提示先配对桌面端），不开确认卡。
     - **1 台存活设备**：自动绑定该 `device_id`。
     - **多台存活设备且无会话绑定的桌面通道设备**：返回工具错误（提示在目标设备桌面端发起或指定设备），绝不随机挑一台设备执行。
2. **全链路强制核验（全部改用单表 `row.device_bound`，覆盖全部 6 个工具）**：
   - `backend/app/tasks/job.py:_reject_uninvoked`：确认每个 `device_bound` 调用都解析出有效且存活的 `device_id`。
   - `backend/app/services/schedule_confirm.py:write_parts`：把 `device_id` 与规范化完整 `arguments` 一起纳入 `write_fingerprint`，`write_scope` 返回 `f"desktop:user:{user_id}"`。
   - `backend/app/services/loop_round.py:_card_body`：把 `device_id` 与 `device_label` 写入确认卡。
   - `backend/app/services/local_action.py:propose_local / commit_local / finish_local`：`_require_proof(proof, claim.device_id)` + `_live_label(db, user_id, claim.device_id)` 核验执行包持有该设备的有效 token 且设备未吊销。
   - `desktop/executor.py`：执行前核对 armed license 的 `device_id == enrolled_device_id`。

### 4.3 确认前参数存放、确认后结果回传与 `finish` 丢失修复

这是解决当前桌面链路“裁参数、丢结果、恢复时写死已写入”的核心数据模型变更。

#### 数据库变更（Alembic 迁移 `0027_desktop_tool_io.py`）

在 `ScheduleConfirmClaim`（`backend/app/models/models.py:90-117`）新增三个可空列：

- `device_id: Integer | None`（绑定的 `DesktopDevice.id`）
- `payload_json: Text | None`（确认前持久化的完整规范化工具参数 JSON，供服务端在 `commit` 时下发给已认证桌面包）
- `result_text: Text | None`（确认执行后持久化的真实工具输出正文，供正常路径与全部修复路径读取）

#### 端到端数据流

1. **确认前（完整参数不进 DOM）**：
   - `save_turn` 将通过 `arg_validation` 的完整工具参数存入 `ToolCall.arguments`（不再被旧 `write_parts` 截成 `local_target`/`local_args`）。
   - `open_cards`（及桌面探针 `propose_local`）计算完整 `{action, device_id, arguments}` 的 `fingerprint`，将完整参数写入 `ScheduleConfirmClaim.payload_json`、`device_id` 写入 `ScheduleConfirmClaim.device_id`。
   - 写给前端的 `Message.schedule_card` 与 `ChatWindow.tsx` DOM **只放元数据与短摘要**：`mode="desktop"`、`confirm_token`、`action`、`device_id`、`device_label`、`fingerprint`、`summary`（例如路径、起止行、内容字节数、命令前 200 字符），严禁把 `write_file.content` 或大段 `patch` 塞进 DOM 属性。
2. **确认提交（`POST /api/desktop/commit`）**：
   - `LocalRequest`（`backend/app/api/desktop.py:56-65`）移除对扩展字段的静默丢失，显式声明：
     - `arguments: dict[str, Any] | None = None`（仅 `propose` 探针场景使用）
     - `fingerprint: str | None = None`（`commit` 时与 `claim.fingerprint` 核对）
     - `tool_result: str | None = None`（`finish` 时回传真实工具输出）
   - 桌面端点击确认时仅发 `{ confirm_token, action, device_id, fingerprint }`。`commit_local` 核验 `PackageProof`、claim 归属、`action`、`device_id`、`fingerprint` 后，置 `status="unknown"` 并生成 `remote_request_id`，在 **armed license** 中下发完整执行包：`{ kind: "armed", request_id, task_id, tool_call_id, action, device_id, device_label, arguments }`（`arguments` 直接取自 `ScheduleConfirmClaim.payload_json`）。
3. **执行、落盘与回传（`POST /api/desktop/finish`）**：
   - 桌面常驻 worker 执行拷贝的 Hermes 工具函数，拿到真实字符串输出（若抛异常也封装为 `tool_error(...)` JSON 字符串，确保任何执行都有可回传结果）。
   - 在包侧运行 `agent/redact.py` 脱敏与 `tools/results.py:maybe_persist_tool_result` 截断落盘（见 4.6 节），得到受控大小的 `tool_result`。
   - **发送 HTTP 前先写本地回执暂存**：以原子写入创建 `<state_dir>/pending-results/{request_id}.json`（0600 权限，含 `confirm_token`, `request_id`, `action`, `device_id`, `tool_result`）。
   - 发送 `POST /api/desktop/finish` 携带 `request_id` 与 `tool_result`。
   - 服务端 `finish_local` → `finish_confirm(..., result_text=tool_result)` 在**同一数据库事务**内把 `claim.status = "written"` 且写入 `claim.result_text`（服务端再做一次长度硬顶如 128 KB 兜底与脱敏）。
   - `_resume_same_job` 调用 `store_desktop_result(..., result_text=claim.result_text)`，将真实输出写入 `ToolCall.result` 并唤醒任务把结果送回模型。收到 HTTP 200 后，桌面包删除 `pending-results/{request_id}.json`。
4. **`finish` 缺失或半路崩溃的修复路径**：
   - **故障窗口 A（`finish_confirm` 已落库 `written`，但 `_resume_same_job` 崩溃/丢单）**：`claim.result_text` 已随 `written` 同事务持久化。`lookup_desktop_write`（`job.py:654` → `loop_round.py:727`）与 watchdog 调用的 `reconcile_parked_writes`（`loop_round.py:942`）均直接读取 `claim.result_text` 写回 `ToolCall.result`（仅当历史旧行 `result_text is None` 时才退回 `已写入：{marker}`）。
   - **故障窗口 B（桌面端执行完 `perform`，但 `POST /api/desktop/finish` 因断网或进程崩溃未送达服务端）**：
     - 服务端此时 `claim.status == "unknown"`、`claim.result_text is None`。`lookup_desktop_write`、`note_unknown`（`loop_round.py:892`）与 `reconcile_parked_writes`（`:985`）对所有 `LOCAL_ACTIONS` 保持原状（留在 `waiting_person`，**绝不**伪造 `已写入：{request_id}`，**绝不**提前写 `结果未知`，**绝不**二次下发 armed license 导致重复执行）。
     - 桌面端在重连或重启时扫描 `<state_dir>/pending-results/*.json`，按原 `request_id` 幂等补发 `POST /api/desktop/finish`。服务端对 `status == "written"` 且 `remote_request_id == request_id` 的重复 `finish` 幂等返回 200，不重复执行。

### 4.4 跨确认的后台进程与跨重启文件状态

#### 问题根因

当前 `desktop/main.js:129-176` 每次点击确认都会新启一个 `python3 -m desktop.confirm_local` 子进程并在结束后退出。对 Hermes 源码的核实表明：

- `terminal_backends/process_registry_checkpoint.py` 把后台进程持久化到 `processes.json`（含 `pid`、`host_start_time`、`output_log`、`owner_task_id`），`recover_from_checkpoint()` 能跨进程重收养为 `detached=True` 会话；`terminal_backends/process_registry_output_log.py`（`worker_output_log`）把 stdout/stderr 落盘到 `logs/process-output/{session_id}.log` 并在退出时由 shell trap 写 `{session_id}.exit`。
- **但关键限制在于 stdin 与 PTY**：重收养后的 `detached=True` 会话没有 `Popen.stdin` 或 PTY master fd（`terminal_backends/process_registry.py:1866-1905`、`tools/process_registry_stdin.py:58-69`），且 `worker_output_log` 模式会禁用 PTY（`process_registry.py:790`）。若每次确认都退出 Python 进程，后续确认里的 `list`/`poll`/`log`/`wait`/`kill` 可以靠文件恢复，但 **`write`/`submit`/`close`（stdin 交互）必然全部报 `stdin_unavailable`**。

#### 双层方案（兼顾完整 stdin 交互与进程崩溃恢复）

1. **第一层（常态）：Electron `desktop/main.js` 托管一个常驻本地 Python worker（`desktop/tool_worker.py`）**
   - `main.js` 启动时（或首次确认时懒启动）拉起单个 `python3 -m desktop.tool_worker`，通过私有 stdin/stdout JSON-RPC 管道与 `main.js` 通信，替代每次确认新 `spawn` `confirm_local`。
   - `tool_worker.py` 在内存中长期持有 Hermes 原生 `process_registry` 单例（保留所有后台进程的活 `Popen.stdin` 与 PTY master fd）、`_read_tracker` 与 `FileStateRegistry`。
   - 后续确认对同一任务早先启动的后台进程执行 `process_manage(action=log|wait|write|submit|close|kill|poll|list)` 时，直接命中内存活会话：**`log`/`wait`/`kill` 与 `write`/`submit`/`close` 全部原生可用**。
   - 同时保留 `desktop/confirm_local.py` 作为 CLI 入口封装（可转发给 worker 或在测试中独立运行），降低单测与调试门槛。
2. **第二层（崩溃与 Electron 重启兜底）：开启 Hermes 原生磁盘持久化**
   - `process_registry_checkpoint.py` 每次变更后台进程表时原子写 `<state_dir>/processes.json`，并且后台进程输出持续落盘到 `<state_dir>/logs/process-output/{session_id}.log`（及 `.exit`）。
   - 若 `tool_worker.py` 崩溃被 `main.js` 自动拉起，或整个 Electron 应用重启，新 worker 启动时调用 `process_registry.recover_from_checkpoint()`：校验 `pid + host_start_time` 防 PID 复用后，将仍在运行的子进程收养为 `detached=True`。
   - 跨重启后，`process_manage` 的 `list`、`poll`、`log`、`wait`、`kill` 仍能按 `session_id` 找到原进程、读取完整日志、等待退出或终止进程；仅当对已失去管道的 `detached` 会话调用 `write`/`submit`/`close` 时，返回 Hermes 原生明确的 `stdin_unavailable` 错误（绝不假成功或挂死）。
3. **跨重启文件状态回水**：
   - 每次 `read_file`、`write_file`、`patch` 执行完，将当前 `task_id` 在 `_read_tracker`（`read_timestamps`、`read_coverage`、`full_write_baselines`、`blind_patches`）与 `FileStateRegistry` 中的轻量元数据原子写到 `<state_dir>/file-state/{task_id}.json`；worker 重启后按 `task_id` 懒加载回水，确保“先读后写”和“防脏覆盖”守卫在崩溃重启后不失效。

### 4.5 跳过 Hermes 审批弹窗后，受保护文件与命令守卫策略

Hermes 的写/执行安全分三层，本计划明确每一层在产品确认卡之后的行为：

| 守卫层级 | Hermes 源码位置 | 覆盖目标 | 第一步策略（明确判定） |
| --- | --- | --- | --- |
| **1. 硬拒绝层** | `tools/file_tools_write_guards.py:118-163` (`_check_sensitive_path`)、`agent/file_safety.py` (`get_write_denied_error`)、`approval/gate.py:1466-1474` (`check_preconfirmed_command_guards`) | `/etc/`、`/boot/`、`/dev/`、`docker.sock`、SSH 私钥、`authorized_keys`、`.env`、过期覆盖、二进制误写、终端硬底线命令与扫描未完成命令 | **继续拒绝**。产品确认卡不覆盖硬拒绝底线。 |
| **2. 终端危险命令审批弹窗** | `tools/terminal_tool.py:1268-1279` | 需人确认的普通危险 shell 命令 | **跳过 Hermes 交互弹窗**。因用户已在产品确认卡上确认过本次命令，桌面包调用 `terminal_tool(..., force=True)`，跳过 Hermes CLI/网关审批弹窗，同时保留 `check_preconfirmed_command_guards` 底线检查。 |
| **3. 受保护指令文件与启动/SSH 配置文件** | `tools/file_tools_write_guards.py:270-363` (`_check_protected_instruction_write`)、`:375-429` (`_check_approval_required_write`) | `AGENTS.md`、`CLAUDE.md`、`SOUL.md`、`.cursorrules`、项目 `.hermes/*`；以及 `~/.ssh/config`、`.bashrc`、`.zshrc`、`.profile`、`.bash_profile`、`.zprofile` | **第一步保持拒绝（fail-closed）**。不给 Hermes 注入自动放行回调；无独立高危审批通道时沿用 Hermes 原生拒绝返回（`BLOCKED: ...`）。理由：通用确认卡目前没有区分“普通写文件”与“改写 Agent 指令/登录启动脚本”的高危告警样式，安全限权未拍板前不弱化 Hermes 的提示注入持久化防线，也不魔改拷贝源码。 |

### 4.6 结果截断、全文落盘与预览

直接拷贝并接入 `tools/results.py`（`truncate_head_tail` 与 `maybe_persist_tool_result`）：

- **终端内联截断**：`terminal_tool_result.py` 保留 Hermes 40% 头 / 60% 尾截断（`HEAD_RATIO = 0.4`，`DEFAULT_MAX_BYTES = 50_000`）与 `strip_ansi`、`redact_terminal_output`，超限时写入脱敏后的 spill 文件并返回 `full_output_path`、`output_total_chars`、`truncation_note`、`exit_code`。
- **通用大结果落盘与预览**：工具返回前统一经过 `maybe_persist_tool_result`（阈值 `DEFAULT_RESULT_SIZE_CHARS = 100_000`，预览 `DEFAULT_PREVIEW_SIZE_CHARS = 1_500`，`PINNED_THRESHOLDS = {"read_file": float("inf")}` 因为 `read_file` 自带 100K 分页与 `next_offset`）。
- **落盘目录与安全**：全文保存在本机受限目录 `<state_dir>/tool-outputs/`（目录 0700、文件 0600，经 `utils/spill_safety.py` 脱敏与写回字节校验），向模型返回 `<persisted-output>` 块（含文件绝对路径、总大小、结构化/头尾预览），模型需要细节时可再调 `read_file` 分页读取。若落盘失败，自动退回 `_inline_truncated`。空闲超过 24 小时的旧输出文件在 worker 周期清理中回收。
- **服务端边界兜底**：`finish_local` 对入库的 `result_text` 设硬长度上限（例如 128 KB）并再跑一次脱敏，防止异常客户端撑爆数据库或模型上下文。

### 4.7 目录白名单强执方案（安全限权未决，先定强执机制）

把目录白名单放在拷贝代码之外的统一外围边界 `desktop/path_guard.py` 中，在调用任何拷贝的 Hermes 工具函数前执行，配置为空时的行为由第 8 节开放决策决定：

1. **路径规范化（防穿越与符号链接逃逸）**：
   - 先做 `~` 展开（对齐 `terminal_backends/workspace_paths.py:_expand_tilde`），相对路径锚定到当前任务的 `workdir`。
   - 对已存在路径调用 `os.path.realpath()`；对新建路径沿父目录向上找到最近已存在的祖先目录 `realpath()` 再拼剩余段。
   - 用 `os.path.commonpath([resolved, allowed_root]) == allowed_root` 校验，避免 `/tmp/work` 误放行 `/tmp/work2` 的前缀漏洞。
2. **六个工具的检查点**：
   - `read_file`、`write_file`：检查 `path`；写前再次核验目标及父目录无指向白名单外的符号链接。
   - `patch`：检查 `path`；若载荷含 V4A `patch` 字符串，必须用 `_collect_v4a_header_paths()` 抽出全部路径（含重命名源与目标）逐一校验（或直接拒绝非 schema 顶层 `patch` 字段）。
   - `search_files`：检查 `path`（含默认 `.`），且搜索不跨越指向白名单外的符号链接。
   - `terminal`：检查 `workdir`（含默认工作目录）。**必须明确其边界**：校验 `workdir` 无法阻止用户在 shell 命令文本内直接访问白名单外路径（如 `cat /etc/passwd`）；若未来安全策略要求对命令体本身做目录硬隔离，须由 OS 级沙箱（Linux Landlock / bubblewrap、macOS Seatbelt）强制实施，不能依赖正则解析 bash 字符串。
   - `process_manage`：按 `session_id` 校验归属当前 `task_id` 及对应允许的 `workdir`。

### 4.8 面向后续外部工具的 Tool Search 设计（不隐藏六个基本工具）

复用 Hermes `tools/deferral.py` + `tools/tool_search_catalog.py` 设计，与 4.1 节统一单表结合：

- **可见性分级**：单表字段 `visibility ∈ {"always", "deferred"}`。现有 7 个旧工具 + 6 个基本工具共 13 个永久为 `"always"`，**任何配置都不得隐藏六个基本工具**（写进单测与 TLA+ 不变式）。
- **零成本懒激活**：当单表中 `visibility == "deferred"` 的工具数为 0（即整个第一步期间）时，不向模型暴露 `tool_search`、`tool_describe`、`tool_call` 三个桥接工具，模型看到的仍是纯净 13 个工具，不浪费 prompt token。
- **未来接入外部工具时自动开启**：一旦有 MCP 或外部工具以 `visibility="deferred"` 注册进单表，工具拼装器自动追加三个桥接工具：
  - `tool_search(query, limit)`：无状态内存目录，按请求现场从单表中的 deferred 行重建，支持 BM25 + rarest-token gate + 词项覆盖下限（`tools/tool_search_catalog.py`；第一步不新增 `snowballstemmer` 依赖，保留标准库分词回退，待有外部工具时再决定是否引入词干器）。
  - `tool_describe(names)`：按需返回目标延迟工具的完整参数 schema。
  - `tool_call(name, arguments)`：先过 `tools/arg_validation.py`（对外部闭合 schema 拒绝未知字段），再走与常驻工具完全一致的设备绑定、确认卡、执行、截断与结果回传链路。

---

## 5. 代码布局、完整拷贝清单与不拷贝清单

### 5.1 仓库模块布局

由于后端（`backend/`，负责单表 schema、`arg_validation`、`results`、`deferral`）和桌面端（`desktop/`，`main.js` 设 `PYTHONPATH=<repo_root>`，负责执行工具）都需要引用拷贝的 Hermes 代码，建议在仓库根新建共享 Python 包 `packages/hermes_basic_tools/`（并在 `backend` 与 `desktop/main.js` 的 `PYTHONPATH` 中加入仓库根或 `packages/`）：

- `packages/hermes_basic_tools/vendor/`：按原相对目录结构存放从 `NousResearch/hermes-agent@b8fc393c` 拷贝并最小适配的文件（并在头部记录来源 commit SHA）。
- `packages/hermes_basic_tools/shims/`：极薄宿主桥接层，集中处理少数 Hermes CLI/网关引用点（见 5.2 节末尾）。
- `desktop/tool_worker.py`：Electron 托管的常驻本地 Python worker。
- `desktop/path_guard.py`：位于拷贝源码之外的目录白名单强执边界。
- `desktop/result_outbox.py`：`pending-results/{request_id}.json` 原子写与断线补发。

### 5.2 完整拷贝文件清单（基于 Hermes `b8fc393c` 实测）

| 分组 | Hermes 源路径（均来自 `b8fc393c`） | 作用与适配要点 |
| --- | --- | --- |
| **文件工具入口与追踪/守卫** | `tools/file_tools.py`、`tools/file_tools_read_tracking.py`、`tools/file_tools_write_guards.py`、`tools/file_state.py` | 4 个文件工具 schema 与主入口、按 `task_id` 追踪读基线、过期写/敏感路径/受保护文件守卫、文件状态表（补充落盘回水钩子）。 |
| **文件底层操作与搜索/校验** | `tools/file_operations.py`、`tools/file_operations_common.py`、`tools/file_operations_native.py`、`tools/file_operations_search.py`、`tools/file_operations_lint.py`、`tools/binary_extensions.py`、`tools/fuzzy_match.py`、`tools/patch_parser.py`、`tools/read_extract.py` | 读写/补丁/搜索（rg + grep/find 回退）、行号与分页、9 策略模糊匹配、V4A 解析、stdlib 语法检查与 `.ipynb`/`.docx`/`.xlsx`/`.sqlite` 提取。 |
| **路径安全、搜索策略与脱敏** | `agent/file_safety.py`、`agent/search_policy.py`、`agent/runtime_cwd.py`、`agent/runtime_self_protection.py`、`agent/turn_lineage.py`、`utils/path_safety.py`、`agent/redact.py` 及全部 18 个子模块（`agent/redact_approval_display.py`、`redact_browser_input.py`、`redact_command_segments.py`、`redact_connstr.py`、`redact_control_split.py`、`redact_credential_stores.py`、`redact_db_url.py`、`redact_discord.py`、`redact_headers.py`、`redact_hermes_home.py`、`redact_partial_keys.py`、`redact_pattern_shape.py`、`redact_phone_policy.py`、`redact_secret_sources.py`、`redact_spaced_cfg.py`、`redact_structured.py`、`redact_vault_values.py`、`redact_zhipu.py`） | 敏感读写路径硬拒绝、目录剪枝、运行时自保护、完整凭证与密钥脱敏链。 |
| **参数校验、结果截断与 Tool Search** | `tools/arg_validation.py`、`tools/results.py`、`tools/deferral.py`、`tools/tool_search_catalog.py`、`tools/context.py`、`utils/text.py`、`utils/spill_safety.py`、`utils/atomic_io.py` | 必填/未知参数校验、40/60 头尾截断与 `<persisted-output>` 落盘、延迟工具检索目录、ANSI 剥离、脱敏落盘与原子写。 |
| **终端工具与 Local 后端** | `tools/terminal_tool.py`、`tools/terminal_tool_background.py`、`tools/terminal_tool_guards.py`、`tools/terminal_tool_result.py`、`tools/terminal_hints.py`、`terminal_backends/environment.py`、`environment_foreground.py`、`environment_output.py`、`environment_processes.py`、`environment_session_env.py`、`environment_wait.py`、`terminal_backends/local.py`、`local_env_policy.py`、`local_pythonpath.py`、`local_secret_handoff.py`、`terminal_backends/workspace_paths.py`、`terminal_backends/config.py`、`terminal_backends/backends.py`、`terminal_backends/hosted_scope.py`、`terminal_backends/fd_wait.py` | `terminal` 主入口、前台超时杀树与自动转后台、结果截断与脱敏、默认 `LocalEnvironment`、工作目录与 `~` 解析。`backends.py` 仅保留 `local` 后端分支。 |
| **进程管理与跨进程恢复** | `tools/process_manage_tool.py`、`tools/process_registry_access.py`、`tools/process_registry_handoff.py`、`tools/process_registry_stdin.py`、`tools/process_registry_wait_policy.py`、`terminal_backends/process_registry.py`、`process_registry_checkpoint.py`、`process_registry_output_log.py`、`process_registry_env_log.py`、`process_registry_env_scope.py`、`process_registry_ownership.py`、`process_registry_results.py`、`process_registry_termination.py` | `process_manage` 全动作路由、活 PTY/stdin 管理、`processes.json` 检查点与 `logs/process-output/*.log/.exit` 持久化、重启后防 PID 复用收养。 |
| **预确认命令硬底线守卫** | `approval/gate.py`（仅保留 `check_preconfirmed_command_guards` 入口与无交互通道 fail-closed 返回）、`approval/floors.py`、`approval/provenance.py`、`approval/context.py`、`approval/detection/__init__.py` 及全部 `approval/detection/*.py`（24 个检测模块：`ansi_c.py`、`applescript.py`、`config_set.py`、`deny_projection.py`、`env_split.py`、`fetch_exec.py`、`git_options.py`、`grep_spans.py`、`hermes_store.py`、`home_fold.py`、`parser_budget.py`、`patterns.py`、`pipe_launchers.py`、`quoted_args.py`、`quoted_newlines.py`、`remote_vcs.py`、`self_repo_guard.py`、`shell_heredoc.py`、`shell_tokens.py`、`sudo_stdin.py`、`variation_selectors.py`、`windows_hardline.py`、`wmic.py`、`wrappers.py`） | 支撑 `terminal_tool(..., force=True)` 跳过弹窗后仍保留完整的命令硬底线与扫描不完整拒绝。 |

**极薄宿主桥接（`packages/hermes_basic_tools/shims/`）**：仅桥接 6 处 Hermes 运行时辅助引用，避免拉入整套 Hermes CLI/Gateway：

1. `hermes_constants` / `hermes_constants_scratch`：`get_hermes_home()` / `get_process_hermes_home()` 指向 Omni-Butler 桌面状态目录（默认 `~/.omni-butler/desktop-state/`，测试可覆盖环境变量）；`get_subprocess_home()` 返回 `Path.home()`。
2. `tools.registry`：提供 `tool_error()`、`_bound_json_error_result()` 与最小注册表桩（真实注册表在 `backend/app/agents/tools/registry.py`）。
3. `hermes_cli._subprocess_compat` / `process_identity` / `profile_env` / `_startup_fast`：提供 Windows `CREATE_NO_WINDOW` 兼容位、进程组跟踪、`project_root_str` 与空 profile env 读函数。
4. `gateway.status._pid_exists` / `gateway.systemd_scope` / `gateway.bridged_env`：提供 `os.kill(pid, 0)` 存活探测与无网关空操作。
5. `agent.i18n.t`：返回默认英文模板字符串。
6. `utils` 顶层导出：`env_var_enabled`、`is_truthy_value`。

### 5.3 明确不拷贝的 Hermes 文件/片段及理由

| 不拷贝项（Hermes 路径/片段） | 理由 |
| --- | --- |
| 非 local 终端后端（`terminal_backends/docker.py`, `ssh.py`, `modal.py`, `daytona.py`, `singularity.py`, `vercel_sandbox.py`, `macos_open.py`, `sudo.py`, `lifecycle.py`） | Omni-Butler 桌面包直接在用户本机执行，无远程容器/SSH/云沙箱调度，也不走交互式 sudo 弹窗。 |
| Hermes 交互审批传输与智能审批器（`approval/prompt.py`, `approval/gateway_wait.py`, `approval/smart.py`, `approval/human_wait.py`, `approval/yolo.py`, `agent/terminal_approval_batch.py`） | Omni-Butler 使用自己的产品确认卡与服务端 claim 状态机，不弹 Hermes CLI/网关审批弹窗，也没有 guardian LLM 与 `--yolo`。 |
| 异步完成通知与网关运行时（`agent/completion_notices/*`, `gateway/*` 完整网关） | Omni-Butler 当前无桌面进程主动推送至聊天流通道；Hermes 自身在 `async_delivery_supported()=False` 时已优雅降级。 |
| 其余 Hermes 工具与子系统（Skills, MCP, Browser, `memory`, `todo_list`, `delegate_task`, `execute_code`, `cronjob_manage`, `vision`, `image_generation`, `tts`, `clarify`, `session_search`, `kanban`, `computer_use`, `connectors`） | 明确不在第一步范围内。 |
| 34 行历史搬迁转发 shim（`tools/file_tools_paths.py`, `tools/terminal_tool_backends.py`, `tools/terminal_tool_lifecycle.py`, `tools/terminal_tool_macos_open.py`, `tools/terminal_tool_sudo.py`, `tools/process_registry_awaiting.py`, `tools/tool_search.py`, `tools/checkpoint_manager.py`） | 这些文件是 Hermes `scripts/move/generate_shims.py` 生成的转发壳，直接拷贝实际目标模块即可。 |
| 编辑前 checkpoint（`agent/checkpoints/manager.py`） | 不在第一步范围，且 Hermes 对 `device="user"` 本身跳过它。 |
| `firecrawl-anydoc` 与 `pm.ensure_import("doc-extract")` 自动安装路径 | 第一步不新增第三方解析库，禁止工具运行时在用户机器后台执行 `pip`。 |
| `tools/file_tools.py:_patch_schema_overrides` 动态 V4A Schema 注入 | 仅针对 OpenAI 家族主模型优化；Omni-Butler 当前以基础 replace schema 统一对外暴露，降低模型误用多格式概率。 |

---

## 6. 连续分刀实施切片

按 2026-11-19 连续分刀规则拆成 5 个可独立合入 `release` 的垂直切片，每片自含测试与检查，且保持主干随时可跑：

| 切片 | 建议分支/标题 | 核心改动 | 独立验收门 |
| --- | --- | --- | --- |
| **Slice 1 (`bt-registry`)** | 统一单表注册与参数校验 | 将 `registry.py`、`constitution.yaml`、`loop_round.py` 合并为 `ToolRow` 单表；拷贝 `arg_validation.py`、`deferral.py`、`tool_search_catalog.py`；全代码消除散落的 `CONFIRM_ONLY`/`LOCAL_ACTIONS` 硬编码（本片暂仍挂旧 `desktop.open`/`desktop.run`，零行为回归）。 | 全部现有后端单测通过 + 新单表/参数校验/0-deferred 静默单测通过。 |
| **Slice 2 (`bt-io-protocol`)** | 完整参数下发、真实结果回传与修复路径 | Alembic `0027_desktop_tool_io.py` 为 `ScheduleConfirmClaim` 加 `device_id`/`payload_json`/`result_text`；扩展 `LocalRequest`；改造 `commit_local`/`finish_local`/`store_desktop_result`/`lookup_desktop_write`/`reconcile_parked_writes`；前端 `ChatWindow.tsx` 与 `desktop/preload.js` 改为卡片摘要展示；拷贝 `tools/results.py` 与 `utils/spill_safety.py`；新增 `desktop/result_outbox.py`。 | 正常回传 + 故障窗口 A/B 恢复测试 + 幂等重复 `finish` 测试 + DOM 不含大载荷测试通过。 |
| **Slice 3 (`bt-file-read-search`)** | 常驻 worker + `read_file` & `search_files` | 搭建 `packages/hermes_basic_tools/`（文件安全、脱敏、读追踪、只读/搜索模块 + shims）；新增 `desktop/tool_worker.py` 由 `desktop/main.js` 托管；新增 `desktop/path_guard.py`；在单表注册 `read_file` 与 `search_files` 并贯通设备绑定与确认卡。 | `read_file`（分页/尾读/目录/二进制/脱敏）与 `search_files`（content/files/过滤）单测及目录白名单测试通过。 |
| **Slice 4 (`bt-file-write-patch`)** | `write_file` & `patch` + 下线 `desktop.open` | 接入拷贝的 `write_file` 与 `patch`（含 `file_state` 落盘回水、模糊匹配、自动 lint、受保护文件 `AGENTS.md` fail-closed）；从单表、前端、桌面端移除 `desktop.open`；更新 `verification/desktop-open` 锚点与探针按钮。 | 写前读/防脏覆盖/跨重启回水/受保护文件拒绝/V4A 白名单检查测试通过；旧 `desktop.open` 引用清零。 |
| **Slice 5 (`bt-terminal-process`)** | `terminal` & `process_manage` + 下线 `desktop.run` | 接入拷贝的 `terminal`（local 后端、`force=True` 跳过弹窗保留硬底线、超时杀树与转后台）与 `process_manage`（常驻 worker 活 PTY/stdin + `processes.json`/`logs/process-output` 崩溃重启恢复）；移除 `desktop.run`；更新 `test_loop_job.py`（13 工具）与新 TLA+ 规约检查。 | 全套跨进程/跨重启进程管理测试、大输出截断测试、TLC 检验全绿；随后执行整套活体产品验收。 |

---

## 7. 测试、形式化验证与图示要求

### 7.1 必跑测试矩阵

1. **单表注册与契约测试**：
   - 13 个工具名均满足 provider 正则；`web_constraint="forbid"` 时精确剔除 `web`、`web_fetch` 留 11 个；6 个基本工具的 `visibility` 永远为 `"always"`。
   - 0 个 deferred 工具时不出现 `tool_search`/`tool_describe`/`tool_call`；注入 1 个虚拟 deferred 工具时自动出现，且 `tool_search` 可检索、`tool_call` 经 `arg_validation` 与同一确认管道执行，六个基本工具仍保持直出不被隐藏。
   - `arg_validation`：缺必填参数直接返错误不建 claim；内置工具未知参数附带 `_warning`。
2. **设备绑定与安全守卫测试**：
   - 全部 6 个工具在 0 设备/1 设备/多设备无上下文/设备已吊销/`PackageProof.device_id` 不匹配 5 种情形下行为正确。
   - `desktop/path_guard.py`：绝对路径、相对路径、`~`、`..` 穿越、目录前缀碰撞（`/tmp/work` vs `/tmp/work2`）、指向白名单外的符号链接、不存在父目录创建、V4A 多路径头。
   - 受保护文件：`write_file`/`patch` 目标为 `AGENTS.md`、`CLAUDE.md`、`SOUL.md`、`.cursorrules`、`.hermes/*`、`~/.ssh/config`、`~/.bashrc` 时确认后仍 fail-closed 拒绝；硬拒绝路径（`/etc/hosts`、`~/.ssh/id_rsa`）拒绝；`terminal` 经 `force=True` 跳过交互弹窗但仍被 `check_preconfirmed_command_guards` 拦住硬底线命令。
3. **参数、结果与故障修复测试**：
   - 确认卡 DOM 与 `Message.schedule_card` 仅含摘要，不含 100KB `write_file.content`；`commit` 下发完整参数并成功写入逐字节一致的文件。
   - 真实输出回到 `ToolCall.result`（不再出现 `已写入：{request_id}`）；5MB 终端输出在包侧落盘 `<state_dir>/tool-outputs/` 并返回 `<persisted-output>` 预览；敏感 token 经 `agent/redact.py` 脱敏。
   - 故障窗口 A：`finish_confirm` 写完 `claim.status="written"` + `claim.result_text` 后模拟崩溃，`lookup_desktop_write` 与 `reconcile_parked_writes` 均恢复真实输出。
   - 故障窗口 B：`perform` 完成后模拟断网丢弃 `/api/desktop/finish`，验证服务端留在 `waiting_person`、不伪造结果、不重发 license；随后重放 `pending-results/{request_id}.json` 幂等收敛到真实输出。
4. **跨进程与跨重启测试（强要求）**：
   - **跨确认全动作链路**：在常驻 worker 内，确认 1 调 `terminal(background=true)` 启动交互脚本 → 确认 2 调 `process_manage(action="submit")` 发送输入 → 确认 3 调 `process_manage(action="log")` 与 `wait` 收到回显 → 确认 4 调 `process_manage(action="kill")` 结束。
   - **崩溃重启恢复链路**：确认 1 启动长时间后台命令（持续写日志）→ 强杀 `tool_worker.py` 模拟 Electron/worker 崩溃并重启新 worker → 确认 2 调 `process_manage(action="list")`、`log`、`wait`、`kill` 均通过 `processes.json` + `logs/process-output/*.log` 找回原进程与日志 → 对该 `detached` 会话调 `submit`/`write`/`close` 返回明确的 `stdin_unavailable` 错误而非异常崩溃。
   - **PID 复用防护**：篡改 checkpoint 中 `host_start_time` 后调 `kill`，确认绝不向无关进程发信号。
   - **跨重启 `file_state` 回水**：确认 1 `read_file` → 杀并重启 worker → 外部进程改写该文件 → 确认 2 `write_file` 触发过期覆盖拒绝。
5. **活体产品验收（延后执行）**：
   - 等 Slice 1–5 全部合入 `release` 后，起真实后端 + Electron 桌面端 + 真实模型做端到端人工/半自动验收。

### 7.2 形式化验证（TLA+ / TLC）与图示

旧的 `verification/desktop/check.py` 与 `verification/desktop-open/check.py` 锚定了将被删除的 `open_with_xdg`、`打开测试文件` 等符号，须在 Slice 4–5 中替换并升级为两份 TLA+ 规约（配合 TLC 零错误通过及新源码锚点检查）：

1. **`verification/desktop/DesktopToolIO.tla`**：
   - 状态变量：`callState`、`claimStatus`、`claimPayload`、`claimResult`、`outbox`、`execCount`、`deviceAlive`、`visibleTools`。
   - 必验不变式：`SingleExecution`（同一 claim 至多执行一次 `perform`）、`NoFabricatedOutput`（进入模型的结果必来自真实执行回执，非 `unknown` 伪造）、`DeviceAffinity`（执行设备恒等于绑定设备且存活）、`BasicToolsAlwaysVisible`（六个基本工具永不在 deferred 集合内）。
   - 活性属性（公平调度下）：`CrashRecoveryLiveness`（`outbox` 存在或 `claimStatus="written"` 时最终将真实 `claimResult` 写入 `ToolCall.result`）。
2. **`verification/desktop/ProcessLifecycle.tla`**：
   - 状态变量：`workerAlive`、`procState`（`running`/`exited`）、`attached`（`live`/`detached`）、`startTimeMatch`、`logPersisted`。
   - 必验不变式：`NoPidReuseKill`（`startTimeMatch=FALSE` 绝不触发 kill）、`DetachedStdinRefused`（`attached="detached"` 时 `write`/`submit`/`close` 必返 `stdin_unavailable`）、`CrossConfirmDiscoverable`（跨确认及 worker 重启后 `list`/`log`/`wait`/`kill` 仍可达）。
3. **实施 PR 需配三张 Mermaid 图**（便于审查时核对协议与状态转移）：
   - 图 1：端到端时序图（模型调用 → 单表校验/设备绑定 → `ScheduleConfirmClaim.payload_json` → 摘要确认卡 → `commit` armed license → 常驻 worker 执行 + 截断落盘 + 本地 `pending-results` → `finish` 写 `claim.result_text` → 模型收结果，以及窗口 A/B 两条修复路径）。
   - 图 2：`ScheduleConfirmClaim` × `ToolCall` × `pending-results` 联合状态机图。
   - 图 3：后台进程会话生命周期图（`live_attached` ⇄ `exited`，崩溃重启经 `processes.json` 转入 `detached_recovered` → `exited`）。

---

## 8. 保留未决的开放决策

以下决策在本计划中**刻意保持未决**，等待操作者拍板；在拍板前，实施按括号中的默认保守行为推进：

1. **空目录白名单策略（未决）**：
   - 当用户未配置目录白名单（允许目录列表为空）时，是**全部拒绝（fail-closed）**还是**按操作系统当前用户权限放行（OS-allowed）**？
   - *默认推进方式*：在 `desktop/path_guard.py` 中将其做成显式枚举配置 `empty_allowlist_policy: Literal["deny", "os_allowed"]`，待操作者拍板默认值，并在两种模式下都补齐单元测试。
2. **只读与观测类操作是否每次弹确认卡（未决）**：
   - `read_file`、`search_files` 以及 `process_manage` 的只读观测动作（`log`、`wait`、`list`、`poll`）未来是否免确认直跑？
   - *默认推进方式*：**在拍板之前，六个基本工具全部每次确认**（单表统一 `confirm="always"`）。单表已预留 `confirm="conditional"` + `confirm_predicate`，拍板后仅需改表项配置，无需改动传输或确认卡架构。
3. **第一步之后的延伸安全/产品选项（非当前阻塞，供后续决策）**：
   - 是否通过高危双态确认卡开放对 `AGENTS.md` / `~/.ssh/config` / shell rc 的写入（第一步保持 fail-closed 拒绝）。
   - 是否为 `terminal` 命令体增加 OS 级目录沙箱（Landlock / Seatbelt）。
   - 是否在后续步骤单独补回“在用户屏幕上用默认 GUI 应用打开文件”的专用小工具。
