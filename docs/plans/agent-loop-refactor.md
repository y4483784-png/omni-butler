# Omni-Butler 代理循环重构计划

本文只定计划，不改产品代码。对应 PR 只含本文。依据是 `release` @ `6c64827`。

目标是把聊天回合收成一条绑在会话上的持久循环。入口不再先做一次任务分类。确认、桌面完成、中途补充都立刻叫醒这条循环。看门狗只负责崩溃和租约过期后的回收。

四个阶段各自可合并、可回滚。后一阶段依赖前一阶段已经合入 `release`。本计划 PR 不合入执行。操作者明确说开始之后，才按阶段开实现 PR。

## 0. 怎么读

一个勾是一份工作。证据要能打开。嵌套勾是上一勾的子步骤。

测试不够。一个实现 PR 要同时勾完单元、现场、性能三组，才算验证过。现场勾要在真实页面或真实 HTTP 上跑出通过条件。性能勾先在当时的 `release` 上量基线，再写失败线。改了聊天输入交互的阶段，合并前要给操作者看截图。

上游源码只在 `/tmp/refs/` 阅读，不提交进本仓库。移植时保留原许可证声明。Hermes、OpenCode、Pi、nanobot、OpenClaw 是 MIT。Codex 是 Apache-2.0，移植算法时保留 NOTICE。本仓库当前没有根 `LICENSE` 文件。这不改变按上游许可证署名后再移植的要求。

## 1. 现状。全部锚在 `6c64827`

聊天和后台作业现在是两条路。

`POST /api/chat` 在 `backend/app/api/chat.py` `chat`（510）里。非重新生成时先走 `_classify_talk`（361），再 `_commit_user_turn`，再 `_apply_talk`（402）。分类器是 `backend/app/agents/dispatch.py` `classify_message`（154）。它用 `Role.ROUTER` 调一次模型，返回 `supplement`、`redirect`、`new`、`cancel`、`ask`。生产路径里 `classify_message` 只被 `chat.py` 调用。

`_apply_talk` 在 `new` 时 `enqueue_job` 并 `dispatch_task`（`chat.py` 414 到 427）。在 `supplement` 或 `redirect` 时走 `task_run.apply_intent`（`backend/app/services/task_run.py` 518）。`apply_intent` 把新句子直接拼进 `task_runs.goal`（576），中间没有分隔符。它抬高 `intent_version`。若当时已有 `pending` 或 `running` 的调用，且 `effect_ack_at` 为空，它不改持有者，也不设 `continuation_due`（577 到 579）。否则它清掉执行令牌并设 `continuation_due`（580 到 586）。它提交后不调用 `dispatch_task`。

无论分类结果如何，同一次请求仍启动 `run_agent_workflow`（`chat.py` 717 到 733，`backend/app/agents/workflow.py` 392）。前台工作流自己有 `_MAX_ITERATIONS = 4`（`workflow.py` 42）。前台回合由 `task_run.begin_turn`（401）新建 `kind=turn` 的行。`begin_turn` 调用 `_insert_running`（256）。`_insert_running` 会停掉同会话里未完成的 turn，但跳过 `kind=job`（288）。所以一条会话可以同时有一个前台回答和多个后台作业。这正是 `verification/talk/Talk.tla` 保住的行为，包括 `JobSurvivesNewTurn` 和 `JobSurvivesDisconnect`。

`run_agent_workflow` 还被评测调用，见 `backend/app/eval/agent_e2e.py` 239 和 269。第三阶段删聊天引用时，评测入口要先改掉。

后台循环在 `backend/app/tasks/job_body.py`。`_drive_held`（326）在没有步或步已是 `results_ready` 时向模型要下一轮。`save_turn`（`loop_round.py` 277）先把工具调用写成 `pending`，再执行。`_one_pass`（630）按 `position` 逐条处理。读工具走 `begin_read`，然后 `_invoke`，然后 `save_read_result`（396）。需要确认的调用由 `open_cards` 停在 `awaiting_confirm`。桌面工具停在 `awaiting_desktop`。

工具调用状态已经包含 `cancelled` 和 `expired`（`models.py` 185 到 194）。边表已经有 `(awaiting_confirm, cancel_call) -> cancelled` 和 `(awaiting_confirm, expire) -> expired`（`loop_round.py` 117 到 121）。结果文本已经有 `"expire": "已过期"`（`loop_round.py` 53）。`confirm_call`（594）接受 `outcome="expire"`，但生产路径没有调用它。`verification/loop/check.py` 175 到 180 要求 `confirm_call` 调用 `_record_outcome`。`confirm_call` 在 `expire` 时把 claim 标成 `cancelled`（670），没有 claim 状态 `expired`。

`release_schedule_claim`（`schedule_confirm.py` 769）只把 claim 标成 `cancelled` 并提交，不改对应 `tool_calls` 行，也不推进作业。路由是 `POST /api/calendar/confirm-claims/{token}/release`（`calendar.py` 698）。

日历确认成功后，`calendar.py` `_seal_schedule_write`（498）和 `record_create_success`（518）调用 `note_confirmed`（`loop_round.py` 797）。`note_confirmed` 写入“已确认”，并通过 `_apply_confirm_due`（1357）设置 `continuation_due`。它自己不提交，也不调用 `dispatch_task`。作业停在 `waiting_person` 时，要等看门狗。

邮件和跑腿确认走另一条路。`mail_entry.py` 391 和 `errands.py` 247、262 调用 `finish_confirm`，不调用 `note_confirmed`。对应的 `awaiting_confirm` 行要等看门狗里的 `reconcile_parked_writes`（`loop_round.py` 919，由 `watchdog_body.py` 118 到 119 调用）补记。补记可以设 `continuation_due`（1027 到 1028），但仍不派发。同一轮看门狗随后才 `dispatch_task`。

看门狗是 `backend/app/tasks/watchdog_body.py` `run_sweep`（90）。Celery beat `watch-task-runs` 每 60 秒跑一次（`celery_app.py` 53 到 56）。进程内模式同样 60 秒（`inproc_runner.py` 200 到 201）。`run_sweep` 对打开的 `kind=job` 行调用 `dispatch_task`（124）。它不读 `schedule_confirm_claims.expires_at`。`test_waiting_rows_are_left_alone`（`test_watchdog.py` 281）要求未到期的等待行保持等待。

claim 现在的状态是 `open`、`unknown`、`written`、`cancelled`。过期只阻止消费（`schedule_confirm.py` 573）。前端过期只改展示（`frontend/src/utils/scheduleExpiry.ts` 13 到 19）。生产路径从不把 claim 写成过期。

桌面完成已经会立刻叫醒。`desktop_work.py` 在全部调用进入终态后设 `continuation_due` 并 `dispatch_task`（307 到 314）。`local_action.py` `_resume_same_job` 在桌面确认完成后派发（546）。`desktop_devices.py` 118 到 121 的派发发生在设备撤销、取消未完成桌面工作之后。它属于撤销回收。

`_drive_held` 没有步数上限。`_next_seq`（1677）只加一。`config.py` 没有 `job_max_steps`。

作业流在 `backend/app/core/llm.py`。`job=True` 时，只有 `finish_reason` 为 `stop` 或 `tool_calls` 才会被记下来（787）。其他结束原因走 `classify_finish`（279）。`length` 在思考模式或 `Role.JUDGE` 时是基础设施错误，其余情况是结构化错误，两者都会抛出（789 到 794）。流结束后若没见到 `stop` 或 `tool_calls`，再抛一次（827 到 828）。因此 `ToolRoundEnd.finish` 到不了 `"length"`。`_stream_turn` 把 `finish` 记进 `ModelTurn.finish`（`job_body.py` 535 到 601）。`save_turn` 不读 `finish`。

前端在忙碌时不能再发。`ChatWindow.tsx` 171 把 `busy` 传给 `beginSend`。`composerImages.ts` 224 到 229 在 `busy` 时返回 `null`。输入框本身仍可编辑。忙碌时发送按钮被换成 `aria-label="停止"`（449 到 458）。`stopChatStream`（`chatStream.ts` 28）只 abort 这一次 `POST /api/chat` 的 SSE。服务端看到断开后停的是前台 turn 的 generation（`chat.py` 736 到 737）。后台 job 按 Talk 模型继续跑。没有 `POST /api/chat/stop`。取消作业目前靠分类器的 `cancel`。

会话事件已经有 SSE，路由是 `GET /api/sessions/{session_id}/events`（`sessions.py` 82）。前端 `sessionWatch.ts` 订阅它。`_STREAM_WAIT_SECONDS` 是 0.25 秒（`resume.py` 123）。60 秒是看门狗拍。事件流等待仍是 0.25 秒。

最新迁移是 `backend/alembic/versions/0028_desktop_device_origin.py`，`revision = "0028_desktop_device_origin"`。没有 `0029`。`backend/app/core/db.py` 在 `create_all` 之后用 `_sqlite_add_column_if_missing` 和 `_postgres_add_column_if_missing` 给已有库补列（475 起）。新表靠 `create_all`。已有库的新列仍要补。

`calendar` 工具在 `calendar_tool.py` 965 到 972 登记为 `effect="read"`，因为它只起草确认卡。写入动作集合在 `registry.py` 37 到 52，包括 `create`、`update`、`cancel`、`delete`、`rsvp`、`choose`。`sandbox` 在 `sandbox_tool.py` 84 也是 `effect="read"`。第四阶段不能只看 `effect` 决定并行。

`job_tools`（`loop_round.py` 231）每次按 `registry.model_rows` 的 `_ORDER` 现算工具表。`web_constraint=forbid` 时去掉 `web` 和 `web_fetch`。会话行没有冻结的工具顺序。

前台回答的模型输入在 `chat.py` 683 到 693 组装。`_prepare_session_context`（162）按消息表读出此前的用户句和助手句。`load_memory_prompt`（`backend/app/services/memory.py` 621）取出长期记忆。`build_context`（`backend/app/agents/context/assembler.py` 90）生成 `answer_history`、来自 `sessions.context_summary` 的 `summary_block`、来自 `sessions.working_state` 的 `working_block`，以及 `memory_block`。`working_state` 由 `backend/app/agents/context/working_state.py` `load_working_state`（11）读出。`workflow.py` 在 705 和 729 调用 `compose_answer_messages`。`compose_answer_messages`（`assembler.py` 191）用 `inject_system_memory`（`memory.py` 632）写入记忆。

回合结束后，若助手文本已落库且未停止，`chat.py` 在 generation 为 `completed` 时调用 `_remember_turn_isolated`（456）。该函数内部调用 `remember_from_turn`（1003 到 1013）。同一次收尾总是调用 `_refresh_context_isolated`（481）。收尾在 1015 到 1028 调用 `_refresh_context_isolated`。`remember_from_turn` 在 `status != "completed"` 时返回 0（`memory.py` 661 到 662）。

后台作业转录是 `job_body.py` `_transcript`（469）。它从 `job.goal` 起笔，再追加该作业自己的工具步。它不读会话里更早的用户句和助手句，不读 `context_summary`，不读 `working_state`，也不读长期记忆。`wire_job_messages`（`llm.py` 380）只按已有 `role` 转发，不补系统提示。作业结束由 `commit_job_output`（44）写入助手消息。`job_body.py` 不调用 `remember_from_turn`，也不调用 `refresh_session_context`。

上下文压缩在 `backend/app/agents/context/summary.py` `refresh_session_context`（91）。它在聊天回合结束后由 `chat.py` 调用。作业循环 `_request` 不走这条压缩。现有预算阈值是 `context_compact_ratio`，默认 0.85（`config.py` 113），环境变量是 `CONTEXT_COMPACT_RATIO`。第四阶段的后台压缩假定这条摘要路径还在。

一条会话可以同时有多个打开的 `kind=job`。`enqueue_job`（`resume.py` 468）调用 `open_alongside`（`task_run.py` 359），`stop_others=False`。`_insert_running` 在停掉同会话未完成行时跳过 `kind=job`（288）。`open_jobs`（386）按 `generation` 列出同会话全部打开作业。分类器 `_resolve`（`dispatch.py` 136）在多个打开作业且没有 `target_generation` 时改成 `ask`。`apply_intent`（518）只改一个 `generation` 的 `goal`。

## 2. 对照简报后必须改掉的锚点

这些是源码和简报不一致的地方。计划按源码写。

| 简报 | 源码 | 计划采用 |
| --- | --- | --- |
| Hermes `prompt_cache_boundary.py` 负责冻结工具顺序 | 该文件只登记 Anthropic 提示的稳定前缀。冻结 `tools[]` 并写入会话的是 `agent/tool_snapshot.py` `persist_agent_tool_names`（218） | 第四阶段移植 `tool_snapshot.py` 的冻结规则。`prompt_cache_boundary.py` 只作为稳定前缀的旁证 |
| OpenClaw `worker/embedded-agent-steering.ts` | 实际路径是 `src/worker/embedded-agent-steering.ts` | 按实际路径移植回执状态 |
| 桌面完成后要新增立即派发 | `desktop_work.py` 307 到 314 和 `local_action.py` 546 已经 `dispatch_task` | 第二阶段把这次派发改成先响门铃再派发。不重做桌面完成检测 |
| `cancelled` 和 `expired` 要新加到工具调用 | 调用状态和边已经在 `loop_round.py` | 第一阶段只补调用方。claim 还没有 `expired` 状态，第一阶段要补上 |
| 60 秒等待都来自事件流 | 事件流等待是 0.25 秒。60 秒是 `run_sweep` | 门铃替换看门狗拍。`sessions.py` 的 0.25 秒轮询保持不动 |
| `length` 已经进入 `ToolRoundEnd.finish` | `llm.py` 787 到 828 在作业流里对 `length` 直接抛错 | 第一阶段先让作业流交出 `finish="length"`，再拒绝执行截断调用 |
| 确认后等待只发生在日历卡 | 邮件和跑腿确认也不立刻派发，还要等 `reconcile_parked_writes` | 第一阶段让邮件和跑腿确认也立刻记结果并派发 |
| 停止按钮会停掉作业 | 停止只 abort 前台 SSE，并停前台 turn。作业继续 | 第二阶段的停止要停掉该会话打开的作业。第三阶段停止会话循环 |
| 重复检测从 400 字开始截流 | `is_repetition_dominated` 在短于 400 字时直接返回假。直播流由 `RunawayStreamWatch` 从 `STOP_PATH_MIN_CHARS = 16000` 才开始检查（163 到 194）。完整 `stop` 回答也要达到 16000 字才丢弃（`turn_final_response.py` 352 到 356）。硬停止在 `is_runaway_repetition` 为真时写占位句（`turn_api_call.py` 201 到 206）。这条路径从 400 字起就可以命中 | 直播流和完整 `stop` 回答按 16000 字门槛移植。硬停止命中 `is_runaway_repetition` 时写占位句。400 字是内部谓词的下限 |
| OpenCode 排空循环在 `runner/index.ts` | `runner/index.ts` 只定义 `reach`（42 到 45）。按 `reach` 取件的循环在 `runner/llm.ts` 102、121、237 到 241 | 第二阶段按 `runner/llm.ts` 的取件循环移植 |
| Pi 增量工具声明要接到请求上 | `declareToolChanges`（342 到 372）把工具差写进转录。本仓库 `llm.py` 434 每次发送完整 `tools` 列表 | 第四阶段冻结完整工具表的顺序。请求仍发送完整 `tools[]` |
| 普通结束把未消费转向提升为 follow-up | OpenClaw `runSteerableWorkerPrompt` 在提示关闭后把仍持有的转向报 `refused`（`embedded-agent-steering.ts` 116 到 126、171 到 173）。它不把这些转向改写成 follow-up | 硬停止撤回未消费转向。普通结束让未消费转向保持 `pending`，再响一次门铃，下一次排空仍按 steer 取走 |
| 中途发送可以写成 follow-up | OpenCode 缺省 `delivery` 是 `steer`（`prompt.ts` 51）。Pi 流式期间 Enter 走 `streamingBehavior: "steer"`（`interactive-mode.ts` 3632 到 3637）。Pi 的 follow-up 要另按 `app.message.followUp`，缺省 `alt+enter`（`keybindings.ts` 68 到 70，`interactive-mode.ts` 4829 到 4834）。OpenClaw 的排队后续要另发 `/followup <message>`（`commands.ts` 166，`commands-followup.ts` 8 到 16），或把队列模式设成 `followup`（`normalize.ts` 11） | 本产品普通聊天发送只写 `steer`。四个阶段都不增加单独的排队动作 |

## 3. 已定决策

1. 去掉每条消息的 LLM 任务分类。`classify_message`、`_classify_talk`、`_apply_talk` 的分类分支退出聊天入口。
2. 持久状态机 `task_runs`、`task_steps`、`tool_calls` 绑到会话。一个会话最多一条活跃循环。独立 Job 留给以后的定时任务和子代理，不承担普通聊天回合。
3. 聊天回复不再走 `run_agent_workflow`。知识库检索改成统一循环上的 `kb` 工具。`POST /api/chat` 保存用户消息，写入会话收件箱，订阅并向前端送 SSE。`GET /api/sessions/{id}/events` 继续作为会话事件流。
4. 保留 `pending` 然后 `running` 的先存后执行账本、租约、`schedule_confirm_claims` 确认卡、Windows 桌面任务转发。
5. 确认、转向、后续消息、桌面完成都立刻叫醒。叫醒语义移植 OpenCode 门铃。60 秒 `run_sweep` 只做崩溃和租约过期回收。
6. 转向和后续消息进数据库收件箱，不再拼进 `task_runs.goal`。
7. 流式输出期间允许继续输入。发送记为转向。旁边保留“停止”，做硬取消。
8. 取消确认把对应 `awaiting_confirm` 调用打成已有的 `cancelled`，并推进或结束运行。过期确认由看门狗扫到，claim 和调用都进入过期，再派发，让模型看见“已过期”。
9. `job_max_steps` 默认 15。第 14 步注入收束提示。第 15 步收束结束。
10. 作业流以 `length` 结束时不执行该轮工具调用。调用标 `rejected`，原因写明参数可能被截断。
11. 重复输出用 Hermes 的 60 字符窗口检测。命中后写入安全占位句，不把循环文本留在上下文里。
12. 第三阶段切换前，先排空或干净关闭仍未完成的旧作业。不长期保留新旧两套聊天兼容层。

## 4. 目标数据形状

会话是循环的主人。一条会话同一时刻最多一条 `status` 属于 `running`、`waiting_person`、`waiting_resource` 的循环行。

收件箱一行是一次尚未被循环取走的用户输入。

```text
session_inbox
  id
  user_id
  session_id
  message_id
  kind            steer | followup
  text
  status          pending | promoted | consumed | cancelled | refused
  receipt         queued | refused | withdrawn | not_withdrawn | ""
  enqueued_seq
  created_at
  updated_at
```

`kind=steer` 对应 OpenCode 的 `delivery=steer`，也对应 Pi 的 steering。循环还在跑，或停在确认和桌面等待时，下一步边界只取 steer。

`kind=followup` 对应 OpenCode 的 `delivery=queue`，也对应 Pi 的 follow-up。只有循环准备结束、收件箱里没有 steer 时，才取一条 follow-up 开下一轮。

谁写入这两种 `kind`，见第 5.2 节的生产者规则。普通聊天发送不写 `followup`。

门铃不另起一张表。它落在 `sessions` 上，对应 OpenCode `session_v2.doorbell` 和 `time_suspended`。

```text
sessions.doorbell            BOOLEAN NOT NULL DEFAULT false
sessions.loop_suspended_at   DATETIME NULL
```

四态与 OpenCode `doorbell.ts` 16 到 21 行相同。

| `loop_suspended_at` | `doorbell` | 含义 |
| --- | --- | --- |
| NULL | false | 空闲 |
| NULL | true | 响了，还没有人认领 |
| 有值 | false | 正在排空 |
| 有值 | true | 正在排空，期间又来了一次叫醒，结束后再排一次 |

`task_runs.goal` 在第三阶段之后只保留循环启动时的首句，或改由收件箱首条提供。转向文本不再追加进去。

`sessions.tool_names` 在第四阶段保存该会话第一次送给模型的工具名顺序，JSON 数组。之后同一会话按这个顺序组 `tools[]`。Hermes 存的是完整工具定义。本仓库的 schema 来自本地注册表，所以只存名字。

claim 在第一阶段增加状态 `expired`。现有唯一索引只覆盖 `open` 和 `unknown`（`models.py` 99 到 100），过期行会离开这个索引。

## 5. 上游移植表

阅读用的提交如下。实现 PR 若升级上游，要重读同名文件，并改本表里的提交号。

| 项目 | 提交 | 许可证 |
| --- | --- | --- |
| Hermes `NousResearch/hermes-agent` | `45b4acabd014fb2f57db0a4d14857d809522617e` | MIT |
| OpenCode `anomalyco/opencode` | `6d62256fea729ba16f4ed403871fdc3ce8557eb3` | MIT |
| Pi `badlogic/pi-mono` | `b26feb748c83e678aecd1945bf9706cde0b2b278` | MIT |
| Codex `openai/codex` | `8aedba0c4f5e0f52abb8e49388d9cc8b1f84ec1e` | Apache-2.0 |
| nanobot `HKUDS/nanobot` | `991712a062efca174bd142a1af6969460a98507e` | MIT |
| OpenClaw `openclaw/openclaw` | `28afc1978daf63055db600c3d0528e24a68452be` | MIT |

### 5.1 第一阶段用到的上游

| 机制 | 上游文件 | 要移植的函数和不变式 | 落入 Omni-Butler |
| --- | --- | --- | --- |
| 重复检测 | Hermes `agent/repetition_guard.py` | `_REPEAT_WINDOW = 60`（19）。`MIN_FRAGMENT_LENGTH = 400`（17）。`_MIN_REPEAT_COUNT = 5`（21）。`_DOMINANCE_RATIO = 0.5`（23）。`STOP_PATH_MIN_CHARS = 16000`（46）。`_STREAM_TAIL_CHARS = 64000`（50）。`is_repetition_dominated`（53）。`_window_count_dominated`（73）。`_periodic_run_dominated`（87）。`is_runaway_repetition`（141）。`RunawayStreamWatch`（163 到 194）第一次检查在 16000 字，之后间隔加倍，每次只看尾部。占位句 `REPETITION_LOOP_INTERRUPTED`（29），原文是 `[the reply degenerated into a repetition loop and was interrupted]`。长度续写前用 `is_repetition_dominated`（`turn_truncation.py` 260）。硬停止用 `is_runaway_repetition`，没有 16000 字下限（`turn_api_call.py` 201） | 新文件 `backend/app/agents/repetition_guard.py`。算法按函数直译。占位句对用户可见文本用中文“回复陷入重复，已中断。”，模型侧保留英文原句。`job_body._stream_turn` 对可见文本和思考文本各建一个 `RunawayStreamWatch`。回合以 `stop` 结束且全文不少于 16000 字时，再跑一次 `is_runaway_repetition`。硬停止时若可见文本已是 runaway，落库占位句。若第一阶段做文本续写，续写前先跑 `is_repetition_dominated` |
| 截断工具调用 | Pi `packages/agent/src/agent-loop.ts` | `runLoop` 在 `stopReason === "length"` 时调用 `failToolCallsFromTruncatedMessage`（276 到 279）。该函数不执行工具，给每个调用写错误结果，并允许循环继续（488 到 513）。参数即使能解析也不执行 | 先改 `llm.py`，让作业流在 `length` 时交出 `ToolRoundEnd(finish="length")`，不要抛 `LLMStructuredError`。`save_turn` 在 `turn.finish == "length"` 且存在 `tool_calls` 时，仍先保存调用，但直接把每条标 `rejected`，`result` 写明输出达到长度上限、参数可能不完整、需要重发。不调用 `_invoke` |
| 步数收束 | nanobot `nanobot/agent/runner.py` | `max_iterations`（156）。`finalize_on_max_iterations`（172）。`_finalize_budget_exhausted`（1628）。`_try_finalize_after_max_iterations`（1675）在预算用尽后再做一次不带工具的收束请求。收束请求不调用 `_drain_session_inputs`。测试 `test_runner_injections.py` 1477 到 1494 证明最后一轮之后到达的 follow-up 不进入收束请求。`followup_requested`（1596）可以让同一轮在 `max_iterations` 之后继续 | `job_max_steps=15`。`_next_seq` 得到 14 时，在请求消息末尾追加收束提示，仍允许工具。得到 15 时不再开放新工具，只允许最终文字。超过 15 则走收束，不静默停住。本仓库把 15 当作这一轮的硬上限。收束后若还有 follow-up，另开一轮 |
| 长度恢复 | nanobot `runner.py` 692 到 708，`_MAX_LENGTH_RECOVERIES = 3`（126） | 文本被 `length` 截断时可以续写，最多 3 次。截断的工具调用不执行 | 第一阶段只采用不执行截断工具。文本续写若要做，放在第 15 步收束同一处，且计入步数。不在第一阶段做无限续写 |
| 确认后继续 | 无直接上游。现有 `note_confirmed` 已写结果 | 保持 `_record_outcome` 和 `_apply_confirm_due` | 确认事务提交成功后立刻 `dispatch_task`。`note_confirmed` 自己不提交，所以派发放在提交之后。第一阶段还没有门铃 |

Hermes `agent/turn_tool_round.py` 的不变式继续成立，而且本仓库已经有对应物。工具调用必须先持久化再执行（143 到 155）。第一阶段不重写这一段。

Hermes `agent/interrupt_control.py` 区分硬停止和用户又发了一句（41 到 50）。第一阶段的停止仍是硬停止。第二阶段的中途发送是转向。硬停止仍由旁边的停止按钮承担。

Hermes `agent/turn_retry_state.py` 是单次模型调用的一次性恢复开关。第一阶段不搬这些供应商专用开关。长度截断和重复中断是本阶段仅有的恢复动作。

### 5.2 第二阶段用到的上游

| 机制 | 上游文件 | 要移植的函数和不变式 | 落入 Omni-Butler |
| --- | --- | --- | --- |
| 门铃四态 | OpenCode `packages/core/src/session/doorbell.ts` | `ring`（43）、`peek`（52）、`take`（64）、`claimAndTake`（80）、`silence`（96）、`abandon`（105）、`listRinging`（114）。注释 27 到 29 行写明这些是平语句。调用方把 `take` 和 `claimAndTake` 放进自己的事务。崩溃后要么留下认领，要么留下响铃 | 新文件 `backend/app/services/session_doorbell.py`。SQL 用现有 `begin_immediate`。`sessions.doorbell` 和 `sessions.loop_suspended_at` 对应 `doorbell` 和 `time_suspended`。`claimAndTake` 只改这两列。`task_runs` 的租约和 `exec_token` 仍由现有 `dispatch_task` 认领。本仓库没有 OpenCode 的 `revert`，`peek` 不移植静音条件 |
| 按会话串行 | OpenCode `packages/core/src/session/run-coordinator.ts` 和 `execution.ts` 38 到 43 | 一次执行是一个 key 的忙碌期。门铃记录还需要一次排空。排空后再 `take`，决定是否再来一次（`run-coordinator.ts` 130 到 148）。`wake` 先 `ring` 再 `poke`。`poke` 自己不响铃。准入事务里已经 `ring` 过的调用方只 `poke` | `dispatch_task` 只做 poke。事实来源是收件箱和门铃。叫醒方先在同一事务里写入收件箱并 `ring`，提交后再 `dispatch_task`。每次排空结束后 `take`。若取到再次响铃，同一忙碌期再排一次。Celery 任务丢失时，看门狗靠响铃或未释放的 `loop_suspended_at` 回收 |
| 转向与排队 | OpenCode `packages/core/src/session/inbox.ts` `plan`（567 到 579）、`prompt.ts` 51、`runner/index.ts` `reach`（42 到 45）、`runner/llm.ts` 102、121、237 到 241 | `prompt.ts` 在调用方没给 `delivery` 时写成 `steer`。`SessionInbox.queue`（296 到 304）是把已有行改成 `queue` 的单独动作。`runner/index.ts` 只定义 `reach`。真正按 `reach` 取件的循环在 `runner/llm.ts`。`Continue` 且非进入时 reach 为 `steer`。空闲或新进入且 `promotable` 为 `input` 时才取一条 queue。有 steer 时不取 queue。本仓库没有 OpenCode 的 compaction 和 move 控制项，reach 收成 steer 与 input 两档 | 新文件 `backend/app/services/session_inbox.py`。`kind` 用 `steer` 和 `followup`。普通聊天写入只产生 `steer`。`_drive_held` 在再次请求模型前按 `reach` 取件。收件箱写入后响铃。步骤边界仍不取 follow-up。循环已经结束时，这次响铃启动下一次排空 |
| follow-up 的单独动作 | Pi `packages/coding-agent/src/core/keybindings.ts` 68 到 70，`interactive-mode.ts` 3632 到 3637 和 4829 到 4834，`packages/agent/src/agent.ts` `steer`（313）和 `followUp`（318）。OpenClaw `src/tui/commands.ts` 166，`src/auto-reply/reply/commands-followup.ts` 8 到 16，`ui/src/lib/chat/follow-up-mode.ts` 39 | 流式期间 Enter 调用 `prompt(..., { streamingBehavior: "steer" })`。Alt+Enter 调用 `streamingBehavior: "followUp"`。`agent.steer` 和 `agent.followUp` 是两个入口。OpenClaw 普通发送在未改队列模式时落到 `steer`。`/followup <message>` 才写入排队后续 | 本产品聊天输入只有发送和停止。发送在循环打开时写 `steer`。不移植 Alt+Enter，不移植 `/followup`，也不增加排队按钮 |
| 双队列 | Pi `agent-loop.ts` 184 到 185、304 到 316 | 内环先消化 steering。内环结束后才取 follow-up。有 follow-up 则继续外环。转向不打断正在执行的工具批。Pi 默认队列模式是 `one-at-a-time`（`agent.ts` 260 到 261） | 与上一行同一套收件箱。一次边界取走当前全部 pending steer，对齐 OpenCode `plan`。follow-up 一次只取一条。收件箱落在数据库里 |
| 有界排空 | nanobot `pending_inputs.py` `drain`（18 到 41） | 一次取出当前队列快照。`prepare` 返回 `None` 时停止，未消费的放回 | 收件箱一次边界按 `plan` 取出的那一批处理。处理失败的行保持 `pending`，不丢 |
| 转向回执 | OpenClaw `src/worker/embedded-agent-steering.ts` 和 `packages/gateway-protocol/src/schema/worker-turn-steer.ts` 65 到 74 | 回执状态只有 `queued`、`refused`、`withdrawn`、`not_withdrawn`。提示打开前到达的转向先持有，打开后送入。停止时未消费的转向报 `refused` 或 `withdrawn` | 收件箱 `receipt` 列保存这四个值。循环活跃时写入 steer，并返回 `receipt=queued`。硬停止把尚未提升的 steer 标 `cancelled`，回执 `withdrawn` |
| 结构化步骤结果 | OpenCode `runner/step.ts` `Outcome`（22 到 34） | `Completed`、`Retry`、`OutputLimit`、`Compacted` 等是步骤的返回值 | 第一阶段先让 `_drive_held` 使用内部结果 `continue`、`wait`、`complete`、`output_limit`、`repeat_abort`。第二阶段不新增另一套名字 |

OpenCode `session_inbox` 表在 `packages/core/src/session/sql.ts` 138 到 161。列是 `session_id`、`delivery`、`enqueued_seq`、`payload`。OpenCode 提升后删除该行。本仓库保留行并改 `status`，便于回执和审计。本仓库用整数主键，并加 `user_id` 以便行级安全。`delivery` 改名为 `kind`，取值按已定决策用 `steer` 和 `followup`。

**生产者规则。**

- 第二阶段，会话已有打开的 `kind=job` 时，`POST /api/chat` 写入 `kind=steer`。
- 第三阶段，空闲发送和循环进行中的发送都写入 `kind=steer`。空闲发送用这条 steer 启动循环。
- 普通聊天发送不写 `kind=followup`。本产品没有 Pi 的 Alt+Enter，没有 OpenCode 的 queue 切换，也没有 OpenClaw 的 `/followup`（`commands.ts` 166）。四个阶段不增加这个动作。
- `kind=followup` 留在表和取件规则里，因为排空循环要移植 OpenCode `delivery=queue` 和 Pi follow-up 的停靠语义。测试可以插入 `followup` 行，证明步骤边界不取它、循环准备结束时只取一条。若库里已有 `followup` 行，排空仍按取件规则处理。
- 未消费的 steer 在普通结束时保持 `steer`。不把它改写成 `followup`。

### 5.3 第三阶段用到的上游

第三阶段主要是收掉本仓库自己的双入口，不新引进一套循环框架。仍要守住的上游不变式如下。

| 机制 | 上游 | 第三阶段怎么用 |
| --- | --- | --- |
| 会话绑定的持久循环 | OpenCode `run-coordinator.ts`、`runner/index.ts` | 一个 `session_id` 同时只有一个 drain。聊天请求不再自己跑模型 |
| 转向回执生命周期 | OpenClaw `embedded-agent-steering.ts` `runSteerableWorkerPrompt`（136） | 提示关闭后到达的转向报 `refused`（171 到 173）。`end` 把仍持有的转向报 `refused`（116 到 126）。硬停止路径把未取走的转向报 `withdrawn`（240 到 249）。OpenClaw 不把未消费转向改写成 follow-up | 硬停止把尚未提升的 steer 标 `cancelled`，回执 `withdrawn`。普通结束让未消费转向保持 `pending`，再响门铃，下一次排空仍按 steer 取走 |
| 有进展才重置的重试预算 | OpenClaw `src/agents/embedded-agent-runner/run/retry-budget.ts` 和 `run/helpers.ts` `resolveMaxRunRetryIterations`（55 到 59） | `attemptsDispatched` 只增不减。`beginRunAttempt`（17 到 19）同时增加两个计数。`recordRunModelProgress`（22 到 23）把 `attemptsCounted` 收成 1。`progress_continuation` 把计数减一（26 到 29）。`recovery` 不退还计数。上限是 `min(160, max(32, 24 + max(1, profileCount) * 8))`。本仓库一次循环只有一个模型配置，所以上限取 32 |

### 5.4 第四阶段用到的上游

| 机制 | 上游文件 | 要移植的函数和不变式 | 落入 Omni-Butler |
| --- | --- | --- | --- |
| 读并行、写独占 | Codex `codex-rs/core/src/tools/parallel.rs` | `parallel_execution: RwLock`（59）。`tool_supports_parallel` 为真时取读锁（347 到 350），否则取写锁（354 到 357）。多个读可以同时持有读锁。写要等所有读结束，并挡住后来的读。并行资格来自工具自己的 `supports_parallel_tool_calls` | `_one_pass` 对同一 `task_steps` 行里尚未终态的调用做调度。每个调用仍各自 `begin_read`、`_invoke`、`save_read_result`。并行只改变等待关系，不合并账本。本仓库用显式名单决定谁能并行 |
| 同路径写串行 | Pi `packages/coding-agent/src/core/tools/file-mutation-queue.ts` `withFileMutationQueues`（47 到 88） | 同一文件的修改按请求顺序排队。不同文件仍可并行。路径键用真实路径，缺失时用规范化路径（20 到 29）。同仓库还有一份 `packages/durable/src/tools/file-mutation-queue.ts`，算法不同，不移植那一份 | 只用于 `write_file` 和 `patch`。这两类在本仓库还要确认卡，确认前不会执行。队列用在确认之后的真正写入。读文件不加这把锁 |
| 冻结工具顺序 | Hermes `agent/tool_snapshot.py` | `persist_agent_tool_names`（218 到 239）把当时的工具定义写入会话。`preserve_prefix` 时旧工具保持原槽位，新工具追加在尾部（141 到 148）。`check_fn` 抖动不改变已发送前缀 | `sessions.tool_names` 存第一次发出的模型侧工具名数组。`job_tools` 按该数组排序。`web_constraint` 从 allow 变 forbid 时，可以去掉 `web` 和 `web_fetch`，其余名字顺序不变。新工具只追加 |
| 增量工具声明 | Pi `packages/agent/src/agent-loop.ts` `declareToolChanges`（342 到 372） | 每次请求前把可执行工具集和转录里已声明工具的差写成 `toolsAdded` 和 `toolsRemoved`。回放这些差必须还原出当前工具集。定义变更按先删后加处理 | 本仓库作业请求在 `llm.py` `_build_job_request` 里每次放入完整 `tools` 列表（434）。`job_tools`（`loop_round.py` 231）每次现算整表。第四阶段继续每次发送完整 `tools[]`，顺序按 Hermes 冻结。`web_constraint` 隐藏工具时，发送剩余工具的完整定义，并保持相对顺序 |
| 后台压缩 | Codex `codex-rs/core/src/session/async_compaction.rs` | `maybe_start`（61）在达到阈值百分比后启动投机压缩。`take_ready`（163）只在 `history_version` 仍匹配时采用结果（181）。`wait_for_pending`（185）在真正需要时再等。失败只丢弃，不打断前台（153 到 156）。Codex 默认阈值是 65（`config/mod.rs` 262） | `summary.py` 增加后台任务。阈值沿用本仓库已有的 `context_compact_ratio`，默认 0.85，不另造一个 80。压缩结果写入 `sessions.context_summary` 前，核对 `context_summary_upto_message_id` 没有被更新的消息超过。对不上就丢弃 |

`prompt_cache_boundary.py` 不在第四阶段实现清单里。本仓库聊天走 DeepSeek 兼容接口，没有 Anthropic cache breakpoint。工具顺序冻结已经覆盖本阶段要的缓存稳定性。

## 6. 阶段依赖

```text
release
  -> loop-1 第一阶段，从 release 拉出
  -> loop-2 第二阶段，从 loop-1 合入后的 release 拉出
  -> loop-3 第三阶段，从 loop-2 合入后的 release 拉出
  -> loop-4 第四阶段，从 loop-3 合入后的 release 拉出
```

四个实现 PR 串行。它们都会改 `job_body.py`、`loop_round.py`、`chat.py`，不能并行改这些文件。

本计划 PR 不在这条链里。

## 7. 第一阶段。止血和生命周期收口

**依赖。** 无。从当时的 `release` 拉出。

**这一阶段仍然保留** 分类器、前台 `run_agent_workflow`、`goal` 拼接。60 秒看门狗仍在，但确认后的主路径改为提交后立刻派发。本阶段只补上会卡住或会误执行的缺口。

**文件。**

- [ ] 改 `backend/app/core/llm.py`。作业流遇到 `finish_reason="length"` 时，不要抛错。把已收到的文本和工具增量留下，最后交出 `ToolRoundEnd(finish="length")`。思考模式或 `Role.JUDGE` 的 `length` 仍按现有 `classify_finish` 处理。非作业流保持现状。
- [ ] 改 `backend/app/services/loop_round.py`。增加提交后的叫醒函数。它在确认事务已经提交后，对对应作业调用 `dispatch_task`。`note_confirmed` 继续只写结果，不在未提交时派发。
- [ ] 改 `backend/app/api/calendar.py`。`_seal_schedule_write` 和 `record_create_success` 在 `finish_confirm` 提交之后调用叫醒函数。
- [ ] 改 `backend/app/services/mail_entry.py` 和 `backend/app/services/errands.py`。确认成功并提交后，调用 `note_confirmed`，再叫醒对应作业。不要再只靠下一轮 `reconcile_parked_writes`。
- [ ] 改 `backend/app/services/schedule_confirm.py` `release_schedule_claim`。claim 标 `cancelled` 之后，找到 `claim_token` 对应且状态为 `awaiting_confirm` 的 `tool_calls` 行，走已有 `CANCEL_CALL` 边，结果文本写“已取消”。若该步全部调用进入终态，按 `_apply_confirm_due` 推进。提交后再派发。
- [ ] 改 `backend/app/api/calendar.py` `release_confirm_claim`（698）。取消成功后的响应仍是 `{"ok": true}`。
- [ ] 改 `backend/app/tasks/watchdog_body.py` `run_sweep`。增加对 `schedule_confirm_claims.status == "open"` 且 `expires_at <= now` 的扫描。对每一张过期卡，把 claim 标成 `expired`，把对应 `awaiting_confirm` 调用经 `LoopEvent.EXPIRE` 打成 `expired`，结果文本用已有的“已过期”，提交后再派发。不要走 `confirm_call` 的 expire 分支，因为那条分支会把 claim 标成 `cancelled`。
- [ ] 改 `backend/app/core/config.py`。增加 `job_max_steps: int = 15`。环境变量名 `JOB_MAX_STEPS`。
- [ ] 改 `backend/app/tasks/job_body.py`。`_drive_held` 在请求模型前读取已完成步数。下一步序号为 14 时注入收束提示。序号为 15 时做最后一轮。再往后不再开新步，改为收束结束。
- [ ] 改 `backend/app/services/loop_round.py` `save_turn`。`finish == "length"` 且有工具调用时，保存后立即把这些调用标 `rejected`，不进入 `_one_pass` 的执行。
- [ ] 新增 `backend/app/agents/repetition_guard.py`，按第 5.1 节移植 Hermes 函数。
- [ ] 改 `backend/app/tasks/job_body.py` `_stream_turn`。可见文本和思考文本分别交给 `RunawayStreamWatch`。未满 16000 字不截流。命中后停止继续写入循环文本，最终内容改成占位句。回合以 `stop` 结束且全文不少于 16000 字时，再跑一次 `is_runaway_repetition`。硬停止时若可见文本已是 runaway，落库占位句。
- [ ] 改 `.env.example`，写上 `JOB_MAX_STEPS=15`。
- [ ] 改 `verification/loop/Loop.tla`、`verification/loop/check.py`、`.github/workflows/loop-tla.yml`。
- [ ] 新增或扩展测试，包括 `backend/tests/test_loop_round.py`、`backend/tests/test_schedule_confirm_claims.py`、`backend/tests/test_watchdog.py`、`backend/tests/test_loop_job.py`、`backend/tests/test_loop_model.py`、`backend/tests/test_mail_entry.py`、`backend/tests/test_errands.py`。新增 `backend/tests/test_repetition_guard.py`。

**收束提示。** 第 14 步追加一条用户侧系统说明，大意是步数即将用尽，先给出目前能确定的结论，不要再开新的写入。第 15 步若模型仍返回工具调用，按现有拒绝路径记下，然后用已有工具结果做一次不带工具的收束。这是 nanobot `_try_finalize_after_max_iterations` 的收束。作业留下总结后结束。nanobot 的收束请求不排空收件箱。第二阶段若收束时还有 follow-up，收束结束后再按空闲边界取一条，另开一轮。follow-up 留在收件箱里，等这一轮收束结束。

**明确不做。**

- 不删分类器。
- 不加收件箱，不加门铃，不加迁移。
- 不改前端输入框。
- 不并行工具。
- 不改 `Talk.tla`。

**回滚。** 回退该 PR。没有新表。`job_max_steps` 消失后循环回到无上限。确认取消回到只改 claim。作业流回到对 `length` 抛错。

**你应看到。**

- [ ] 确认一张日程卡后，作业在 2 秒内离开 `waiting_person`，不必等 60 秒。
- [ ] 确认一封邮件或一笔跑腿后，对应调用离开 `awaiting_confirm`，作业继续，不必等看门狗补记。
- [ ] 取消确认后，对应工具调用是 `cancelled`，作业继续或结束，不再停在 `awaiting_confirm`。
- [ ] 把一张卡的 `expires_at` 拨到过去，下一轮 `run_sweep` 后 claim 是 `expired`，调用是 `expired`，模型下一轮能看到“已过期”。
- [ ] 人为让模型连续返回工具调用，第 14 步请求里有收束提示，第 15 步之后作业结束并留下总结。
- [ ] 模型以 `length` 结束且带工具调用时，这些调用是 `rejected`，没有 `begin_read`。
- [ ] 直播流重复超过 16000 字且 60 字窗口占一半以上时，落库内容是占位句。完整 `stop` 回答短于 16000 字时保持原样。硬停止时，已判定 runaway 的可见文本落成占位句。

**验证，单元。**

- [ ] `test_repetition_guard.py` 覆盖短于 400 字的内部谓词不触发、直播流未满 16000 字不截流、满 16000 字且 60 字窗口重复达到阈值触发、硬停止时 runaway 文本写成占位句、占位句不含原文。
- [ ] `test_loop_model.py` 或同等测试覆盖作业流在 `length` 时交出 `ToolRoundEnd`，不再抛错。
- [ ] `test_loop_round.py` 覆盖取消确认后调用变为 `cancelled`，过期后变为 `expired`。
- [ ] `test_loop_job.py` 覆盖 `length` 不执行，以及第 15 步收束。
- [ ] `test_watchdog.py` 覆盖过期扫描会派发，且 `test_waiting_rows_are_left_alone` 仍通过。
- [ ] `test_mail_entry.py` 和 `test_errands.py` 覆盖确认后立刻记结果并派发。
- [ ] 运行 `cd backend && python -m pytest tests/test_loop_round.py tests/test_loop_job.py tests/test_loop_model.py tests/test_watchdog.py tests/test_schedule_confirm_claims.py tests/test_repetition_guard.py tests/test_mail_entry.py tests/test_errands.py -q`。
- [ ] 运行 `python3 verification/loop/check.py` 及现有 break 与 witness 命令，退出码与 `.github/workflows/loop-tla.yml` 一致。

**验证，现场。** 先在 `release` 上跑同一脚本，再在本阶段提交上跑。

- [ ] 连接日历，发一句会出确认卡的创建请求，点确认。记录从点确认到作业再次 `running` 或 `completed` 的秒数。通过条件是小于 5 秒。基线允许接近 60 秒。
- [ ] 出确认卡后点取消。通过条件是卡片关闭，会话里出现后续说明，作业不再停在等待确认。
- [ ] 发一句普通“你好”。通过条件是仍走现在的前台回答，分类器仍在。本阶段不要求删掉它。

**验证，性能。**

- [ ] 指标是确认后到 `dispatch_task` 被调用的时间。探针是测试里记录的时间戳，或日志。基线是 `release` 上同一操作，预期接近下一次 60 秒看门狗。失败线是本阶段超过 5 秒。
- [ ] 指标是 `run_sweep` 对 100 条打开作业的耗时。本阶段多了过期卡扫描。失败线是比基线慢 50% 以上，且慢过 2 秒。

**TLA+。** `Loop.tla` 增加确认取消和确认过期两条动作。不变量增加，`awaiting_confirm` 的调用在取消后不能再被执行，过期后也不能再被执行。`check.py` 增加对应 break。若取消后仍执行，检查失败。`loop-tla.yml` 跑这些新 break。`check.py` 继续要求 `confirm_call` 调用 `_record_outcome`。

## 8. 第二阶段。门铃、收件箱、流式中途输入

**依赖。** 第一阶段已合入。

**文件。**

- [ ] 新增 `backend/alembic/versions/0029_session_inbox_doorbell.py`，`down_revision = "0028_desktop_device_origin"`。
- [ ] 改 `backend/app/models/models.py`，增加 `SessionInbox`，并给 `Session` 增加 `doorbell`、`loop_suspended_at`。
- [ ] 改 `backend/app/core/db.py` 的 SQLite 和 Postgres 补列路径，让未跑 Alembic 的本地库也能补上新列。新表由 `create_all` 创建。
- [ ] 新增 `backend/app/services/session_doorbell.py`。
- [ ] 新增 `backend/app/services/session_inbox.py`。
- [ ] 改 `backend/app/services/resume.py`。对外叫醒改为先在调用方事务里 `ring`，提交后再 `dispatch_task`。`dispatch_task` 成功拿到 `task_runs` 租约后，在同一事务里对会话做 `claimAndTake`，写入 `loop_suspended_at` 并清掉门铃。`dispatch_task` 只负责 poke。每次 `_drive_held` 排空结束后 `take`。若取到再次响铃，再排一次。
- [ ] 改确认叫醒、`backend/app/services/desktop_work.py`、`backend/app/services/local_action.py`、`backend/app/services/desktop_devices.py`。这些路径改为响门铃再派发。
- [ ] 改 `backend/app/api/chat.py`。当该会话已有打开的 `kind=job` 时，新消息写入 `session_inbox`，`kind=steer`，不再调用 `apply_intent` 去拼接 `goal`。分类器本阶段仍可决定 `cancel` 和 `ask`，但 `supplement` 和 `redirect` 不再拼 `goal`。若当时有打开的读调用且尚未 `effect_ack_at`，只入队，不抢持有者。普通聊天发送不写 `kind=followup`。
- [ ] 改 `backend/app/tasks/job_body.py` `_drive_held` 和 `_transcript`。只有该会话打开作业里 `generation` 最大的那一条可以取收件箱。请求模型前按 OpenCode `reach` 取收件箱。有 steer 就提升为下一步用户输入。没有 steer 且循环本会结束时，再取一条 follow-up。提升用 `pending` 到 `promoted` 的条件更新，同一行只能被一条作业改成功。转录不再只读拼接后的 `goal`。本阶段作业转录仍从该作业的 `goal` 和它自己的工具步起笔，会话级摘要和记忆留给第三阶段。
- [ ] 改 `backend/app/tasks/watchdog_body.py`。`run_sweep` 先 `listRinging`，对响铃且未认领的会话派发。然后再做租约过期回收。60 秒不再是确认后的主路径。
- [ ] 改 `frontend/src/composerImages.ts` `beginSend`。忙碌时只要有文本或图片，仍返回 claim。
- [ ] 改 `frontend/src/components/ChatWindow.tsx`。会话有打开作业时，即使前台 SSE 已结束，输入框仍可发送转向。发送按钮和“停止”同时在。发送走转向。停止停掉该会话全部打开的 `kind=job`，并撤回未消费转向。
- [ ] 改 `frontend/src/services/chatStream.ts` 和 `sessionWatch.ts`。转向请求不得 abort 正在进行的会话事件订阅。作业仍在跑时，页面继续订阅会话事件。
- [ ] 改 `frontend/tests/composerImages.test.mjs`，并新增忙碌时可发送的测试。
- [ ] 改 `verification/resume/Resume.tla`、`verification/resume/check.py`、`.github/workflows/resume-tla.yml`。
- [ ] 新增 `backend/tests/test_session_doorbell.py`、`backend/tests/test_session_inbox.py`。

**迁移 DDL。** 实现时按仓库现有迁移写法落盘。语义如下。

```sql
ALTER TABLE sessions ADD COLUMN doorbell BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE sessions ADD COLUMN loop_suspended_at TIMESTAMP NULL;

CREATE TABLE session_inbox (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    message_id INTEGER NULL REFERENCES messages(id),
    kind VARCHAR NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    status VARCHAR NOT NULL,
    receipt VARCHAR NOT NULL DEFAULT '',
    enqueued_seq INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT ck_session_inbox_kind CHECK (kind IN ('steer', 'followup')),
    CONSTRAINT ck_session_inbox_status CHECK (status IN ('pending', 'promoted', 'consumed', 'cancelled', 'refused')),
    CONSTRAINT uq_session_inbox_session_seq UNIQUE (session_id, enqueued_seq)
);

CREATE INDEX ix_session_inbox_session_kind_seq ON session_inbox (session_id, kind, enqueued_seq);
```

Postgres 上给 `session_inbox` 打开与 `task_steps` 相同的行级安全，策略按 `user_id`。SQLite 跳过 RLS，与 `0021_loop.py` 77 到 78 行一致。

降级删除 `session_inbox`，并删除 `sessions` 上的两列。

**API 与 SSE。**

- `POST /api/chat` 在会话已有打开作业时，仍保存用户消息，然后插入 `kind=steer` 的收件箱行，响门铃，派发。响应可以继续用现有 SSE。本阶段不要求聊天主路径改成只订阅会话事件。
- 回执先放在 SSE `ack` 事件里，字段 `inbox_id`、`kind`、`receipt`。
- 没有打开作业时，行为与第一阶段相同。
- 前台回答已经结束、作业仍在跑时，新消息也走转向，不再要求用户等作业自己结束。
- 普通聊天发送不写 `kind=followup`。

**多作业时的转向消费者。** 第二阶段仍允许一条会话同时有多个打开的 `kind=job`，因为 `enqueue_job` 走 `open_alongside`，`_insert_running` 也不停掉已有作业。收件箱按会话存放。同一行只能有一个消费者。

1. 消费者是该会话打开的 `kind=job` 里 `generation` 最大的那一条。
2. 其他打开作业不读 `session_inbox`。
3. 提升语句是 `UPDATE session_inbox SET status='promoted' WHERE id=? AND status='pending'`。第二条作业更新同一行时得到 0 行，不能再消费。
4. 消费者作业结束时若还有 `pending` 行，且会话里还有打开作业，响门铃并派发新的最大 `generation` 作业。
5. 最后一条打开作业准备结束时若还有 `pending` 的 steer，这条作业继续跑，不先标 `completed`。这是 Pi 在还有 steering 时继续内环的做法（`agent-loop.ts` 304 到 307）。
6. 停止停掉该会话全部打开的 `kind=job`，并把未消费转向标 `cancelled`，回执 `withdrawn`。
7. 第三阶段切换前先排空或关闭这些旧作业。切换后一条会话只有一条循环，收件箱只有这一个消费者。第 1 到第 5 条只覆盖第二阶段的多作业过渡。

**取件规则。** 按 OpenCode `plan` 和 Pi 的内外环。

1. 先取所有仍为 `pending` 的 `steer`，按 `enqueued_seq`。Pi 默认一次只取一条。本计划按 OpenCode `plan` 一次取完全部 steer。
2. 步骤尚未结束时，跳过 `followup`。
3. 循环准备结束且没有 `steer` 时，只取一条 `followup`。
4. 提升后状态改为 `promoted`。写入该步用户输入后改为 `consumed`。
5. follow-up 写入后也响铃。步骤边界跳过它。循环已经结束时，这次响铃启动下一次排空。普通聊天发送不写 follow-up。测试插入的 follow-up 行仍走这五条。

**前端。**

- 忙碌时输入框可编辑。
- 发送按钮在忙碌时仍在。点发送或按 Enter，发出转向。
- “停止”一直在发送按钮旁边，不互相替换。
- 转向成功后输入框清空。失败时把文本留在输入框。
- 作业仍打开时，停止按钮保持可见。

**明确不做。**

- 不删 `classify_message`。
- 不退役 `run_agent_workflow`。
- 不把普通聊天改成只走作业循环。
- 不并行工具。

**回滚。** 回退代码并执行 `0029` 的 downgrade。旧客户端仍可在非忙碌时发送。

**你应看到。**

- [ ] 作业运行中再发一句，`task_runs.goal` 不再变长。`session_inbox` 多一行 `steer`。
- [ ] 确认后不必等看门狗。门铃从响铃变成排空。
- [ ] 流式输出期间可以打字并发送。停止按钮仍在。
- [ ] 前台回答结束后，若作业仍在跑，仍可发送转向。
- [ ] 点停止后，该会话全部打开的作业停止，未消费的转向变成 `cancelled`，回执为 `withdrawn`。
- [ ] 同一会话两条打开作业时，再发一句转向，只有 `generation` 较大的那条作业在后续步骤读到这句。另一条作业的转录里没有这句。

**验证，单元。**

- [ ] 门铃四态的单事务测试。同一会话连续 `ring` 两次，只保持一个响铃。排空中再 `ring`，结束后还能再派发一次。
- [ ] 收件箱测试。步骤中途只提升 steer。结束后才提升 follow-up。测试可以插入 `followup` 行。聊天发送路径的测试断言新行是 `steer`。
- [ ] 同一会话两条打开作业时，只有最大 `generation` 的作业能把一行 steer 改成 `promoted`。第二条作业对同一行的条件更新得到 0 行。
- [ ] `apply_intent` 的旧测试若仍覆盖 `goal` 拼接，改为断言收件箱，不再断言 `goal` 变长。`test_talk.py` 350 和 1016 现在断言拼接后的 `goal`。
- [ ] 运行 `cd backend && python -m pytest tests/test_session_doorbell.py tests/test_session_inbox.py tests/test_talk.py tests/test_loop_job.py -q`。
- [ ] 运行 `cd frontend && npm test`。
- [ ] 运行 `python3 verification/resume/check.py` 及现有 break 命令。

**验证，现场。**

- [ ] 发起一个会调用工具的作业。在它还在跑时再发“改成只要结论”。通过条件是第二句出现在会话里，作业后续步骤读到这句，`goal` 列保持原句。
- [ ] 流式回答期间输入框可编辑。截图保存为 `loop2-steer-composer.png`。
- [ ] 点停止。通过条件是该会话打开的作业都停止，未发送的草稿还在。
- [ ] 同一会话先开两条作业，再发一句转向。通过条件是只有较新的那条作业后续读到这句。

**验证，性能。**

- [ ] 指标是确认后到作业继续的时间。基线用第一阶段合入后的数字。失败线是超过 5 秒。
- [ ] 指标是转向写入到下一次模型请求读到该转向的时间。失败线是超过 5 秒，且期间没有新的看门狗拍作为唯一原因。

**TLA+。** `Resume.tla` 增加门铃。不变量要求，响铃且未认领时，之后必须出现一次派发，或者会话被停止。排空中再次响铃时，不得丢掉第二次叫醒。`check.py` 增加 break。清掉第二次响铃后，检查失败。

## 9. 第三阶段。合并前台和后台循环，去掉入口分类

**依赖。** 第二阶段已合入。

**切换前。**

- [ ] 列出 `kind=job` 且状态仍打开的行。
- [ ] 能跑完的让它跑完。不能跑完的标 `stopped`，并给会话留一句“旧任务已结束，请再发一次”。
- [ ] 切换后的代码不再读取旧分类结果。不保留“如果还有旧作业就走分类器”的长期分支。

**文件。**

- [ ] 改 `backend/app/api/chat.py`。删除 `_classify_talk`、`_apply_talk` 的分类分支。`POST /api/chat` 保存用户消息，写入 `kind=steer` 的收件箱行，响门铃，派发，然后把会话事件和循环输出转到这次 SSE。普通聊天发送不写 `kind=followup`。
- [ ] 改 `backend/app/agents/dispatch.py`。删除 `classify_message`、`TalkReply`、`OpenJob`。`assign_turn` 若只被前台工作流使用，随工作流一起退出聊天路径。
- [ ] 改 `backend/app/agents/workflow.py`。聊天路径不再调用 `run_agent_workflow`。评测若仍调用，先改 `backend/app/eval/agent_e2e.py`，再删聊天引用。
- [ ] 改 `backend/app/services/task_run.py`。普通聊天不再 `begin_turn` 出一条 `kind=turn` 再并行一条 job。一个会话复用同一条打开的循环行。没有打开行时新建一条。
- [ ] 改 `backend/app/tasks/job_body.py` `_request` 和 `_transcript`。统一循环的模型输入保持今天前台回答用的同一套上下文。先走 `_prepare_session_context`、`load_memory_prompt`、`build_context`。把 `answer_history` 里此前的用户句和助手句、`summary_block`、`working_block`、`memory_block` 放进请求。当前用户句来自会话消息和已消费的收件箱。当前循环自己的工具步仍按今天 `_transcript` 的后半段追加。`wire_job_messages` 继续只转发已有消息，系统块必须在调用它之前写进消息列表。
- [ ] 改循环收尾。助手文本继续由 `commit_job_output` 写入会话消息。循环正常完成且未停止时，调用 `_remember_turn_isolated`，内部仍是 `remember_from_turn`，并且只在 generation 为 `completed` 时写入。同一次收尾调用 `_refresh_context_isolated`，内部仍是 `refresh_session_context`，更新 `sessions.context_summary` 和 `sessions.working_state`。这两处调用从 `chat.py` 1003 到 1028 的现有收尾迁到统一循环收尾，函数本身不改语义。
- [ ] 改 `backend/app/agents/tools/kb.py`。保持 `kb` 为循环工具。前台 `retrieve_node` 不再为聊天服务。
- [ ] 改 `frontend/src/services/chatStream.ts` 和 `sessionWatch.ts`。聊天 SSE 与会话事件对齐。停止改为停止该会话的循环行，不再只 abort 前台 turn。
- [ ] 改 `verification/loop/Loop.tla`、`verification/resume/Resume.tla`。退役或改写 `verification/talk/Talk.tla`、`verification/talk/check.py`、`.github/workflows/talk-tla.yml`。
- [ ] 改测试，包括 `backend/tests/test_talk.py`、`backend/tests/test_chat_sse_routing.py`、`backend/tests/test_workflow.py`、`backend/tests/test_dispatch_boundary.py`。`test_talk.py` 改为收件箱和单循环行为，不再断言分类关系。

**SSE 合同。** 尽量沿用现有事件名，避免前端重写。

| 事件 | 何时发 |
| --- | --- |
| `ack` | 用户消息和收件箱行已提交 |
| `status` | 循环进入 `running`、`waiting_person`、`waiting_resource`、`completed`、`stopped` |
| `token` | 循环写出可见文本 |
| `reasoning` | 循环写出思考 |
| `schedule_card` | 确认卡打开 |
| `citations` | `kb` 或 `web` 工具给出引用 |
| `error` | 循环失败 |

`GET /api/sessions/{id}/events` 继续发送 `session_events` 行。聊天 SSE 可以桥接这些事件，这样刷新页面后仍能靠会话事件接上。

**单循环规则。**

- 会话没有打开循环时，新消息创建循环并派发。这条消息写入 `kind=steer`。
- 会话已有打开循环时，新消息写入 `kind=steer`。普通聊天发送不写 `kind=followup`。
- 硬停止把该循环标 `stopped`，并取消未终态调用。
- 断开 SSE 不停循环。今天 Talk 模型里，断开只停前台 turn。第三阶段没有单独的前台 turn。页面断开后，循环继续，结果写入会话，前端靠 `sessionWatch` 取回。
- 第二阶段的多作业消费者规则在切换前结束。切换后收件箱只有这一条循环读取。

**上下文与记忆。** 第三阶段退役 `run_agent_workflow` 之后，统一循环必须继续提供今天前台回答已经提供的上下文。

- 此前的用户句和助手句进入 `answer_history`。`_prepare_session_context` 从消息表读取。`build_context` 按现有窗口裁剪。
- `sessions.context_summary` 进入 `summary_block`。
- `sessions.working_state` 经 `load_working_state` 进入 `working_block`。
- `load_memory_prompt` 的长期记忆块进入模型输入。`compose_answer_messages` 或同等组装调用 `inject_system_memory`。
- 当前循环的工具步接在上述上下文之后。
- 正常完成的回合调用 `remember_from_turn`。停止或未完成的回合保持今天的跳过条件。
- 回合收尾调用 `refresh_session_context`。第四阶段的后台压缩继续写 `sessions.context_summary`，覆盖点仍是 `context_summary_upto_message_id`。

这些上下文都能从现有函数保住。计划不删减其中任何一项。

**明确不做。**

- 不做定时任务和子代理。
- 不并行工具。
- 不在这一阶段做后台压缩。

**回滚。** 回退该 PR。收件箱和门铃仍在，聊天回到第二阶段的双入口。已关闭的旧作业不自动复活。

**你应看到。**

- [ ] 发“你好”不再先打一次分类模型。
- [ ] 同一会话连续两句。循环仍打开时，第二句是 steer。循环已经结束后，第二句再写一条 steer 并启动同一会话的下一次排空。
- [ ] 同一会话先问一句并得到回答，再发一句指代上一句回答的话。通过条件是第二次模型输入里有上一句助手文本，回答能接上。
- [ ] 先写入一条长期记忆，再发一句普通问题。通过条件是这次模型输入里有 `load_memory_prompt` 的记忆块。
- [ ] 一个正常完成的回合结束后，`remember_from_turn` 已跑过，`sessions.context_summary` 或 `sessions.working_state` 按 `refresh_session_context` 的现有条件更新。
- [ ] 知识库问题由循环里的 `kb` 工具完成，回答仍带引用。
- [ ] 刷新页面后，未完成的循环继续，页面能接上后续文本。

**验证，单元。**

- [ ] 聊天入口测试断言没有 `classify_message` 调用。
- [ ] 同一会话不能插入第二条打开的循环行。
- [ ] `kb` 工具测试保持现有检索断言。
- [ ] 统一循环请求测试。第二次请求含上一轮助手句。预置记忆后，请求含记忆块。预置 `context_summary` 和 `working_state` 后，请求含对应块。
- [ ] 回合完成测试。正常完成后 `remember_from_turn` 被调用，且 `refresh_session_context` 被调用。停止后的回合不写记忆。
- [ ] 聊天发送测试。空闲发送和忙碌发送写入的收件箱行都是 `steer`。
- [ ] 运行 `cd backend && python -m pytest tests/test_chat_sse_routing.py tests/test_loop_job.py tests/test_session_inbox.py tests/test_workflow.py tests/test_context_manager.py tests/test_memory_ledger.py -q`。
- [ ] 运行 loop、resume 的 `check.py`。`talk-tla.yml` 改为跑改写后的模型，或在模型退役后删除该工作流并在 PR 里写明。`verification/talk/check.py` 43 现在要求 `apply_intent` 仍在。

**验证，现场。**

- [ ] 发“你好”。通过条件是有回答，日志里没有分类模型请求。
- [ ] 同一会话再发“刚才那句你怎么回答的”。通过条件是回答引用上一句助手内容。
- [ ] 在记忆页写入一条偏好后再提问。通过条件是回答能用上这条偏好，或请求日志里能看到记忆块。
- [ ] 上传文档后提问。通过条件是回答带引用。
- [ ] 发一句会出确认卡的日程请求，确认后循环继续。通过条件是确认后 5 秒内继续，且没有第二条前台工作流回答。
- [ ] 生成过程中刷新页面。通过条件是回来后能看到后续输出或最终回答。

**验证，性能。**

- [ ] 指标是“你好”的首 token 时间。基线是 `release` 上同一句话。失败线是比基线慢 30% 以上。分类模型去掉后，这个数字应下降，不应上升。
- [ ] 指标是单会话连续 5 句的总完成时间。失败线是比基线慢 30% 以上。

**TLA+。**

- `Loop.tla` 把循环主人改成会话。不变量增加，同一会话不能有两条同时处于执行中的循环。
- `Resume.tla` 的断开动作改为不断开循环。不变量 `DisconnectDoesNotStopJob` 改成会话循环在 SSE 断开后仍保持可恢复。
- `Talk.tla` 现在保护的是新回合不停掉后台作业。第三阶段没有这种双轨。把 `Talk.tla` 改成收件箱模型。不变量改为，转向在步骤边界被取走，follow-up 只在循环准备结束时被取走，硬停止后未消费转向不再进入模型。旧的 `JobSurvivesNewTurn` 删除。`talk/check.py` 的代码锚点从 `classify` 和 `apply_intent` 改到 `session_inbox`。

## 10. 第四阶段。只读并行、工具顺序冻结、后台压缩

**依赖。** 第三阶段已合入。

**文件。**

- [ ] 改 `backend/app/tasks/job_body.py` `_one_pass`。同一批里可并行的只读调用同时执行。每个调用仍单独 `save_read_result`。
- [ ] 新增 `backend/app/services/tool_schedule.py`，按 Codex 读锁和写锁决定谁能同时跑。
- [ ] 新增 `backend/app/services/file_mutation_queue.py`，按 Pi coding-agent 的同路径队列串行 `write_file` 和 `patch`。
- [ ] 新增迁移 `backend/alembic/versions/0030_session_tool_names.py`，给 `sessions` 增加 `tool_names` 文本列，默认空字符串。同步改 `db.py` 补列路径。
- [ ] 改 `backend/app/services/loop_round.py` `job_tools`。首次为空时按当前 `model_rows` 顺序写入 `sessions.tool_names`。之后按该顺序输出。
- [ ] 改 `backend/app/agents/context/summary.py`。增加后台压缩入口。循环在步与步之间查看是否已有可采用的摘要。
- [ ] 改 `verification/loop/Loop.tla` 和 `check.py`。并行只读仍要满足 `SaveBeforeExecute`、`ResultBeforeNextModel`、`OneProviderInvoke`。`OneProviderInvoke` 若只模型化了一次调用，要扩成两次只读调用，并保持每个调用只执行一次。
- [ ] 新增 `backend/tests/test_tool_schedule.py`、`backend/tests/test_file_mutation_queue.py`。扩展 `backend/tests/test_context_manager.py`。

**谁可以并行。** 不能只看 `effect`。

可以并行的调用同时满足下面三条。

- 不需要确认卡。
- 调用不走桌面写。
- 名字属于 `kb`、`web`、`web_fetch`、`read_file`、`search_files`，或日历的只读动作。

必须独占的调用包括下面这些。

- `calendar` 的创建、改期、取消、删除、回复、选择。它虽然登记为 `effect="read"`，但会打开确认卡。
- `sandbox`。它登记为 `effect="read"`，但会执行代码。
- `write_file`、`patch`、`terminal`、需要确认的 `process_manage`。
- `mail.send`、`errand.place`。
- 任何 `needs_confirm` 为真的调用。

一批里只要有一个独占调用，该调用等待当前并行读结束，并且在它结束前不启动新的调用。这是 Codex 写锁的行为。

**工具顺序。**

- 会话第一次请求模型时，把当时的模型侧工具名按发送顺序写入 `sessions.tool_names`。
- 之后同一会话按这个数组排序。
- `web_constraint=forbid` 时可以省略 `web` 和 `web_fetch`，其他名字相对顺序不变。
- 新注册的工具追加在数组末尾，并写回 `tool_names`。
- 不因为某次请求临时隐藏某个工具，就重排其余工具。

**后台压缩。**

- 循环在一步结束后检查上下文是否超过 `context_compact_ratio`。
- 超过则启动后台压缩，前台继续下一步。
- 下一步真正需要缩短上下文时，再等待尚未完成的压缩。
- 压缩期间若会话又写入了更新的消息，且摘要覆盖点已经落后，丢弃这次结果。
- 压缩失败只记日志，前台继续用未压缩上下文。
- 第三阶段已经保住 `refresh_session_context` 和 `sessions.context_summary`。本阶段只把压缩改成后台任务，不重做摘要入口。

**明确不做。**

- 不把确认卡改成并行弹出多张互相覆盖的卡。同一批里多张确认卡仍按现有 `open_cards` 一次打开。
- 不改日历墙钟和确认卡字段。
- 不把 Hermes 的 Anthropic cache breakpoint 接到 DeepSeek 请求上。
- 每次请求继续发送完整工具表。Pi 的 `toolsAdded` 和 `toolsRemoved` 留在上游对照里。

**回滚。** 回退该 PR，并执行 `0030` 的 downgrade。调度回到逐条 `_one_pass`。

**你应看到。**

- [ ] 同一轮里两个 `kb` 或 `web` 只读调用的开始时间重叠，两个结果都落库后才有下一次模型请求。
- [ ] 同一轮里一个只读和一个写入确认同时出现时，写入确认不会和只读交叉执行。
- [ ] 同一会话第二次请求的工具名顺序与第一次相同。请求里仍是完整工具表，没有 `toolsAdded` 字段。
- [ ] 长会话超过阈值后，摘要在后台更新，当前回答不被这次压缩堵住。

**验证，单元。**

- [ ] 调度测试。两个只读调用重叠。一个只读加一个 `write_file` 不重叠。`calendar` 创建不进入并行集合。`sandbox` 不进入并行集合。
- [ ] 每个并行调用都有自己的 `pending -> running -> result`。
- [ ] 工具顺序测试。第二次 `job_tools` 的名字顺序等于 `sessions.tool_names`。
- [ ] 压缩测试。覆盖点落后时丢弃后台结果。
- [ ] 运行 `cd backend && python -m pytest tests/test_tool_schedule.py tests/test_file_mutation_queue.py tests/test_loop_job.py tests/test_context_manager.py -q`。
- [ ] 运行更新后的 `python3 verification/loop/check.py`。

**验证，现场。**

- [ ] 提一个需要同时查知识库和网页的问题。通过条件是两个工具都执行，回答同时用到两边的结果。
- [ ] 同一会话连问两句。通过条件是两次请求的工具列表顺序一致。可从日志或测试钩子核对。
- [ ] 用足够长的会话触发压缩。通过条件是回答仍返回，摘要字段被更新。

**验证，性能。**

- [ ] 指标是两个只读工具的墙钟时间。基线是第三阶段合入后的串行耗时。失败线是并行后不比串行快，且两个工具各自都超过 1 秒。若环境里工具本身短于 200 毫秒，改用测试里的延迟假工具，要求并行墙钟小于串行墙钟的 75%。
- [ ] 指标是触发压缩的那一轮的首 token 时间。失败线是比未压缩时长 50% 以上。后台压缩不应把这一轮堵到压缩结束。

## 11. 各阶段都要守住的边界

- 写入仍先出确认卡。点确认前不写日历，不改文件。
- `pending` 必须先于执行落库。崩溃后续跑同一条调用，不新造一条。
- 租约和 `exec_token` 仍决定谁能执行。门铃只负责叫醒，不代替租约。
- 桌面任务仍走现有转发和完成回写。
- 不把参考仓库提交进本仓库。
- 不在本计划 PR 里改产品代码。

## 12. 实现时的文件边界

| 阶段 | 可以改 | 不要改 |
| --- | --- | --- |
| loop-1 | `llm.py`、`loop_round.py`、`schedule_confirm.py`、`calendar.py`、`mail_entry.py`、`errands.py`、`watchdog_body.py`、`job_body.py`、`config.py`、`repetition_guard.py`、loop 的 TLA 与测试 | 前端、迁移、`chat.py` 的分类入口 |
| loop-2 | `0029` 迁移、`models.py`、`db.py`、门铃、收件箱、`resume.py`、`chat.py` 的收件箱写入、`job_body.py` 的单消费者取件、前端输入和停止、resume 的 TLA | 删除分类器、删除 `run_agent_workflow` |
| loop-3 | `chat.py`、`dispatch.py`、`workflow.py` 的聊天引用、评测入口、`task_run.py`、`job_body.py` 的转录和收尾、`assembler.py`、`memory.py`、`summary.py` 的现有调用、前端停止语义、Talk、Loop、Resume 的 TLA | 工具并行、压缩算法 |
| loop-4 | `_one_pass` 调度、`0030` 迁移、`job_tools`、`summary.py`、loop 的 TLA | 聊天入口合同 |

## 13. 本计划尚未证明的事

- 没有在运行中的服务上测量确认后的实际等待。代码显示确认路径不调用 `dispatch_task`，看门狗周期是 60 秒。现场基线要在第一阶段实现前补测。
- 没有用真实模型打出 `length` 截断和重复循环。第一阶段测试先用假的流式增量。
- DeepSeek 兼容接口是否稳定返回 `finish=length`，要在第一阶段用一次真实超长输出核对。若供应商返回别的结束原因，计划要补映射，不能默默执行截断参数。
- 第三阶段把断开 SSE 改成不停循环。这会改变今天关掉页面就停前台回答的手感。硬停止仍在。这个产品差别要在第三阶段现场检查里给操作者看。
- 第二阶段把停止改成停作业。今天停止只停前台 turn。这个差别也要在第二阶段现场检查里给操作者看。
- 第二阶段多作业时，转向只交给 `generation` 最大的打开作业。今天分类器在多个作业且没有目标时会 `ask`。这个差别要在第二阶段现场检查里给操作者看。
- 普通聊天发送不写 `followup`。排空规则仍保留这个 `kind`。若以后要加单独的排队动作，另开计划。
