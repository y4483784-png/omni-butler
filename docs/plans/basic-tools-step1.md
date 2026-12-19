# 基本工具第一步

本文只定计划，不改产品代码。对应 PR 只含本文。不实现，不部署。这一份计划 PR 保持不合并。

后面的实现窗口按 2026-11-19 计划继续往下做，不要求每一支都等操作者再说一次「合」。出处 `docs/envisioned-product/2026-11-19/plan.md` 第 41 到 42 行。父代理可以审过一支就合并，不必再向操作者要一次新的合并提示。那份授权属于父代理。本文不是那次审阅。`docs/envisioned-product/` 里的文件这一步不动。没有单独的部署请求，不部署。

Hermes 源码是 NousResearch/hermes-agent 提交 `b8fc393c2430d8dd4d9faa051d0696919653a320`（2026-12-10，提交说明 `refactor(env_loader): review folds on the one-home resolver`）。下文 Hermes 路径都相对于这棵树。本仓库对照 `release` 的 `40c60c3`。

能抄就抄，实在不能抄源代码再自己实现。实现窗口打开这份提交里的文件来改，不按本文的转述重写。本文和源码不一致时，以源码为准。例外只有「搬不过来」那一张表，以及文末仍未定的两件事。

## 这一步改什么

后台任务每轮直接给模型的工具，从现在的九个，换成九个里去掉 `desktop.open` 和 `desktop.run`，加上 Hermes 文件和命令那六个：`read_file`、`write_file`、`patch`、`search_files`、`terminal`、`process_manage`。

`desktop.run` 换成 `terminal`。现在的运行只在安装包里启动一个程序加参数，标准输出不回到模型。`terminal` 把 Hermes 的返回值交回模型。

`desktop.open` 换成文件工具。现在的打开是在用户屏幕上打开文件，文件内容不回到模型。文件工具把 Hermes `read_file` 的返回值交回模型，不再调用 `xdg-open`。

确认卡留着。这一步六个新工具仍都要确认，除非操作者另定。注册收成一张表。过长结果用 Hermes `tools/results.py` 的截断。工具搜索这一步只定设计。基本工具每轮都在模型看得到的清单里。

技能、第二步的专用小工具、第三步 MCP、浏览器、看板、生图、语音、看屏幕点击，都不在这一步。这些文件不引进来，因为不在范围内，不是因为要自己重写六个工具。

## 落地顺序

行为上，`bt-registry` 从 `release` 长出来。`bt-truncate` 等注册表。`bt-read` 等截断，并打通结果回模型的那条路。`bt-write` 等 `read_file`，因为覆盖写要用 Hermes 的完整基线。`bt-terminal` 只依赖注册表、截断和这条回传。它不依赖写文件。

这五支都会改注册、确认卡和安装包。落地排成一条栈。

1. `bt-registry`
2. `bt-truncate`，叠在 `bt-registry`
3. `bt-read`，叠在 `bt-truncate`
4. `bt-write`，叠在 `bt-read`。这一支删掉 `desktop.open`
5. `bt-terminal`，叠在 `bt-write`。这一支删掉 `desktop.run`

这一步做完仍然没有证明的事，列在文末「打开的决定」。工具搜索的实现和检查点不在这五支里。

## 两个形状

形状甲，采用。一张 `ToolRow` 表。模型名、说明、参数、在哪跑、要不要确认，都是这一行的字段。`job_tools` 只读这张表。确认之后，安装包调用已拷贝的 Hermes 函数，再把返回值写回同一任务。

形状乙，不采用。留下 `CONFIRM_ONLY`，文件工具再开第三处清单。

执行地点采用安装包。服务器只保存 Hermes 函数已经返回的结果。不采用把这六个放进服务器上的 `sandbox`。那个沙箱碰不到用户机器上的文件。

## 现在有什么

模型在后台任务里看到的名字，由两处拼出来。

`backend/app/agents/harness/constitution.yaml` 第 84 到 90 行的 `omni.allowed_tools` 是 `kb`、`web`、`web_fetch`、`calendar`、`sandbox`。这五个在 `backend/app/agents/tools/registry.py` 的 `ensure_builtin_tools`（第 37 到 44 行）里注册。`desktop.open` 和 `desktop.run` 不是注册项。

`backend/app/services/loop_round.py` 第 40 到 46 行另有 `CONFIRM_ONLY` 和点号到下划线的映射。`job_tools`（第 247 到 276 行）先抄宪法名单，再接上 `mail.send`、`errand.place`、`desktop.open`、`desktop.run`。`backend/tests/test_loop_job.py` 第 880 到 901 行锁着这九个模型名。

确认之后的执行到不了模型真正要的正文。这条链路今天只认识两个动作，而且把结果写成固定的一句。

- `backend/app/api/desktop.py` 的 `LocalRequest`（第 56 到 65 行）只有 `session_id`、`action`、`device_id`、`local_target`、`local_args`、`confirm_token`、`request_id`。`extra="ignore"`。多出来的结果字段会被丢掉。
- `LOCAL_ACTIONS` 只有 `desktop.open` 和 `desktop.run`（`backend/app/services/local_action.py` 第 39 行）。安装包里的同名元组在 `desktop/actions.js` 第 1 行，按钮在 `desktop/preload.js` 第 4 行。
- `parse_local_action`（`local_action.py` 第 90 到 109 行）拒绝这两个名字以外的动作，并且只解析目标、参数和设备。
- `finish_local`（第 247 到 281 行）用 `action.in_(LOCAL_ACTIONS)` 过滤，不接收工具结果。它把 `request_id` 交给 `_resume_same_job`。
- `store_desktop_result`（`loop_round.py` 第 704 到 712 行）永远写 `已写入：{request_id}`。`lookup_desktop_write`（第 922 行）和 `reconcile_parked_writes`（第 1026 行）也写这一句或「结果未知」。
- `desktop/confirm_local.py` 第 50 到 53 行的 `finish` 请求体只有动作和 `request_id`，没有 Hermes 返回值。`desktop/executor.py` 的 `perform`（第 6 到 24 行）返回布尔。`run_argv` 不收集标准输出。

`write_parts` 对这两个动作保存 `device_id`、`local_target`、`local_args`（`schedule_confirm.py` 第 97 到 104 行）。`write_scope` 看到 `local_target` 就把范围写成 `desktop:user:{user_id}`（第 166 到 168 行）。

网页会话不能执行本机工具。`local_tool_denial` 在 `surface.py` 第 20 到 23 行。`gateway.invoke` 在执行前调用它（`gateway.py` 第 182 到 184 行）。

决策记录里已定的是五种任务状态、同一指纹一条确认、表面由服务器认出（`decision-trail.md` 第 11、13、15 行）。桌面怎么打包仍待定（第 29 行）。这一步不选 Electron 或 Tauri。

## 能抄就抄

实现窗口从 `b8fc393c2430d8dd4d9faa051d0696919653a320` 拷贝下面这些文件，调用里面的函数。不按本节的句子重写一份。

直接拷贝：

- `tools/file_tools.py` 的 `read_file_tool`（第 668 行）、`write_file_tool`（第 930 行）、`patch_tool`（第 1026 行）、`search_tool`（第 1125 行），以及 `READ_FILE_SCHEMA`、`WRITE_FILE_SCHEMA`、`PATCH_SCHEMA`、`SEARCH_FILES_SCHEMA`。
- `tools/file_operations.py`、`tools/file_operations_common.py`、`tools/file_operations_search.py`。没有 pin 过的 `rg` 时，用搜索文件里已经写好的 grep/find 后备。不另写目录遍历。
- `tools/file_tools_read_tracking.py` 的 `_note_read_coverage`（第 448 行）、`_mark_full_write_baseline`（第 369 行）、`_has_full_write_baseline`（第 383 行）、`_carry_full_write_baselines`（第 403 行）。
- `tools/file_tools_write_guards.py` 的 `_stale_overwrite_blocker`（第 585 行）和 `_stale_write_refusal`（第 628 行）。`write_file_tool` 在写入前调用阻断（`file_tools.py` 第 964 到 966 行），成功后调用 `_mark_full_write_baseline`（第 986 行）。`patch_tool` 成功后调用 `_carry_full_write_baselines`（第 1097 行）。
- `tools/fuzzy_match.py` 和 `tools/patch_parser.py`。`patch_tool` 会走到它们。不把精确替换单独重写成另一个函数。
- `tools/results.py` 的 `truncate_head_tail`、`maybe_persist_tool_result` 和 `PINNED_THRESHOLDS`。
- `tools/terminal_tool.py` 的前台超时和后台规划，以及 `terminal_backends/environment.py` 第 565 到 572 行。过截止时间就杀掉进程，带回已有输出，退出码 124。
- `tools/process_manage_tool.py` 和它调用的 `process_registry` 方法，包括 `log`、`wait`、`submit`、`kill` 以外、源码里已经有的动作。

`read_file` 的参数、目录列表、负偏移和分页以拷贝来的 `READ_FILE_SCHEMA` 和 `read_file_tool` 为准。`write_file` 成功之后，同一任务的下一次整文件写把这次写入当成完整基线，不必再读一遍，除非磁盘上的文件又变了。`patch` 在任务已经掌握被替换前的全部字节时，把基线带到写完后的内容上。超过一页的文件，连续分页从第 1 行盖到最后一行，算完整读过。只读了一页，或某一页是遮过的预览，不算。这是 `_note_read_coverage` 的 docstring（第 448 到 455 行）和 `_stale_overwrite_blocker` 的 docstring（第 585 到 594 行）。不要改成「服务器只记最后一次完整读取的哈希」，那会让超过 2000 行的文件永远不能覆盖写，也会丢掉「自己的 write_file 就是基线」。

记账函数在安装包里跑，紧挨着文件。不把基线存到服务器。Hermes 把账记在进程内存里。本仓库每次确认都会新开一个 `python -m desktop.confirm_local`（`desktop/main.js` 第 134 到 138 行）。原因是进程一退出，内存账就没了，下一次写会像从没读过。适配只把这份账在调用前后读出、写回安装包磁盘上的同一结构。合并区间、哈希比对、盲补丁这些函数体仍用拷贝。不在服务器上重写一套哈希。

安装包的 `PYTHONPATH` 是仓库根（`desktop/main.js` 第 138 行），不是 `backend`。拷贝来的模块放在这个路径能 import 的位置。不要只放进 `backend/app/agents/tools/`，否则安装包进程 import 不到。

## 搬不过来的地方

下面每条都是源码在这个仓库里跑不起来的原因。适配尽量薄。能调用的 Hermes 函数仍然调用。

1. 模型调用和 Hermes 处理函数中间隔着确认卡和 HTTP。Hermes `registry.dispatch` 在同一进程里调用处理函数。本仓库 `LocalRequest` 会丢掉未知字段，`store_desktop_result` 不看返回值。适配给 `LocalRequest` 和 `finish` 加上结果字段，`store_desktop_result`、`lookup_desktop_write` 和第 1026 行那次写回改存 Hermes 返回的正文。不把正文改写成「已写入」。`request_id` 仍留下对账。`parse_local_action` 和 `LOCAL_ACTIONS` 要认识六个新名字，并且接受 Hermes 的参数，不能只接受 `local_target` 加 `local_args`。`desktop/actions.js` 和 `desktop/preload.js` 的名字表一起改。`write_parts` 把将要执行的参数放进指纹。`write_scope` 不能只认 `local_target` 这一个键。
2. 文件在用户机器上。`file_tools._create_terminal_env_for_file_ops` 会按 Hermes 配置选 Docker 或 SSH。那些后端和服务器上的 `sandbox` 都看不到这台磁盘。适配是在安装包里用本机文件操作调用已拷贝的函数。不另写读文件。
3. Hermes 的批准弹窗和 `--yolo`。人在确认卡上已经确认，安装包里没有 `approval.gate`。跳过那次弹窗。过期写和路径拒绝仍走已拷贝的守卫。
4. `_PerAgentTracker` 的托管沙箱前缀。安装包不是 Hermes 的托管代理。用任务 id 调用已拷贝的记账函数。
5. 始终生效的文件夹允许根。Hermes 写路径只在设置了 `HERMES_WRITE_SAFE_ROOT` 时受限，读用的是拒绝名单。允许根包在已拷贝的调用外面。空清单是拒绝还是随操作系统，仍未定。
6. `tools/read_extract.py` 依赖的 anydoc 不在本仓库，这一步不加这个依赖。拷贝来的 `read_file_tool` 保持它自己在缺依赖时的失败。不另写一个只读纯文本、把抽取分支删掉的 `read_file`。
7. `process_manage` 的 `handoff` 把进程交给 Hermes 子代理的父代理。安装包没有这个父代理。保留拷贝来的失败返回。不为了收成四个动作而删掉源码里的其他动作。

检查点这一步不建。`agent/tool_executor.py` 第 1057 到 1058 行在编辑落在用户电脑上时直接返回，不做这台机器的快照。文件工具自己也不调用 `checkpoint_manager`。这是范围，不是重写文件工具。

工具搜索这一步不实现。以后做的时候拷贝 `tools/deferral.py` 和 `tools/tool_search_catalog.py`，不自己写一套检索。

## 确认卡怎么挂上

六个新工具这一步的 `confirm` 都是 `always`。这不是定案。操作者还没有决定 `read_file`、`search_files`，以及 `process_manage` 的 `log` 和 `wait`，是不是每次都要确认。在操作者决定之前，这一步仍全部确认。原因是现在的安装包只在 `kind == armed` 时运行（`executor.py` 第 7 到 8 行）。免确认需要另一条仍绑定设备、网页仍调用不到的通道。那条通道不在这五支里。

写、补丁和 `terminal` 的确认不能拿掉。它们换掉的是今天每次都要确认的打开和运行。

卡片仍是桌面卡。上面要有工具名和给人看的参数摘要。指纹对完整参数做哈希。`mail.send` 和 `errand.place` 的卡不动。

同一次确认只执行一次。网页 `invoke` 仍拒绝 `runner=package` 的名字。`perform` 在跑完已拷贝的函数之后，把返回值交给 `finish`。模型下一轮看到的是这个返回值。

## 注册表

一行一个工具。字段是 `name`、`model_name`、`description`、`parameters`、`runner`（`server` 或 `package`）、`confirm`（`never`、`always` 或 `calendar`）、`execute`。说明和参数从拷贝来的 Hermes schema 来，不在本仓库另写一套短说明。

`kb`、`web`、`web_fetch`、`sandbox` 是 `server` 加 `never`。`calendar` 是 `server` 加 `calendar`，写动作集合仍是 `loop_round.py` 第 59 到 73 行。`mail.send` 和 `errand.place` 仍走现在的领取，不改成安装包。六个新工具是 `package` 加 `always`，直到操作者改第 2 条未定事项。

`job_tools` 的成员是宪法 `allowed_tools` 加上 `confirm=always` 的行。`web_constraint=forbid` 仍只去掉 `web` 和 `web_fetch`。`bt-registry` 做完时，九个名字和现在相同。桌面两行先占着今天的空参数。Hermes 的完整参数随该工具的那一支一起拷进来。

`gateway.invoke` 对 `runner=package` 直接拒绝。这些名字不写进 `omni.allowed_tools`。`claim_call` 读这一行的 `confirm`。

`visibility` 取值 `always` 或 `deferred`。这一步每一行都是 `always`。以后的外部工具用 `deferred` 写进同一张表。至少有一行 `deferred` 时才加上 `tool_search`、`tool_describe`、`tool_call`（`tools/tool_search_catalog.py` 第 18 到 21 行）。六个基本工具不能改成 `deferred`。桥的实现不在这五支里。做的时候拷贝 `tools/deferral.py`，不自己写。

## 长结果

用拷贝来的 `tools/results.py`，不另写截断器。命令、进程和搜索走 `truncate_head_tail` 和 `maybe_persist_tool_result`。阈值用这份文件里的 `DEFAULT_MAX_BYTES`（50000，第 163 行）和 `DEFAULT_PREVIEW_SIZE_CHARS`（1500，第 60 行）。头的比例用 `HEAD_RATIO`（第 219 行）。说明句在 1500 之外，和 `truncate_head_tail` 的 docstring 一致。

`read_file` 保持 `PINNED_THRESHOLDS` 里的无限阈值（第 54 到 55 行），避免落盘后再读再落盘。分页和 `next_offset` 用拷贝来的 `read_file_tool`。目录上限用 `DIR_LISTING_MAX_ENTRIES`（`file_operations_common.py` 第 337 行）。

现有 web、kb、sandbox 的字数上限不动。短结果不落盘。

## 文件夹边界怎么执行

允许根不是从 Hermes 六个工具里拷出来的，见搬不过来的第 5 条。检查放在已拷贝的调用外面。展开 `~`，解析符号链接。路径等于某个允许根，或是它的子路径，才继续。否则返回工具错误，文件不改，命令不启动。

不扫描 `command` 字符串里的路径。命令仍可能 `cd` 出去。这一步不把命令关进沙箱。

测试注入一个临时根。生产清单空着时怎么做，见打开的决定第 1 条。建议是拒绝并说明还没有允许的文件夹。这只是建议，不是定案。

## 打开的决定

这两件保持未定。实现窗口不要替操作者选。

1. 空的文件夹允许清单是拒绝，还是像今天的 `desktop.open` 那样操作系统允许什么就碰什么。建议是拒绝。现场验收用测试根。
2. `read_file`、`search_files`，以及 `process_manage` 的 `log` 和 `wait`，要不要每次确认。这一步在操作者决定之前仍是六个工具全部确认。

沙箱换执行地点、要不要给 `read_extract` 装 anydoc、要不要做用户磁盘快照，都不在这五支里。它们不是上面这两件未定事项。

## bt-registry

依赖 `release`。

改这些文件。

- `backend/app/agents/tools/registry.py` 把 `ToolSpec` 收成上面的行。
- `backend/app/services/loop_round.py` 删掉 `CONFIRM_ONLY` 和名字映射。`job_tools` 和 `claim_call` 改读这张表。
- 现有五个服务器工具的注册行补上 `runner` 和 `confirm`。不改它们的执行函数。
- `backend/tests/test_loop_job.py`、`backend/tests/test_tool_contract.py`。

这一支做成的一件事是同一张表吐出和现在相同的工具清单。

你看到的结果。允许检索时模型仍看到那九个名字。禁止检索时仍没有 `web` 和 `web_fetch`。`desktop.open` 仍出确认卡，模型看到的仍是 `已写入：` 加请求号。网页 `invoke` 这两个名字仍被拒绝。

验证。

- 单测。`test_job_tools_names_match_the_provider_pattern` 仍通过。日历写仍是确认卡，日历读仍执行。
- 现场。后台任务跑一轮 `desktop.open`。通过条件是武装一次，`perform` 一次，第二次确认不再执行，模型看到的仍是请求号那一句。
- 性能。先在 `release` 上记下 `job_tools` 两种检索约束的序列化字节。这一支之后字节数之差是 0。

## bt-truncate

依赖 `bt-registry`。

改这些文件。

- 把 `tools/results.py` 里上面点名的函数拷到安装包 `PYTHONPATH` 能 import 的模块。不在 `backend/app/agents/tools/` 里新写一个截断器当作唯一实现。
- 对应单测，对拷贝来的函数。

这一支不把截断接到 kb、web 或现在的桌面确认上。

你看到的结果。超过 50000 字符时，头尾合计 1500，另加拷贝来的那句说明，旁边的文件和原文一致。短字符串不写文件。落盘失败时模型侧正文不含超长原文。`read_file` 的分页不再落一份。

验证。

- 单测。长、短、落盘失败，以及 `read_file` 不进入 `maybe_persist_tool_result` 的落盘。
- 现场。在临时目录调用拷贝来的函数，读回那个文件。通过条件是文件内容和输入一致。
- 性能。探针是 60000 个字符。失败线是头尾合计长于 1500，或正文里仍含输入的中间一段。

## bt-read

依赖 `bt-truncate`。

改这些文件。

- 拷贝 `read_file_tool` 和 `search_tool` 以及它们点名的文件操作。注册表加入这两行，参数用拷贝来的 schema。
- 打通回传。`backend/app/api/desktop.py` 的 `LocalRequest`，`local_action.py` 的 `LOCAL_ACTIONS`、`parse_local_action`、`finish_local`，`loop_round.py` 的 `store_desktop_result`、`lookup_desktop_write` 和第 1026 行，`desktop/confirm_local.py` 的 `finish` 请求体，`schedule_confirm.py` 的 `write_parts` 和 `write_scope`，`desktop/actions.js`，`desktop/preload.js`。
- `backend/app/tasks/job.py` 里缺设备的拒绝，覆盖这两个名字。
- `verification/desktop/check.py`。若 `confirm_local.py` 里 `if not perform(` 的位置变了，同时改 `verification/desktop-open/check.py`。这一支还不删 `open_with_xdg`，也不删「打开测试文件」按钮。

这一支做成的一件事是确认之后，模型看到的是 Hermes `read_file` 或 `search_files` 的返回值，不是「已写入」。

你看到的结果。测试根里一个三行文件。确认一次之后，下一轮工具消息含这三行和行号，并且等于拷贝来的函数对这个文件的返回。路径在根外时是工具错误，不列出、不读。目录列出子项。超过 `DIR_LISTING_MAX_ENTRIES` 时带截断。`search_files` 的两种 `target` 能找到文件名和其中一行。网页 `invoke` 被拒绝。记账写在安装包磁盘上。只读第一页时，覆盖写仍会被 Hermes 阻断。这一点的通过放在 `bt-write`。

验证。

- 单测。模型可见正文、卡一次、根外拒绝、目录、搜索。不断言私有函数的调用顺序。
- 现场。假安装包把 Hermes 返回值贴进 `finish`。通过条件是工具消息等于该返回值，不是 `已写入：`，并且 `perform` 一次。
- 性能。探针是超过 100000 字符的单行文件。失败线是交回的一页比拷贝来的 `read_file_tool` 对同一文件的返回更长，或该返回标记了截断而消息里没有。
- 形式化。状态图是待执行、确认中、已出结果。TLA 保持 `WebStillDenied` 和一次武装只执行一次。`check.py` 仍由该目录跑 TLC。

## bt-write

依赖 `bt-read`。

改这些文件。

- 拷贝 `write_file_tool`、`patch_tool`、`fuzzy_match.py`、`patch_parser.py` 和记账、写守卫。不在服务器上记「最后一次完整读取的哈希」。
- 删掉 `desktop.open` 的行、模型名、`write_parts` 里的打开分支、`xdg-open` 路径，以及测试和 TLA 里的这个名字。
- `verification/desktop/check.py` 和 `verification/desktop-open/check.py`。后者现在锚定 `open_with_xdg`、`if not perform(` 和「打开测试文件」（`verification/desktop-open/check.py` 第 72、75、87 行）。名字删掉时这些锚定一起改，不留一个永远为真的空检查。

这一支做成的一件事是确认之后按 Hermes 的写和补丁改文件，屏幕上的「打开」不再是工具。

你看到的结果。没有完整基线的已有文件，`write_file` 返回 `_stale_write_refusal` 那种拒绝，磁盘不变。同一任务里把超过一页的文件从第 1 行连续读到最后一行之后，`write_file` 可以覆盖。只读一页则仍然拒绝。成功的 `write_file` 之后，同一任务不再读也能再写一次，除非磁盘上的文件变了。成功的 `patch` 在任务写前掌握全部字节时，下一次 `write_file` 不必先读。外部改动之后的写被拒绝，磁盘保持那次外部改动。模型清单里没有 `desktop_open`。

验证。

- 单测。上面每一条磁盘结果。比对的是拷贝来的 `_has_full_write_baseline` 和 `_note_read_coverage` 的结果，不是另写的哈希函数。
- 现场。两次确认分属两个 `confirm_local` 进程。通过条件是第一页之后的写被拒绝，连续读完之后的写成功，并且成功写之后的再写不再要求读。工具消息是 Hermes 的短返回，不含整份 `content`。
- 性能。探针是 60000 字符的 `content`。失败线是工具消息里出现这 60000 字符，或磁盘字节数不等于 Hermes `write_file` 写下去的字节数。不要把「消息被截成 1500」当成这条的通过条件。写入结果本身是短的。
- 形式化。状态图加上没有基线则不写、自己的写入成为基线、连续分页成为基线。TLA 包括写一次、网页拒绝、过期指纹不写。

## bt-terminal

依赖 `bt-write` 的栈。行为上依赖回传和截断，不依赖写文件。

改这些文件。

- 拷贝 `terminal_tool` 的超时与后台规划、`environment.py` 的杀死并带回输出，以及 `process_manage_tool.py` 和它用到的 registry 方法。
- 删掉 `desktop.run`。`write_parts`、缺设备拒绝、卡的展示、TLA 和 `check.py` 里的这个名字一起改。
- 不改 `mail.send` 和 `errand.place`。

这一支做成的一件事是确认之后模型拿到 Hermes 终端返回值，旧的「运行且不回输出」不再存在。

你看到的结果。`echo hello` 的工具消息含 `hello` 和退出码 0，并且等于拷贝来的前台收尾对这条命令的返回。`sleep 30` 且超时 2 秒时，5 秒内回到结果，退出码 124，进程已经不在。源码里超过前台上限就改成后台的那段保持原样，不改成「直接报错且不启动」。`log`、`wait`、`submit`、`kill` 按拷贝来的函数做事。`wait` 超时不停进程，`process_running` 仍为 true（`process_registry.py` 第 1685 到 1687 行）。`workdir` 在测试根外时命令不启动。模型清单里没有 `desktop_run`。

验证。

- 单测。退出码、超时杀掉、后台会话、`wait` 超时不停、根外 `workdir`、第二次确认不运行。动作集合和拷贝来的 `PROCESS_SCHEMA` 一致。
- 现场。假安装包把 Hermes 返回值贴回。通过条件是工具消息含该输出和退出码，不是 `已写入：`，`perform` 一次。另一次用测试里的 `echo` 和会超时的 `sleep` 在临时根上跑。
- 性能。探针是 `sleep 30` 配 `timeout=2`，以及一条先写出超过 50000 字符再超时的命令。失败线是返回时间大于 5 秒，退出码不是 124，或超长输出的头尾长于拷贝来的 `truncate_head_tail` 对同一段文本的结果。
- 形式化。状态图覆盖前台超时杀掉、后台仍在跑、`kill` 之后不再有输出增长。TLA 包括一次确认只启动一次，网页拒绝，超时后进程不处于运行。

## 实现窗口要做的验证

实现的人打开 Hermes 那份提交，对着文件拷。本文只负责指出拷哪些、哪些搬不过来。不要只拿本文的句子当规格。

每一支都跑它点名的单测，并用后台任务或假安装包装一次现场。单测绿不够。通过条件写在该支的「你看到的结果」里。

性能探针先在该支的基线上量，再量这一支。失败线写在各支里。

形式化沿用 `verification/` 里的 TLA 和状态图。`bt-read`、`bt-write`、`bt-terminal` 各交一张状态图和一次 TLC。删掉旧动作名时同时改 `verification/desktop/check.py` 和 `verification/desktop-open/check.py`。

没有单独的部署请求，不部署。这一份计划 PR 仍不合并。
