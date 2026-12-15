# 基本工具第一步

本文只定计划，不改产品代码。对应 PR 只含本文。不实现，不部署。

操作者说开始之后，按下面五支的顺序做。每一支合进之前，操作者看过代码、验证和状态图，说「合」才合并。这是 `docs/envisioned-product/decision-trail.md` 第 33 行已经记下的落地方式。`docs/envisioned-product/` 里的文件这一步不动。

Hermes 对照的是 NousResearch/hermes-agent 提交 `b8fc393c2430d8dd4d9faa051d0696919653a320`（2026-12-10，提交说明 `refactor(env_loader): review folds on the one-home resolver`）。下文 Hermes 路径都相对于这棵树。本仓库对照 `release` 的 `40c60c3`（`fix(loop): map confirm tool names for the model request`）。

## 这一步改什么

后台任务每轮直接给模型的工具，从现在的九个，换成九个里去掉 `desktop.open` 和 `desktop.run`，加上 Hermes 文件和命令那六个：`read_file`、`write_file`、`patch`、`search_files`、`terminal`、`process_manage`。

`desktop.run` 换成 `terminal`。现在的运行只在安装包里启动一个程序加参数，标准输出不回到模型。`terminal` 把输出交回模型。

`desktop.open` 换成文件工具。现在的打开是在用户屏幕上打开文件，文件内容不回到模型。文件工具把内容交回模型，不再调用 `xdg-open`。

确认卡留着，挂在新工具上。注册收成一张表。过长的工具结果截断，全文落在文件里，回给模型的是预览、有没有截断、全文位置和命令退出码。工具搜索这一步只定设计，不实现。基本工具每轮都在模型看得到的清单里，不藏到搜索后面。

技能、第二步的专用小工具、第三步 MCP、浏览器、看板、生图、语音、看屏幕点击，都不在这一步。

## 落地顺序

行为上，`bt-registry` 从 `release` 长出来。`bt-truncate` 等注册表。`bt-read` 等截断。`bt-write` 等 `read_file`，因为覆盖写要先有一次完整读取。`bt-terminal` 只依赖注册表和截断，不依赖写文件。

这五支都会改注册、确认卡和安装包执行。并行开两支会抢同一批文件。所以落地排成一条栈，不从主干各开一枝。

1. `bt-registry`
2. `bt-truncate`，叠在 `bt-registry`
3. `bt-read`，叠在 `bt-truncate`
4. `bt-write`，叠在 `bt-read`。这一支删掉 `desktop.open`
5. `bt-terminal`，叠在 `bt-write`。这一支删掉 `desktop.run`。它不使用写文件的行为，叠在后面只是为了避开同一批文件

要操作者看交互再合的是后三支。前两支模型看得到的工具清单和桌面动作保持原样，仍按决策记录等「合」。

这一步做完仍然没有证明的事，列在文末「打开的决定」。工具搜索的实现、检查点、PDF 抽取、沙箱换执行地点，都不在这五支里。

## 两个形状

形状甲，采用。一张 `ToolRow` 表。模型名、说明、参数、在哪跑、要不要确认，都是这一行的字段。`job_tools` 只读这张表。确认卡仍走现在的领取、武装、安装包执行、写回同一任务。

形状乙，不采用。留下 `CONFIRM_ONLY`，文件工具再开第三处清单。第一支的 diff 更小，下一件外部工具还要再加一处。这一步的要求是合成一张表。

执行地点也有两个形状。采用的是六个新工具都在安装包里跑，服务器只保存结果。这和现在的设备绑定、网页拒绝本机工具是同一条边界。不采用的是把这六个放进服务器上的 `sandbox`。那个沙箱碰不到用户机器上的文件，换不掉「在这台电脑上打开、在这台电脑上运行」。`where` 字段以后可以改成沙箱。这一步不改。沙箱算不算执行地点，留在打开的决定里。

## 现在有什么

模型在后台任务里看到的名字，由两处拼出来。

`backend/app/agents/harness/constitution.yaml` 第 84 到 90 行的 `omni.allowed_tools` 是 `kb`、`web`、`web_fetch`、`calendar`、`sandbox`。这五个在 `backend/app/agents/tools/registry.py` 的 `ensure_builtin_tools`（第 37 到 44 行）里注册。`desktop.open` 和 `desktop.run` 不是注册项。`get_tool("desktop.open")` 是空的。

`backend/app/services/loop_round.py` 第 40 到 46 行另有 `CONFIRM_ONLY` 和点号到下划线的映射。`job_tools`（第 247 到 276 行）先抄宪法名单，再把 `mail.send`、`errand.place`、`desktop.open`、`desktop.run` 接在后面。模型看到的是 `mail_send`、`errand_place`、`desktop_open`、`desktop_run`，因为供应方名字不能带点。`backend/tests/test_loop_job.py` 第 880 到 901 行锁着允许检索时的九个名字，以及禁止检索时去掉 `web` 和 `web_fetch`。

确认卡的路径是：模型调用被存成待执行，`claim_call` 为真的不进 `gateway.invoke`，设备有效才 `open_cards`，人在安装包里确认，`commit_local` 把领取从 open 改成 unknown 并武装一次，`perform` 只在 `kind == armed` 且设备号一致时运行，`finish_local` 把结果写回同一任务。`desktop/executor.py` 第 6 到 24 行的 `perform` 对打开调用 `open_file`，对运行调用 `run_program`，返回值是布尔。`run_argv`（第 31 到 32 行）不收集标准输出。模型后来看到的是 `已写入：` 加请求号，不是程序输出，也不是文件字节。

`write_parts` 对这两个动作保存 `device_id`、`local_target`、`local_args`（`backend/app/services/schedule_confirm.py` 第 97 到 104 行）。指纹是这些字段的 SHA-256（第 161 到 164 行）。范围是 `desktop:user:{user_id}`（第 166 到 168 行）。参数变了，旧确认不能写。

网页会话不能执行本机工具。`ServerSurface` 只有 `WEB`（`backend/app/agents/harness/surface.py` 第 6 到 17 行）。`local_tool_denial` 在 `local` 为真时拒绝（第 20 到 23 行），`gateway.invoke` 在执行前调用它（`backend/app/agents/harness/gateway.py` 第 182 到 184 行）。这两个桌面名字本身不在宪法白名单里，所以即使用网页直接调用，也进不了执行。

现有结果长度是按工具切的，不是「全文落盘再给预览」。宪法第 102 到 107 行写着 web、kb、sandbox 的字数上限。桌面确认结果没有这条截断。也没有文件夹白名单。`../` 只在进入 `invoke` 的参数里被宪法风险规则看到。桌面确认不进 `invoke`。

决策记录里和这一步有关的已定事项：任务五种状态（第 11 行），同一用户、同一动作、同一参数指纹只留一条确认（第 13 行），表面由服务器认出，网页自称 desktop 仍拒绝（第 15 行）。桌面怎么打包仍待定（第 29 行）。这一步不选 Electron 或 Tauri，沿用现在的安装包进程和 `/api/desktop/commit`、`/api/desktop/finish`。

## 六个工具对照 Hermes

下表是要抄的行为和出处。参数名用 Hermes 的公开名字。本仓库额外要求每个调用带 `device_id`，Hermes 的模式里没有这一项。缺设备或设备不属于这个用户时，沿用 `backend/app/tasks/job.py` 第 737 到 742 行，不打开确认卡，也不执行。

`read_file`。出处 `tools/file_tools.py` 的 `READ_FILE_SCHEMA`（第 1274 到 1294 行）和 `read_file_tool`（第 668 行）。参数 `path`、`offset`（从 1 起，默认 1）、`limit`（默认并最多 2000 行）。路径是目录时列出内容，出处 `tools/file_operations_common.py` 的 `directory_listing`（第 388 到 410 行），条目上限 `DIR_LISTING_MAX_ENTRIES = 500`（第 337 行）。返回带行号的文本，格式沿用 `LINE_NUM|CONTENT`，后面的精确替换要靠它定位。失败是交给模型的结果，不是把任务打崩。出处 `tools/registry.py` 的 `tool_error`，以及 `tools/arg_validation.py` 的 `check_tool_args`（第 103 到 127 行）：缺必填参数时不调用处理函数。

`write_file`。出处 `WRITE_FILE_SCHEMA`（`tools/file_tools.py` 第 1296 到 1312 行）和 `write_file_tool`（第 930 行）。参数 `path`、`content`，整文件替换。已存在的文件，必须这一任务先完整读过，并且磁盘上的内容相对那次读取没有变。否则拒绝，文件不动。出处 `tools/file_tools_write_guards.py` 的 `_stale_overwrite_blocker`（第 585 到 625 行）和 `_stale_write_refusal`（第 628 到 643 行）。新文件不要求先读。只读了一页、或读到的是截断预览，不算完整读取。

`patch`。出处 `PATCH_SCHEMA`（`tools/file_tools.py` 第 1314 行起）和 `patch_tool`（第 1026 行）。参数 `path`、`old_string`、`new_string`，另加 `replace_all`（默认 false）。只做精确字符串替换。`old_string` 不是唯一命中且 `replace_all` 为 false 时，不改文件，把错误交回模型。`new_string` 为空表示删掉这段。Hermes 在精确匹配之后还有一串模糊策略，这一步不抄，见下文。

`search_files`。出处 `SEARCH_FILES_SCHEMA`（`tools/file_tools.py` 第 1403 到 1420 行）和 `search_tool`（第 1125 行）。参数 `pattern`、`target`（`content` 或 `files`，默认 `content`）、`path`（默认 `.`）、`file_glob`、`limit`（默认 50）。`content` 时空模式拒绝。`files` 时可以不给模式，用来按名字列文件。Hermes 优先用它自带的 ripgrep（`tools/file_operations_search.py`）。安装包不能假定有这份 ripgrep。参数和结果形状照抄。实现在包里有 `rg` 时用 `rg`，没有时用 Python 遍历。这是唯一允许的引擎差异。

`terminal`。出处 `tools/terminal_tool.py` 的 `TERMINAL_SCHEMA`（第 1800 行起）和 `terminal_tool`（第 1655 行）。参数 `command`、`timeout`（秒，最小 1，默认 180）、`workdir`、`background`（默认 false）。超时到了就停掉命令，把已经拿到的输出交回，退出码 124。出处 `terminal_backends/environment.py` 第 565 到 572 行。过了截止时间就杀掉进程，输出后缀说明超时秒数，`returncode` 为 124。`background` 为 true 时立刻返回 `session_id`，不在这一轮等它结束。前台超时超过上限时，Hermes 会把它改成后台。这一步不抄。超过 600 秒（Hermes 的 `FOREGROUND_MAX_TIMEOUT` 默认）直接返回错误结果，命令不启动。

`process_manage`。出处 `tools/process_manage_tool.py` 的 `PROCESS_SCHEMA`（第 10 到 59 行）。这一步只留四个动作，对应简报里的四件事。`log` 查看输出，`wait` 等到退出，`submit` 送入一行输入，`kill` 停止。`wait` 自己的超时不停进程。Hermes 的 `process_registry.wait` 在超时后返回 `status` 为 `timeout`、`process_running` 为 true，并附一段输出（`terminal_backends/process_registry.py` 第 1685 到 1687 行）。停进程只走 `kill`，或走 `terminal` 前台超时。这一步没有 `list`，所以 `session_id` 必填。

调用前校验放在开确认卡之前，也放在安装包执行之前。缺字段、类型不对、设备无效，都变成这一次调用的结果，模型下一轮看得到。不抛到任务外面。

## 确认卡怎么挂上

六个新工具这一步的 `confirm` 都是 `always`。人确认之后，安装包才跑，结果经 `finish` 回到同一任务。现在安装包只在武装过的许可上运行（`desktop/executor.py` 第 7 到 8 行）。这一步不另做一条无人确认就在包里执行的通道。

这是建议的起步值，不是安全定案。读文件每次都要点确认，会让连续查看变重。把它改成不确认，需要一条新的安装包调用。那条通道不在这五支里。打开的决定第 2 条记这个分叉。

写、补丁和命令的确认不能拿掉。它们换掉的是今天每次都要确认的 `desktop.open` 和 `desktop.run`。

卡片仍是现有的桌面卡。字段增加工具名和给人看的参数摘要。命令原文、要写的路径、`old_string` 的前一段，要出现在卡上。整份 `content` 可以只显示前一段，指纹仍对完整参数做哈希，所以人看到摘要时，模型不能换一份正文复用旧确认。`mail.send` 和 `errand.place` 的卡不动。

同一次确认只执行一次。第二次提交看到的不是 `armed`，`perform` 返回 false。网页 `invoke` 仍然拒绝。这些不变量留在 `verification/desktop/` 里，删掉旧名字的那一支同时改 TLA 和 `verification/desktop/check.py` 里写死的动作字符串。

`perform` 今天返回布尔。换掉它的那一支改成返回文本、退出码、有没有截断、全文路径。`confirm_local` 把这些交给 `finish`。模型看到的不再是只有请求号的那一句。请求号仍写在结果里，供对账。

## 注册表

一行一个工具。建议的字段：

- `name`。内部名，例如 `mail.send`、`read_file`。
- `model_name`。交给模型的名字。四个带点的旧名字继续映射成下划线。六个新名字没有点，两个字段相同。
- `description`。
- `parameters`。JSON Schema。
- `runner`。`server` 或 `package`。
- `confirm`。`never`、`always` 或 `calendar`。
- `execute`。只有 `runner=server` 且这一次调用不需要确认时才调用。包上的工具没有服务器执行函数。

`kb`、`web`、`web_fetch`、`sandbox` 是 `server` + `never`。`calendar` 是 `server` + `calendar`，写动作集合保持 `loop_round.py` 第 59 到 73 行的 `_CALENDAR_WRITES`。`mail.send` 和 `errand.place` 是确认，执行地点仍是现在的服务器侧领取，不改成安装包。六个新工具是 `package` + `always`。

`job_tools` 的成员规则：宪法 `allowed_tools` 里的名字，加上 `confirm=always` 的行。`web_constraint=forbid` 仍只去掉 `web` 和 `web_fetch`。`bt-registry` 做完时，模型看到的九个名字、说明和参数模式与 `40c60c3` 相同。桌面两行先占着空参数对象，和今天硬编码的 `{"type": "object"}` 一样。完整参数留到加入该工具的那一支。

`gateway.invoke` 对 `runner=package` 的名字直接拒绝，句子仍是现在的本机拒绝。这些名字不写进 `omni.allowed_tools`。任务快照上的允许名单因此仍不含本机工具。

`claim_call` 改成读这一行的 `confirm`，不再读 `CONFIRM_ONLY` 元组。日历的按动作判断留在日历那一行，不散回 `loop_round.py`。

## 长结果

信封每条工具结果都有这五个字段。`text`、`truncated`、`full_path`、`exit_code`、`error`。失败时 `error` 有字，调用状态仍是结果，模型看得到。

命令、进程和搜索的正文长过 50000 个字符时截断。50000 来自 Hermes `tools/results.py` 的 `DEFAULT_MAX_BYTES`（第 163 行）。留下的头尾合计 1500 个字符，中间夹一句截断说明。1500 来自同文件 `DEFAULT_PREVIEW_SIZE_CHARS`（第 60 行）。头占 0.4，来自 `HEAD_RATIO`（第 219 行）和 `truncate_head_tail`（第 232 到 243 行）。Hermes 把说明算在 1500 之外，这一步同样。全文写到安装包自己的目录。`truncated` 为 true，`full_path` 指向那份文件。写不进去时，`truncated` 仍为 true，`full_path` 为空，`text` 里写明全文没有落盘。不把超长正文塞进模型消息。

`exit_code` 只在 `terminal` 和 `process_manage` 的 `wait`、`kill` 上有整数。超时杀掉时是 124。其他工具是 null。

`read_file` 不把读到的正文再复制一份。Hermes 把 `read_file` 钉在无限阈值上，就是为了避免「落盘、再读、再落盘」（`tools/results.py` 第 54 到 55 行 `PINNED_THRESHOLDS`）。这一步用分页代替。一页最多 2000 行，并且最多 100000 个字符（同文件 `DEFAULT_RESULT_SIZE_CHARS`，第 58 行）。超出时在行边界切开，`truncated` 为 true，`full_path` 是正在读的那个文件，另给 `next_offset`。目录超过 500 条时同样标记截断，`full_path` 是那个目录。

落盘目录是安装包的目录，不是用户配置的允许根。`read_file` 可以读这个目录，并且读它时只分页，不再落第二份。`write_file`、`patch`、`search_files` 和 `terminal` 的 `workdir` 不能把这个目录当工作区。

现有 web、kb、sandbox 的字数上限不动。截断信封从新工具开始用。短结果 `truncated` 为 false，`full_path` 为空，`text` 就是全文。

## 工具搜索，这一步只设计

Hermes 把非核心工具藏在三个桥后面：`tool_search`、`tool_describe`、`tool_call`。出处 `tools/deferral.py` 第 1 到 9 行，名字常量在 `tools/tool_search_catalog.py` 第 18 到 21 行。核心名单 `_HERMES_CORE_TOOLS`（`tools/toolsets.py` 第 33 到 36 行）默认不进这张隐藏名单。文件四个和命令两个都在核心名单里，也在工具组 `file`（第 139 到 143 行）和 `terminal`（第 119 行）里。

本仓库的表加一个字段 `visibility`，取值 `always` 或 `deferred`。这一步每一行都是 `always`，包括六个新工具和现有的 kb、web、web_fetch、calendar、sandbox、mail.send、errand.place。模型清单由 `job_tools` 直接展开这些行。不注册三个桥，不做 BM25。

以后的外部工具以 `deferred` 写进同一张表，不新开注册处。至少有一行 `deferred` 时，模型清单才加上三个桥。`tool_search` 只查 `deferred` 行。`tool_call` 先按那一行的参数模式校验，再走那一行的 `confirm` 和 `runner`。六个基本工具不能改成 `deferred`。`visibility` 字段可以在 `bt-registry` 就加上，取值全是 `always`。桥的实现不在这五支里。

## 检查点不在这一步

Hermes 的 `tools/checkpoint_manager.py` 只是转调用。实现是 `agent/checkpoints/manager.py` 里的 git 影子库。文件工具自己不调用它。调用点在 `agent/tool_executor.py`：`write_file` 和 `patch` 之前，以及被判定为破坏性的 `terminal` 之前（第 1060 到 1069 行）。同函数第 1057 到 1058 行写明，编辑落在用户电脑上时不做这台机器的工作区快照。

六个新工具都落在用户电脑上。这一步不做影子 git。撤销留到文件工具能用之后再定，不和这五支绑在一起。

## 这一步不抄的 Hermes 行为

- 模糊替换和 V4A 补丁格式。`tools/fuzzy_match.py` 的 `STRATEGIES`（第 312 到 322 行）在精确匹配之后还有裁剪空白、缩进、转义、相似度。`tools/patch_parser.py` 还有 Update、Add、Delete、Move。简报要的是精确替换。多一种命中方式，模型会改到它没看过的正文。
- PDF、Office、电子书、SQLite 的正文抽取，以及写回这些二进制文件时的拒绝。出处 `tools/read_extract.py` 和 `tools/file_tools.py` 的抽取函数。换掉「在屏幕上打开」不需要这些解析器。图片仍不读，也不引入 `vision_analyze`。
- Docker、SSH 和其他终端后端。`tools/file_tools.py` 里文件操作会走进和终端相同的后端。本仓库的执行器留在安装包。服务器上的 `sandbox` 仍只做现在的隔离运算。
- Hermes 的批准门、`--yolo`、对 `AGENTS.md` 一类文件的单独拦截。出处 `tools/terminal_tool.py` 的批准守卫和 `tools/file_tools_write_guards.py`。本仓库的门是确认卡。
- 读文件去重、重复调用后的护栏拒绝、写完后的 lint 和 LSP、JSON/YAML/TOML 语法失败即拒绝、保留 CRLF 和 BOM。写下去的字节就是模型给的 `content`。
- 前台超时过长就改成后台，以及命令末尾的 `&` 被改写成后台。后台只有显式的 `background: true`。
- `process_manage` 的 `list`、`poll`、`write`（不自动回车的原始字节）、`close`、`handoff`、`pty`、`notify`、`heartbeat`、`persist_on_release`。四件事用 `log`、`wait`、`submit`、`kill`。
- 技能工具组。`tools/toolsets.py` 第 120 到 124 行。技能不在这一步。
- 负的 `offset` 表示读最后几行。这一步 `offset` 小于 1 是参数错误。

## 文件夹边界怎么执行

安全限额不在这一步定死。执行方式先定下来，允许的根目录清单留作打开的决定。

安装包在读、写、补丁、搜索和 `workdir` 上做同一次解析。展开 `~`，解析符号链接，得到绝对路径。路径等于某个允许根，或是某个允许根的子路径，才继续。解析之后仍跑到根外面，就拒绝。拒绝是工具结果，文件不改，命令不启动。

不扫描 `command` 字符串里的路径。命令内容可以再 `cd` 出去。这就是沙箱仍要单独立项的原因。这一步不把命令关进沙箱。

测试注入一个临时根。生产环境的根清单不写死在代码里，放在这台设备的配置上。清单空着时怎么做，见打开的决定第 1 条。建议是拒绝并说明还没有允许的文件夹，避免这一步变成对整盘无边界的读取。这只是建议。

## 打开的决定

1. 生产环境允许哪些文件夹。空清单是拒绝，还是像今天的 `desktop.open` 那样操作系统允许什么就碰什么。执行函数两种都能测。五支的现场验收用测试根，不替生产挑一份清单。
2. 六个工具是否一直都要确认卡。这一步全是 `always`，因为没有第二条安装包通道。以后若让 `read_file` 和 `search_files` 免确认，要另做一条仍绑定设备、网页仍调用不到的通道。`log` 和 `wait` 要不要第二次确认，同这一条。
3. 命令和文件操作要不要改到沙箱里跑。这一步在安装包。表上的 `runner` 是以后改这一项的地方。
4. PDF 和 Office 抽取做不做。这一步不做。
5. 用户磁盘上的撤销快照做不做。这一步不做。Hermes 对落在用户电脑上的编辑也不做快照。
6. `process_manage` 要不要补回原始字节输入、进程列表和关闭标准输入。这一步不补。

## bt-registry

依赖 `release`。

改这些文件。

- `backend/app/agents/tools/registry.py` 把 `ToolSpec` 收成上面的行，并让现有五个服务器工具带上现在的说明和参数。
- `backend/app/services/loop_round.py` 删掉 `CONFIRM_ONLY` 和旁边那张名字映射。`job_tools` 和 `claim_call` 改读这张表。
- `backend/app/agents/tools/` 里现有模块的注册行补上 `runner` 和 `confirm`。不改它们的执行函数。
- `backend/tests/test_loop_job.py`、`backend/tests/test_tool_contract.py`，以及直接断言两张清单的测试。

这一支做成的一件事是同一张表吐出和现在相同的工具清单。

你看到的结果。允许检索时模型仍看到那九个名字。禁止检索时仍没有 `web` 和 `web_fetch`。`mail.send` 仍出确认卡，不发送。`desktop.open` 仍出确认卡，安装包仍只打开，不把文件字节交回。网页 `invoke` 这两个名字仍被拒绝。

验证。

- 单测。`test_job_tools_names_match_the_provider_pattern` 仍通过。日历写动作仍变成确认卡，日历读动作仍执行。
- 现场。用现有后台任务驱动跑一轮 `desktop.open`。通过条件是卡上的动作仍是 `desktop.open`，武装一次，`perform` 一次，第二次确认不再执行，模型看到的仍是请求号那一句。
- 性能。先在 `release` 上记下 `job_tools` 两种检索约束的序列化字节。这一支之后字节数之差是 0。差不是 0 就失败。

## bt-truncate

依赖 `bt-registry`。

改这些文件。

- 新增结果信封和落盘函数，放在 `backend/app/agents/tools/` 下的一个新模块。
- 对应单测。

这一支不把信封接到 kb、web 或桌面上。接上就会改变现在的字数上限。

你看到的结果。对一个超过 50000 字符的字符串，`truncated` 为 true，旁边的文件字节和原文一致。`text` 里的头尾合计 1500 个字符，另加一句截断说明。对一个短字符串，`truncated` 为 false，`text` 与原文相同，不写文件。落盘失败时 `truncated` 为 true，`full_path` 为空，模型侧正文不含那份超长原文。

验证。

- 单测。覆盖上面三件事，再加退出码被原样放进信封，读文件分页不调用落盘。
- 现场。在临时目录调用这个函数，读回那个文件。通过条件是文件内容和输入一致，返回结构带齐五个字段。
- 性能。指标是交回调用方的头尾字符数，不含截断说明。探针是 60000 个字符的输入。基线是截断前的 60000。失败线是头尾合计长于 1500，或返回正文里仍含输入的中间一段。

## bt-read

依赖 `bt-truncate`。

改这些文件。

- 注册表加入 `read_file` 和 `search_files` 两行，参数按上文。
- 安装包执行这两件事，经确认卡和 `finish` 把信封交回任务。`desktop/executor.py`、`desktop/confirm_local.py`、`backend/app/services/local_action.py`、确认卡展示（`frontend/src/components/ChatWindow.tsx` 和安装包里识别动作名的脚本）。
- `backend/app/tasks/job.py` 里缺设备的拒绝，覆盖这两个名字。
- 单测和 `verification/desktop/`。这一支还不删 `desktop.open`。

这一支做成的一件事是模型能在确认后读到文件或搜索结果。

你看到的结果。在测试根里放一个三行文件。模型调用 `read_file`。卡上有路径。确认一次之后，下一轮模型消息里有这三行和行号。把路径指到根外面，结果是错误，文件列表和正文都没有。把路径指到目录，结果里有子项名字，超过 500 项时 `truncated` 为 true。`search_files` 用 `target=files` 能找到这个文件名，用 `target=content` 能找到文件里的一行。网页 `invoke` 这两个名字被拒绝。

验证。

- 单测。断言模型可见正文、卡出现一次、根外拒绝、目录列出、搜索命中。不断言安装包内部调用了哪个私有函数。
- 现场。走后台任务和假安装包。假包记录武装许可，并按许可把文件字节贴进 `finish`。通过条件是任务回到模型时，工具消息等于那次读取的正文，且 `perform` 只被调用一次。
- 性能。指标是读一页时模型消息里的字符数。探针是一个超过 100000 字符的单行文件，`limit` 给 2000。先在 `release` 上确认现有桌面结果只有请求号那一句。失败线是这一页交回的 `text` 长过 100000，或 `truncated` 不为 true。
- 形式化。给读取补一张状态图：待执行，确认中，已出结果。TLA 保持 `WebStillDenied` 和一次武装只读一次。图和 `check.py` 放在 `verification/desktop/` 或它旁边的新目录，由该目录的 `check.py` 跑 TLC。

## bt-write

依赖 `bt-read`。

改这些文件。

- 注册表加入 `write_file` 和 `patch`。
- 安装包执行精确替换和整文件写。服务器按任务和路径记下最后一次完整读取的内容哈希。
- 删掉 `desktop.open` 的行、模型名、`write_parts` 分支、安装包打开动作和测试、TLA 里的这个名字。
- `verification/desktop/check.py` 里写死 `desktop.open` 的句子改到新动作，或随这个名字一起删除。

这一支做成的一件事是模型能在确认后改文件，并且屏幕上的「打开」不再作为工具存在。

你看到的结果。未完整读过的已有文件，`write_file` 返回拒绝，磁盘字节不变，不出现确认卡上的执行。完整读过之后，确认卡写明路径。确认后文件变成 `content`。读取之后、确认之前若有人改了文件，写被拒绝，磁盘保持那次新改动。`patch` 在 `old_string` 精确出现一次时只换那段。出现零次或两次且没有 `replace_all` 时，文件不变。`replace_all` 为 true 时，每一次精确命中都换成 `new_string`。模型清单里没有 `desktop_open`。`xdg-open` 不再被这个任务调用。

验证。

- 单测。上面每一种磁盘结果各一条。哈希不一致时断言文件字节等于外部改动，不等于模型要写的内容。
- 现场。假安装包在写之前回报当前哈希。通过条件是拒绝路径上 `perform` 没有被调用，成功路径上调用一次，任务里的工具消息含 `error` 或含写入后的短结果，不含整份大文件。
- 性能。指标是确认之后交回模型的头尾字符数，不含截断说明。探针是一份 60000 字符的 `content`。失败线是头尾合计长于 1500，或 `truncated` 与 `full_path` 对不齐。写进磁盘的字节数要等于 `content`，这条在单测里断言。
- 形式化。状态图加上「没有基线或哈希变了则不写」。TLA 不变式至少包括写一次、网页拒绝、过期指纹不写。`desktop.open` 的旧不变式随名字删除，不留一个永远为真的空动作。

## bt-terminal

依赖 `bt-write` 的栈，行为上只依赖 `bt-truncate` 和注册表。

改这些文件。

- 注册表加入 `terminal` 和 `process_manage`，删掉 `desktop.run`。
- 安装包运行命令并收集输出。超时则杀掉并带回已有输出。后台进程按 `session_id` 保存，供后四个动作使用。
- `write_parts`、缺设备拒绝、卡的展示、TLA 和 `check.py` 里的 `desktop.run`。
- 不改 `mail.send` 和 `errand.place`。

这一支做成的一件事是模型在确认后拿到命令输出，并且旧的「运行且不回输出」不再存在。

你看到的结果。确认 `echo hello` 之后，模型看到 `hello` 和退出码 0。`sleep 30` 且 `timeout` 为 2 时，5 秒内回到结果，退出码 124，进程已经不在。`background` 为 true 的命令立刻给出 `session_id`，这一轮不等待。随后 `log` 能看到输出，`submit` 把一行送进标准输入，`wait` 在退出后给出退出码，`kill` 使进程停止。`workdir` 在根外时命令不启动。模型清单里没有 `desktop_run`。标准输出不再被丢掉。

验证。

- 单测。退出码、超时、后台会话、四个动作、根外 `workdir`、第二次确认不运行。
- 现场。假安装包按许可执行一条短命令并贴回输出。通过条件是工具消息含该输出和退出码，`perform` 一次。另一次现场用真实的短进程（测试里的 `echo` 和一次会超时的 `sleep`）在临时根上跑，不经过网页。
- 性能。指标是从启动到工具结果返回的时间，以及超长输出时头尾的字符数。探针是 `sleep 30` 配 `timeout=2`。超长输出另用一条先写出超过 50000 字符、再 `sleep` 的命令。先在 `release` 上确认 `desktop.run` 不返回程序输出。失败线是返回时间大于 5 秒，或退出码不是 124，或头尾合计长于 1500。
- 形式化。状态图覆盖前台超时杀掉、后台仍在跑、`kill` 之后不再有输出增长。TLA 不变式包括一次确认只启动一次，网页拒绝，超时后进程不处于运行。

## 实现窗口要做的验证

每一支都跑它点名的单测，并用后台任务或假安装包装一次现场。单测绿不够。现场的通过条件写在该支的「你看到的结果」里。

性能探针先在该支的基线上量，再量这一支。失败线写在各支里。没有失败线的数字不算过。

形式化沿用仓库里的 TLA 和状态图，不新起一套框架。`bt-read`、`bt-write`、`bt-terminal` 各交一张状态图和一次 TLC。删掉旧动作名的那一支，同时改掉 `verification/desktop/check.py` 对这个名字的锚定。决策记录要求的 pstack 检查，就是这些 `verification/*/check.py`。

交互有变的三支，操作者看过才合。没有单独的部署请求，不部署。
