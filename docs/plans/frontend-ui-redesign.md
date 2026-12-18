# Omni-Butler 前端改版计划

本文只定计划，不改产品代码。对应 PR 只含本文。

实现分成三份 PR，按下面的顺序合入 `release`。每一份都要能单独审查，并通过当时已有的前端测试、`tsc` 和桌面构建。三份都改交互，合入前等操作者看过真实界面。

参考外观来自 [DS-Bot](https://github.com/Fei-Craft/DS-Bot)（`Fei2411/DS-Bot` 指向同一仓库），Apache-2.0，计划核对的提交是 `9f5c1ee38f2e6da145afeed8e3559384089d22b6`（0.4.13）。图标几何以 `ds-bot/src/client/icons.js` 为准。`docs/images/{team,details,group,usage}.zh.png` 是更早的画面，用来看侧栏、标题胶囊、输入条和左导航设置窗，不用来抄当前源码里已经改掉的菜单。

配色继续用 `docs/plans/windows-desktop-design.md` 和 `frontend/src/styles/tokens.css` 里的浅色变量。那份旧文要求留下 56px 空列，并使用五个独立弹窗。本计划改掉这两处。实现 PR 不要改旧文。

## 落地顺序

```text
release
  └── 计划 PR：本文
        └── 实现 PR1：工作区外壳
              └── 实现 PR2：设置中心、登录页、确认框和中文文案
                    └── 实现 PR3：确认卡和右侧面板
```

PR2 等 PR1 合入后再从 `release` 拉分支。PR3 等 PR2 合入。两份都会改 `frontend/src/styles.css`，不能并行。

| PR | 标题 | 依赖 | 你能单独看完的结果 |
|---|---|---|---|
| 计划 | `docs(frontend): plan the workspace redesign` | `release` | 只有这一份 Markdown |
| PR1 | `feat(frontend): reshape the workspace shell` | 计划被接受 | 去掉空列，侧栏、顶栏、空状态、输入条、消息操作换成同一套按钮和图标 |
| PR2 | `feat(frontend): unify settings and feedback` | PR1 | 五个弹窗收成一个设置窗，登录页和删除确认不再用浏览器原生框 |
| PR3 | `feat(frontend): restyle cards and drawers` | PR2 | 确认卡和记忆、知识库、产物面板共用同一套头部和按钮 |

三份实现 PR 都改点击路径，属于审查门。计划 PR 不合入之前，不要开实现分支。

## 现状

这些事实在写计划时对过 `release` 的 `567c8bf`。

工作区在 `frontend/src/App.tsx`。已登录时从左到右是 `BotRail`、`SessionSidebar`、主列，以及按需挂上的知识库、记忆、产物面板。没有选中会话时，主列只有一句「从左侧选择或新建一个会话开始」。点「新建对话」会创建会话并选中它，主列变成空白的 `ChatWindow`，那句灰字不会出现。

`frontend/src/components/BotRail.tsx` 只渲染空的 `<nav className="bot-rail" aria-label="机器人" data-bot-rail="reserved" />`。`frontend/src/styles.css` 把它固定成 56px。`frontend/tests/daylightShell.test.mjs` 锁了这段空标记、56px 宽度，以及 `App.tsx` 必须挂上 `BotRail`。

侧栏宽 248px。底部 `.sidebar-foot-links` 是 `flex-wrap: wrap`。管理员在桌面端会看到「改密、设备、桌面设置、用户、审计、记忆、退出」，再加一行日历。换行发生在这 248px 里面。1000px 和 860px 时侧栏并不折叠。折叠只在 `max-width: 759px`。`min-width: 760px` 时「列表」按钮是 `display: none`。

右侧抽屉宽 340px。记忆和知识库已经互斥。产物不参与这组互斥，所以它和另一个抽屉可以同时打开。`max-width: 979px` 时 `.artifacts` 和 `.kb-panel` 被隐藏。860px 宽的窗口打不开抽屉。去掉 56px 空列之后，1000px 窗口在侧栏和一个 340px 抽屉同时打开时，主列大约剩 412px。两个抽屉同时打开会把主列压到大约 72px。现有规则把抽屉藏在 979px 以下。本计划不放宽这条，并在 PR1 改成三个面板同时只开一个。

顶栏在 `ChatWindow.tsx`，是左对齐标题加文字按钮「强制知识库」「管理文档」「记忆」。输入条已经是左附件、中输入、右发送。占位句有三套。附件只接受 JPEG、PNG、GIF、WebP。发送、停止的生命周期函数 `beginSend`、`setComposerText`、`stopChatStream` 被 `daylightShell.test.mjs` 和 `composerLifecycle.test.mjs` 锁住。

消息操作在 `MessageActions.tsx`，复制、重新生成、赞、踩一直显示。`ChatMsg` 没有时间字段。数据库 `messages.created_at` 存在，`backend/app/services/message_format.py` 的 `serialize_message` 没有把它返回给前端。

五个管理面都是各自的 `<dialog className="admin-card">`，由 `SessionSidebar.tsx` 分别开关。`UserAdminPanel.tsx` 只有创建表单。`backend/app/api/auth.py` 只注册了 `POST /api/auth/users`，没有列表、停用或改角色。

`window.confirm` 和 `window.alert` 只出现在三处。`SessionSidebar.tsx` 用于新建失败、删除会话、删除失败、重命名失败、断开日历失败。`MemoryPanel.tsx` 用于删除记忆。`KnowledgeBasePanel.tsx` 用于删除文档。设备撤销没有确认框。

`AcknowledgeCard.tsx` 的按钮和错误是英文。`ArtifactsPanel.tsx` 的徽章是英文 `Artifact`。`Markdown.tsx` 已经使用 `remark-gfm`，`styles.css` 没有给聊天气泡里的表格写样式。

桌面确认卡的 `data-status` 只加在 `ChatWindow.tsx` 里 `data-mode="desktop"` 的那一块。`desktop/preload.js` 的 `cardAwaitsConfirm` 只在状态为空白、`draft` 或 `pending` 时注入「确认」。这是 PR #147（`a847b30`）的守卫。其他确认卡用组件内部的 `phase` 判断，不读 `data-status`。

按钮现在不止三套。主色有 `btn-primary`。`auth-submit` 用在登录、创建用户和修改密码。危险确认有 `btn-danger`。线框有 `ghost-btn`、`new-btn`、`admin-cancel`。文字有 `sidebar-link` 和 `msg-action-btn`。图标尺寸有 `attach-btn` 和 `send-btn`。另外还有 `del-btn`、`sidebar-toggle`、`kb-reparse`、`code-open`、`artifact-reopen-btn`。

网页和桌面共用这一套前端。桌面设置只在 `isDesktopShell()` 为真时出现，也就是 `window.omniDesktop` 存在。`GET /api/desktop/local/status` 在非桌面模式返回 404（`backend/app/api/desktop.py`）。网页客户端不能增加 `enrollDevice`。`backend/tests/test_desktop_surface.py` 会扫 `frontend/src`。

## 设计决定

颜色、字号、圆角、阴影继续用 `--ob-*`。不引入 Tailwind，不加暗色主题，不用 `backdrop-filter`。用户气泡保持 `#070707`，助手气泡保持 `#EEEEEE`，强调蓝保持 `#4462F6`。

空列删掉，连同 `BotRail.tsx`、`.bot-rail` 和只为它存在的 `--ob-bg-rail`。`#F3F3F3` 今天只写在这个变量上。删掉变量以后，`daylightShell.test.mjs` 里对这个色值的断言也要删，不能留着一个没用的色值来迁就测试。不在侧栏里做多机器人列表。`DEFAULT_BOT_ID` 保持 `"default"`，本计划不动它。

按钮收成三种，危险色是主按钮上的一个调，不是第四套皮肤。

| 层级 | 类名 | 用于 |
|---|---|---|
| 主按钮 | `btn-primary` | 发送以外的确认、创建、保存 |
| 主按钮危险调 | `btn-danger` | 已有的删除确认。背景仍是 `--ob-danger` |
| 次按钮 | `btn-secondary` | 现在的 `ghost-btn`、`new-btn`、`admin-cancel` |
| 图标按钮 | `btn-icon` | 顶栏、侧栏行、关闭。圆形，28px |

`auth-submit` 不只有登录页。`LoginPage.tsx`、`UserAdminPanel.tsx`、`ChangePasswordPanel.tsx` 都在用，三处都在 PR2 改成 `btn-primary`。输入条的 `attach-btn` 和 `send-btn` 保持这两个类名，因为 `daylightShell.test.mjs` 按类名查找它们的顺序。外观改成圆形，不把类名换成 `btn-icon`。

`del-btn` 和 `sidebar-toggle` 在 PR1 换成图标按钮。`kb-reparse`、`code-open`、`artifact-reopen-btn` 在 PR3 换成次按钮或图标按钮。`sidebar-link`、`msg-action-btn`、`new-btn`、`admin-cancel`、`ghost-btn`、`auth-submit` 在调用点迁完后，从 TSX 和 CSS 里去掉。PR3 删最后剩下的旧类。

`desktopPanels.test.mjs` 锁了 `.btn-primary` 的背景 `#4462F6`、文字 `#FFFFFF`、圆角 `999px`、无边框，以及 `.btn-danger` 的背景 `#D11A2E`。主按钮不要改成 `auth-submit` 那种 8px 圆角。`.upcoming-events` 保持圆角 12px、无阴影。`.desktop-command` 保持 `#F7F7F7` 和等宽字体。

图标放在新文件 `frontend/src/components/icons.tsx`。从 DS-Bot 的 `icons.js` 移植下面这些通用图标，改成 TSX。画布都是 `viewBox="0 0 20 20"`。多数是描边 1.5 或 1.6、圆头圆角、`currentColor`。两处例外按上游原样保留。`ArrowUpIcon` 的描边是 1.8。`StopIcon` 是填充方块，没有描边。移植时去掉上游的 `bt-ico-send`、`bt-ico-copy-front` 这类类名。不移植鲸鱼、`FishLogo`、供应商标志、连接器标志。

| 图标 | Omni 用途 |
|---|---|
| `PlusIcon` | 新建对话，输入条附件 |
| `SearchIcon` | 会话过滤 |
| `SidebarIcon` | 窄窗口里的会话列表开关 |
| `ArrowUpIcon` | 发送 |
| `StopIcon` | 停止生成 |
| `CloseIcon` | 关闭设置、面板、图片 |
| `PencilIcon` | 重命名会话，编辑记忆 |
| `TrashIcon` | 删除 |
| `CopyIcon` | 复制 |
| `RefreshIcon` | 重新生成，重新解析 |
| `ThumbUpIcon` / `ThumbDownIcon` | 赞、踩 |
| `GearIcon` | 头像旁边的菜单按钮，不替代菜单里的文字项 |
| `InfoIcon` | 回执卡 |
| `MemoryIcon` | 顶栏记忆 |
| `FileIcon` | 顶栏知识库 |
| `CodeIcon` | 顶栏产物 |
| `CalendarIcon` | 日历状态 |
| `PersonIcon` | 用户头像占位 |
| `SignOutIcon` | 退出 |
| `MonitorIcon` | 设备 |
| `LockIcon` | 安全 |
| `CheckIcon` | 已连接、已确认 |

`icons.tsx` 文件头写明这是修改过的派生文件，上游是 `https://github.com/Fei-Craft/DS-Bot` 的 `ds-bot/src/client/icons.js`，提交 `9f5c1ee38f2e6da145afeed8e3559384089d22b6`，版权 `Copyright 2026 Fei2411 and the DS Bot contributors`，许可证 Apache-2.0。同一 PR 增加两份说明，不给整个仓库换许可证。

- `frontend/THIRD_PARTY_NOTICES.md` 只保留和这批图标有关的版权行、上游路径和「本文件已修改」。
- `frontend/third_party/Apache-2.0.txt` 放 Apache-2.0 全文，满足该许可证对接收方的许可证副本要求。

品牌标记单独做，不从 DS-Bot 取路径。新文件 `frontend/src/components/BrandMark.tsx`。28×28，`viewBox="0 0 32 32"`。蓝色圆角方底用 `--ob-accent`。白色前景是一只原创的铃：上圆、下托，几何即可。旁边已有「Omni-Butler」文字时，标记 `aria-hidden`。单独出现时 `aria-label="Omni-Butler"`。实现后用检索确认 `BrandMark.tsx` 的路径数据没有出现在 DS-Bot 的 `docs/images/logo.svg` 或 `logo-dark.svg` 里。

会话搜索只过滤已经加载的 `sessions[].title`，不区分大小写，不请求网络。没有匹配时显示「没有匹配的会话」。清空输入后恢复分组列表。不做消息全文搜索，因为没有这个接口。

设置窗只有一个 `<dialog>`，左导航加右内容。分段 id 用这个联合类型，调用点不要再各存一个布尔。

```ts
type SettingsSection =
  | "general"
  | "model"
  | "updates"
  | "devices"
  | "users"
  | "audit"
  | "security";
```

桌面端导航是「通用、模型、更新、设备」，管理员再加「用户、审计」，所有人有「安全」。网页端不渲染「通用、模型、更新」。默认分段：桌面是「通用」，网页是「设备」。

删除确认和错误提示在 PR2 收成一个宿主。数据形状放在 `useStore`，全应用只有这一份。

```ts
type ConfirmRequest = {
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel: string;
  tone: "default" | "danger";
};

type ToastItem = {
  id: number;
  text: string;
  tone: "ok" | "danger";
};
```

`askConfirm` 返回 `Promise<boolean>`。原有中文问句保持不变。

时间分隔需要 `serialize_message` 多返回一个只读字段 `created_at`，ISO 字符串。这是三份实现 PR 里唯一的后端改动，放在 PR1。没有这个字段时，该条消息不另起一天。不在前端编造时间。

## PR1 工作区外壳

- [ ] 依赖。计划 PR 已被接受。从当时的 `release` 拉分支。
- [ ] 改这些文件。
  - `frontend/src/styles/tokens.css`
  - `frontend/src/styles.css`
  - `frontend/src/components/icons.tsx`（新增）
  - `frontend/src/components/BrandMark.tsx`（新增）
  - `frontend/THIRD_PARTY_NOTICES.md`（新增）
  - `frontend/third_party/Apache-2.0.txt`（新增）
  - `frontend/src/components/BotRail.tsx`（删除）
  - `frontend/src/App.tsx`
  - `frontend/src/components/EmptyState.tsx`（新增）
  - `frontend/src/components/SessionSidebar.tsx`
  - `frontend/src/components/ChatWindow.tsx`
  - `frontend/src/components/KnowledgeBasePanel.tsx`（只把「强制知识库」开关移进头部）
  - `frontend/src/components/MessageActions.tsx`
  - `frontend/src/store/useStore.ts`
  - `frontend/src/api/client.ts`（`ChatMsg` 增加可选 `created_at`）
  - `backend/app/services/message_format.py`（只增加 `created_at`）
  - `frontend/tests/daylightShell.test.mjs`
- [ ] 不改。五个设置组件、确认卡文案、`desktop/preload.js`、`data-status`、`data-mode="desktop"` 上的其他 `data-*`、输入条的 `beginSend` 顺序。
- [ ] 这一份只做外壳。按钮新类落地，图标和品牌标记落地，空列删除，侧栏、顶栏、空状态、输入条、消息操作换成新外观。删除会话仍暂时调用 `window.confirm`，PR2 再换掉。

### 侧栏 `SessionSidebar.tsx`

顶部两行。第一行是 `BrandMark`、文字「Omni-Butler」、圆形「新建对话」。新建仍走 `createSession`，失败时的 `window.alert` 留到 PR2。第二行是搜索框，`aria-label="搜索会话"`，占位「搜索会话」。

列表保持 `今天 / 昨天 / 过去7天 / 更早`。行悬停和当前项沿用 `--ob-bg-hover` 与 `--ob-bg-active`。今天删除钮只有 `title="删除"`，没有 `aria-label`，重命名只靠双击标题。PR1 在行尾加上铅笔按钮，并给两个按钮分别设置 `aria-label="重命名"` 和 `aria-label="删除"`。双击标题重命名保留。生成中的圆点保留。

底部两行，不再用一串文字链接。第一行是圆形首字头像、名称，点击打开向上的菜单。菜单项按这个顺序，没有权限的不渲染。

1. 桌面设置。仅 `isDesktopShell()`。
2. 设备。
3. 用户。仅 `user.is_admin`。
4. 审计。仅 `user.is_admin`。
5. 修改密码。
6. 退出。

菜单用现有 Level 2 阴影 `--ob-shadow-2`，`Esc` 和外部点击关闭。记忆不放进这个菜单，改到顶栏。不要把这六项收成一个「设置」。`desktopPanels.test.mjs` 要求「桌面设置」这四个字出现在 `SessionSidebar.tsx` 里，并且位置在 `isDesktopShell` 之后。头像按钮用 `GearIcon`，菜单项仍是上面的文字。

第二行是日历。已连接时一个绿点、邮箱（超出省略）、断开。未连接时只有「连接 Google 日历」。`mail_access` 或 `drive_access` 为 false 时，保留现在的授权短句，单独一行，因为那是未完成的授权，不是装饰。断开失败的 `window.alert` 留到 PR2。

### 顶栏、空状态、输入条、消息操作

顶栏改成居中的圆角胶囊，里面是当前会话标题，单行省略。右侧图标按钮：

- 记忆。`aria-label="记忆"`。打开 `MemoryPanel`。
- 知识库。仅 `kbEnabled`。`aria-label="知识库"`。打开 `KnowledgeBasePanel`。
- 产物。`aria-label="产物"`。当前会话的消息里有 `artifact`，或 store 里已经打开了一份产物时，按钮可点，并打开这一份。切换会话时 `setActive` 会清掉 store 里的产物。按钮以当前会话消息为准，不要等用户先点消息里的「查看图表」。没有产物时禁用，`title="还没有产物"`。不新增产物列表接口。

三个面板同时只打开一个。`setMemoryPanelOpen` 和 `setKbPanelOpen` 已经互相关掉对方。PR1 把 `openArtifact` 也放进同一组。打开产物时关掉记忆和知识库，打开记忆或知识库时关掉产物。这样 1000px 窗口最多只有一个 340px 抽屉。

「强制知识库」从顶栏移到知识库面板头部，仍是同一个 `useKb` 开关，说明标题保留。`daylightShell.test.mjs` 现在要求 `ChatWindow.tsx` 的 `kbEnabled` 分支里同时出现「管理文档」和「强制知识库」。PR1 改测试：分支里出现 `aria-label="知识库"`，「强制知识库」改到 `KnowledgeBasePanel.tsx` 断言。功能不删。

路由和阶段提示（「联网搜索」「日程安排」「正在连接模型…」等）留在胶囊下方，用现在的 `.route-hint`，不做成按钮。

窄窗口的「列表」改成 `SidebarIcon`，`aria-label` 仍是「会话列表」。760px 及以上继续隐藏。

空状态做成 `EmptyState.tsx`，两处使用。会话刚点开时 `messages` 还是空数组，`hydrated` 仍是 false。这时不渲染空状态，避免每次切换都闪一屏问候。

- `activeId == null` 时，`App.tsx` 的主列渲染它，并带上「也可以从左侧打开已有会话」。点提示会 `createSession`，选中新会话，再把这句话送出。
- 已打开的会话 `hydrated && messages.length === 0` 时，`ChatWindow` 的消息区渲染它，不带那句左侧提示。点提示直接在当前会话送出，不再另建会话。`UpcomingEvents` 仍在消息区上方，空状态不取代它。

文案是品牌标记、一句「今天想先做哪一件？」，以及下面三句。第三句在知识库关闭时换成不依赖文档的句子。

1. 今天有什么安排
2. 帮我起草一封邮件
3. 知识库开启时用「根据已上传的文档回答一个问题」，否则用「记住一个我的偏好」

点按期间三个按钮禁用，避免连点建出两个会话。送出走现有的 `startChatStream`。store 里用一个一次性的 `pendingSend`，`ChatWindow` 挂上后消费一次。失败提示在 PR2 改成页内提示。空状态下方保留一句「也可以从左侧打开已有会话」。

输入条保持左、中、右。左侧圆形加号仍打开现有图片选择，`accept` 不变，`aria-label` 仍是「添加图片」。不要把加号做成任意文件上传。占位默认改成「给 Omni-Butler 发消息」。只有强制知识库打开时，占位改成「基于已上传文档提问」，让这个模式还看得见。发送按钮保持实心蓝和上箭头。生成中仍是停止按钮。`data-composer` 的单行、多行圆角不变。

助手消息底部的四个操作默认隐藏。悬停、`:focus-within`，以及 `@media (hover: none)` 时显示。已经点过的赞或踩在鼠标离开后仍显示。复制成功用按钮上的 `aria-live` 报「已复制」，不留一条常驻文字。分隔线去掉。

时间分隔只在本地日历日变化时插入，文案用「今天」「昨天」或 `YYYY-MM-DD`。读 `created_at`。本地尚未带回时间的气泡跟着上一条，不单独插一条。

`messages.created_at` 由 `_utcnow()` 写成带时区的 UTC，列类型却是不带时区的 `DateTime`。从 SQLite 读回来可能变成没有 `Z` 的字符串。`serialize_message` 增加这一个字段。有时区就用 `isoformat()`。没有时区就在末尾补 `Z`。空值用 `""`。不改其他键。前端分组用 `frontend/src/utils/sessionGroups.ts` 的 `parseSessionTime`，它已经会给没有时区的字符串补 `Z`。不要对这种字符串直接 `new Date`。

### PR1 你能看到的结果

登录后左侧没有 56px 灰条。侧栏顶部是标记、搜索和加号。底部是头像和一行日历，1000px 与 860px 都不再折成三四行文字。新会话中间有问候和三句提示。输入条是浅色胶囊，右侧是蓝发送钮。助手回复的操作在鼠标移上去之后才出现。

### PR1 验证

- [ ] 单元。在 `frontend` 运行 `npm test` 和 `npx tsc --noEmit`。`daylightShell.test.mjs` 改为断言没有 `BotRail`、没有 `.bot-rail`，并删掉文件顶部对 `BotRail.tsx` 的读取。色值循环里去掉 `#F3F3F3`。侧栏仍是 248px。输入条顺序仍按 `attach-btn` 然后 `textarea` 然后 `send-btn` 断言。`#FCFCFC`、`#EEEEEE`、`#070707`、`#4462F6`、`#5E5E5E`、`#6E6E6E` 还在。
- [ ] 后端。在 `backend` 运行 `python -m pytest tests/test_talk.py tests/test_calendar_create_receipt.py tests/test_call_owner.py tests/test_desktop_surface.py -q`。消息 JSON 若被断言成固定键集合，在本 PR 里把 `created_at` 加进断言，不要去掉这个字段。
- [ ] 实测。按文末 PR1 清单，在 Electron 和网页各走一遍。860px 时抽屉仍隐藏。1000px 时侧栏底部是两行，主列不被挤出窗口。
- [ ] 性能。登录后停在未选会话的主页，记录 Fetch/XHR 路径。基线先在 `release` 量。网页上预期是 `/api/capabilities`、`/api/auth/me`、`/api/sessions`、`/api/calendar/google/status`。Electron 在已有会话时还会为桌面通知去拉 `/api/sessions/{id}/jobs` 和 `/api/sessions/{id}/events`，这两条算现有行为，不算失败。搜索框输入时路径集合不变。出现用户列表、消息搜索，或还没打开设置就请求设备、审计，算失败。

## PR2 设置中心、登录页和反馈

- [ ] 依赖。PR1 已合入 `release`。
- [ ] 改这些文件。
  - `frontend/src/components/settings/SettingsCenter.tsx`（新增）
  - `frontend/src/components/ConfirmDialog.tsx`（新增）
  - `frontend/src/components/ToastHost.tsx`（新增）
  - `frontend/src/components/DesktopSettingsPanel.tsx`
  - `frontend/src/components/DevicesPanel.tsx`
  - `frontend/src/components/UserAdminPanel.tsx`
  - `frontend/src/components/AuditPanel.tsx`
  - `frontend/src/components/ChangePasswordPanel.tsx`
  - `frontend/src/components/useAdminDialog.ts`
  - `frontend/src/components/SessionSidebar.tsx`
  - `frontend/src/components/MemoryPanel.tsx`
  - `frontend/src/components/KnowledgeBasePanel.tsx`
  - `frontend/src/components/LoginPage.tsx`
  - `frontend/src/components/AcknowledgeCard.tsx`
  - `frontend/src/components/ArtifactsPanel.tsx`（只改徽章和 `aria-label` 文案）
  - `frontend/src/components/Markdown.tsx`（「在 Artifact 打开」）
  - `frontend/src/api/client.ts`（回执失败的英文回退）
  - `frontend/src/App.tsx`（挂上确认框和 toast 宿主）
  - `frontend/src/store/useStore.ts`
  - `frontend/src/styles.css`
  - `frontend/tests/desktopPanels.test.mjs`（只改 `<DesktopSettingsPanel` 的挂载位置断言）
- [ ] 不改。用户接口、设备接口、审计接口、桌面桥的方法名、确认卡的业务句子、`preload.js`。
- [ ] 这一份把次级页面收成一个窗口，并把浏览器原生对话框换成页内组件。

### 设置窗

`SettingsCenter` 是唯一的 `<dialog className="settings-window admin-card">`。宽度 `min(960px, calc(100vw - 48px))`，高度 `min(640px, calc(100vh - 64px))`。`dialog.admin-card` 的 16px 圆角和 `dialog.admin-card::backdrop` 的遮罩规则留下，`desktopPanels.test.mjs` 在量这两个值。左侧导航宽 200px，右侧内容最大宽 720px。分组标题用 `--ob-fs-title-card`、`--ob-fw-title-card`、`--ob-lh-title-card`。没有名为 `title-card` 的类。右上角是 `CloseIcon`，`aria-label="关闭"`。`Esc`、遮罩点击、关闭按钮都走现在的 `useAdminDialog` 行为。焦点留在这个原生 dialog 里。

`DesktopSettingsPanel.tsx` 继续负责桌面分段，文件里保留 `DEFAULT_DESKTOP_SETTINGS` 这个名字和「开机自动启动」。它不再自己包 `<dialog>`。`desktopPanels.test.mjs` 今天还要求 `SessionSidebar.tsx` 里出现 `<DesktopSettingsPanel`。PR2 把这条断言改到 `SettingsCenter.tsx`，并要求桌面分段包在 `isDesktopShell()` 里。侧栏里的「桌面设置」文字断言不动。

导航分组标题用「桌面」「管理」「账户」。网页不渲染「桌面」组。

通用。开机自动启动、系统通知，仍是点开关就保存，不另做整页保存。下面一行本机状态，文案继续用现在的「本机工具已就绪」「本机设备已撤销，本地工具已停用」「本机设备尚未建立」。按钮文字保持「打开设备」，只切换到设备分段，不关掉窗口。「打开日志目录」留在这里。

模型。标签改成「模型地址」和「密钥」。保存按钮放在分段右下，去掉现在的 `.desktop-llm-save` 通栏。空密钥仍表示不覆盖已保存的密钥。成功仍显示「已保存」。

更新。「当前版本」和更新说明。按钮「检查更新」「立即重启并更新」右对齐。不在这里重复设备表。

设备。桌面端顶部是状态卡。状态点：`active` 绿，`revoked` 红，`not_enrolled` 灰。非 `active` 时主按钮仍是「重新建立本机设备」，只在桌面端渲染。网页不调用 `getLocalDeviceStatus`。表格增加表头「名称」「建立时间」「操作」。撤销用次按钮加危险色文字，仍是一次点击，不新增确认框。空态仍是「还没有设备」。

用户。只有现在的创建表单：用户名、初始密码、显示名称、创建。成功句仍是「已创建用户「…」」。分段顶部写一句「这里只能创建用户。目前没有用户列表接口。」不要做假表格，也不要在这个 PR 加 `GET /api/auth/users`。

审计。删掉「容器重建后仍保留在数据库。」表头、斑马纹（偶数行用 `--ob-bg-sidebar`）、`decision` 用小胶囊着色。`ok` 为真用成功色，为假用危险色，其余用弱色。单元格文字仍是接口返回的 `decision`，不翻译成另一套词。用户列仍显示 `user_id`，因为接口没有用户名。空态仍是「暂无记录」。

安全。就是现在的修改密码表单。主按钮「保存」右对齐。校验句「两次输入的新密码不一致」和成功句「密码已更新」不变。

侧栏菜单的每一项打开同一个设置窗，并带上对应的 `SettingsSection`。点头像先出菜单，不直接打开设置，否则「退出」没有入口。

### 登录页、文案、确认和 toast

登录页在卡片上方放 `BrandMark`。卡片继续居中，宽度保持 `styles.css` 里的 380px，加上 `--ob-shadow-3`。错误从纯红字改成浅底条：背景 `--ob-danger-bg`，文字 `--ob-danger`，圆角 `--ob-r-input`。接口返回的「用户名或密码错误」等句子不改。

`AcknowledgeCard` 只改这三句英文。卡片上的 `sentence` 来自后端，不动。

| 现在 | 改成 |
|---|---|
| `Acknowledge and allow one new attempt` | 确认并允许再试一次 |
| `Acknowledged` | 已确认 |
| `Could not acknowledge the unresolved call` | 暂时无法确认这次未完成的调用 |

`client.ts` 里同一句英文回退一起改，避免两边不一致。

产物徽章按类型显示「图表」「文档」「代码」，不再显示 `Artifact`。`aria-label` 改为「产物面板」。Markdown 工具条「在 Artifact 打开」改为「在产物中打开」。面板的其余布局留到 PR3。

确认框和 toast 替换下面每一次原生调用。问句和失败回退句保持原文字。

| 位置 | 现在 | 改成 |
|---|---|---|
| 删除会话 | `confirm`「确定删除该会话吗？删除后内容将无法恢复。」 | 危险确认，确认钮「删除」 |
| 新建会话失败 | `alert` | danger toast，回退「新建会话失败」 |
| 删除会话失败 | `alert` | danger toast，回退「删除失败」 |
| 重命名失败 | `alert`「重命名失败」 | danger toast |
| 断开日历失败 | `alert` | danger toast，回退「断开失败」 |
| 删除记忆 | `confirm`「确定删除这条记忆？删除后新会话将不再使用它。」 | 危险确认 |
| 删除文档 | `confirm`「确定删除该文档及其分块？」 | 危险确认 |
| 空状态或重命名以外的页内错误 | 已有的段落错误可以保留 | 原先走 `alert` 的改 toast |

`App.tsx` 根上挂一个确认宿主和一个 toast 宿主。这些操作只从已登录界面触发。确认框也是原生 `<dialog>`。它叠在设置窗之上时，用第二个 dialog，不要再写一套焦点陷阱。不要用 `window.confirm`。

聊天气泡里的 GFM 表格补样式。选择器落在 `.bubble table`。表头背景 `--ob-bg-sidebar`，单元格 12px，`tabular-nums`，边框 `--ob-line`，横向溢出由表格自己滚动。不改 `remark-gfm` 的接入方式。

### PR2 你能看到的结果

点头像先出菜单，再进入同一个设置窗。网页上看不到模型地址和更新。桌面上看得到，标签是中文，保存钮在右侧。用户页说明不能列表。删除会话、记忆、文档时出现页内确认，不再出现浏览器框。登录失败是浅红条。确认回执卡的按钮是中文。

### PR2 验证

- [ ] 单元。`npm test` 与 `npx tsc --noEmit`。`desktopPanels.test.mjs` 仍能找到「本机设备已撤销，本地工具已停用」「重新建立本机设备」「开机自动启动」「桌面设置」。`<DesktopSettingsPanel` 的断言改到 `SettingsCenter.tsx`。`dialog.admin-card` 的圆角和遮罩断言保持通过。
- [ ] 检索。`frontend/src` 里不再有 `window.confirm` 或 `window.alert`。`rg "window\\.(confirm|alert)" frontend/src` 结果为空。
- [ ] 实测。按文末 PR2 清单。网页打开设置，导航里没有「通用」「模型」「更新」。桌面包打开这三个分段，保存模型后密钥框被清空，已保存的密钥仍可用。
- [ ] 性能。打开主页不请求 `/api/auth/users`、`/api/audit/tools`、`/api/desktop/devices`。只有进入对应分段才请求。对照 PR1 的基线，空闲路径不增加。

## PR3 确认卡和右侧面板

- [ ] 依赖。PR2 已合入 `release`。
- [ ] 改这些文件。
  - `frontend/src/styles.css`
  - `frontend/src/components/ScheduleCard.tsx`
  - `frontend/src/components/FollowupCard.tsx`
  - `frontend/src/components/MeetingBriefCard.tsx`
  - `frontend/src/components/MailSendCard.tsx`
  - `frontend/src/components/ErrandCard.tsx`
  - `frontend/src/components/UpcomingEvents.tsx`
  - `frontend/src/components/AcknowledgeCard.tsx`
  - `frontend/src/components/ChatWindow.tsx`（只动桌面卡的头部结构，`data-*` 原样留下）
  - `frontend/src/components/MemoryPanel.tsx`
  - `frontend/src/components/KnowledgeBasePanel.tsx`
  - `frontend/src/components/ArtifactsPanel.tsx`
  - `frontend/src/components/ChartArtifact.tsx`
  - `frontend/src/components/DocumentArtifact.tsx`
- [ ] 不改。`desktop/preload.js`、确认令牌、写入接口、测试锁住的中文句子、卡片的 `phase` 判断。
- [ ] 这一份只改外观层次。按钮仍调用原来的函数。

### 确认卡共用头部

每张卡的第一行是图标、标题、状态胶囊。图标用 PR1 的集合，日程用 `CalendarIcon`，邮件用 `FileIcon`，跑腿用 `CheckIcon`，回执用 `InfoIcon`。状态胶囊用现有语义色，不新写一套文案。

主操作用 `btn-primary`。取消、编辑、选用时段用 `btn-secondary`。删除确认继续用 `btn-danger`。按钮区右对齐。

这些句子一个字都不能改，测试在锁。

- `ScheduleCard`。「待确认删除」「确认删除」「先不删」「结果未知，未再次写入」「会前准备」「会后跟进」「参与人（姓名）」。确认钮在取消模式仍是 `btn-danger`，其他模式仍是 `btn-primary`。`writable` 仍是 `phase === "draft" || legacy`。`scheduleCard.test.mjs` 用十二个空格的缩进去找「标题」和「开始」两行。改样式时不要重排这两处标签的缩进。
- `MailSendCard`。「已发送」「结果未知，未再次发送。」「确认发送」。`phase === "confirmed"` 时不渲染按钮。
- `FollowupCard`。「确认加到日历」，以及测试锁住的粘贴、授权、不可用句子。只有 `action.phase === "draft"` 的动作可以提交。
- `ErrandCard`。「确认下单」。`phase === "confirmed"` 时不渲染按钮。
- `MeetingBriefCard` 仍然没有确认按钮，也不要给它加。`briefingCard.test.mjs` 禁止这个文件里出现「确认」两个字，状态胶囊也不能写成含「确认」的句子。现有状态词「这场会」可以留。
- `UpcomingEvents` 标题仍是「近日日程」。它改成浅色条目，不做成带主按钮的确认卡。

桌面卡必须继续输出这些属性，值的来源不变。

- `data-mode="desktop"`
- `data-confirm-token`
- `data-action`
- `data-fingerprint`
- `data-summary`
- `data-local-target`
- `data-local-args`
- `data-device-id`
- `data-status={phase ?? "draft"}`

不要把 `scheduleCard.content` 或 `scheduleCard.arguments` 写进 DOM。`preload.js` 注入的按钮文字仍是「确认」。PR3 可以给这块卡加图标和标题行，不能改属性，也不能在 `confirmed` 或其他非待确认状态自己再画一颗确认钮。

`AcknowledgeCard` 的按钮用 PR2 的中文。错误放进 `.schedule-note`，句子不变。`accepted` 后按钮仍然禁用。

行内错误继续用 `.schedule-note`。不要改成只靠颜色、没有文字的图标。

### 右侧面板

三个面板共用头部。左图标、中文标题、右关闭图标。标题分别是「记忆」「知识库」「产物」。关闭 `aria-label="关闭"`。

记忆。添加表单默认收起。主按钮「添加记忆」展开它。种类仍是「身份」「偏好」「实体」。键和内容的占位可以改短，提交仍要求两者都有。列表每条是卡片，种类用小标签，编辑和删除用图标。账本上的「变更前」「变更后」「待确认」「恢复」「放弃」保留。说明收成一句「只记跨会话仍然成立的身份、习惯和实体。」

知识库。上传区是虚线拖放区，点击和拖入都走现在的 `uploadDocuments`。限制句子保留：扩展名、20MB、一次 5 个。「问答优先」和顶栏移下来的「强制知识库」都留在面板里，不要合成一个开关。状态用胶囊，排队和解析用弱色，完成用成功色，失败用危险色。重新解析和删除用图标，`aria-label` 分别是「重新解析」「删除」。

产物。头部使用上面的共用结构。类型标签用 PR2 的「图表」「文档」「代码」。复制、导出 PNG、导出 SVG、目录这些动作保留，按钮改成次按钮或图标按钮。预览区的空图句「图表无法加载（可能未生成或数据为空）。」保留。

### PR3 你能看到的结果

每张确认卡第一眼能看出标题和状态，主按钮是蓝的，删除是红的，取消是次按钮。鼠标点确认之后，按钮按原来的 `phase` 消失或留下。右侧三个面板的头对齐。记忆打开时看不到空表单，除非点了「添加记忆」。

### PR3 验证

- [ ] 单元。`npm test` 与 `npx tsc --noEmit`。这些测试不改断言也能过。`scheduleCard.test.mjs`、`mailSendCard.test.mjs`、`followupCard.test.mjs`、`errandCard.test.mjs`、`briefingCard.test.mjs`、`desktopCard.test.mjs`、`desktopAcceptance.test.mjs`、`writeConfirmCard.test.mjs`。
- [ ] 后端。`python -m pytest tests/test_desktop_surface.py -q`。它检查桌面卡属性还在，并且前端没有 `enrollDevice`。
- [ ] 实测。按文末 PR3 清单。桌面确认卡在 `data-status` 为 `confirmed` 时，预加载脚本不再留下「确认」按钮。这一点在 Electron 里看，网页桩没有这段脚本。
- [ ] 性能。打开面板只打现在已有的记忆、文档请求。产物面板仍然不打 REST。空闲主页的路径集合与 PR2 相同。

## 视觉验收

每一阶段都要在 Electron 桌面窗口和浏览器里看。窗口先用 1280×820，再改到 1000×820 和 860×640。1280 用来看完整布局。1000 用来看抽屉打开后主列还在。860 用来看侧栏底部和输入条。860 时抽屉按现有媒体查询隐藏，不要为了截图改断点。

和 DS-Bot 并排时，只对这几项。浅底、侧栏、居中标题胶囊、胶囊输入条、左导航设置窗、线性图标。不对鲸鱼、多机器人、插件角标和用量图表。

### PR1

- [ ] 登录后没有 56px 空列。
- [ ] 侧栏有标记、标题、搜索、新建图标。
- [ ] 1000px 和 860px 下，底部是头像一行加日历一行。
- [ ] 未选会话和空白新会话都有问候和三句可点提示。点一句会发出去，且只建一个会话。
- [ ] 顶栏标题在胶囊里。记忆、知识库、产物是图标。知识库在 `kb_enabled` 为 false 时不出现。
- [ ] 输入条占位是「给 Omni-Butler 发消息」。加号只能选图片。发送是实心蓝。
- [ ] 助手消息的四个操作默认看不见，移上去或聚焦后出现。
- [ ] 跨天的历史消息之间有一条时间。同一天没有重复分隔。
- [ ] 含 GFM 表格的旧消息在 PR1 可以仍是浏览器默认表格。表格样式属于 PR2。

### PR2

- [ ] 头像菜单打开同一个设置窗。网页没有桌面三段。桌面三段的标签是中文。
- [ ] 模型保存钮在右侧，不是一条通栏蓝条。关闭钮在右上角。
- [ ] 设备表有表头。桌面状态点颜色对得上 `active`、`revoked`、`not_enrolled`。
- [ ] 用户页没有假列表。审计页没有「容器重建后仍保留在数据库」。
- [ ] 登录错误是浅红条，句子仍来自接口。
- [ ] 删除会话、记忆、文档都是页内确认。取消后数据还在。
- [ ] 聊天气泡里的 Markdown 表格有表头底色，窄窗口可以横向滚动。
- [ ] 回执卡按钮是「确认并允许再试一次」，成功后是「已确认」。

### PR3

- [ ] 日程、跟进、会议简报、邮件、跑腿、回执、近日日程、桌面卡，头部都是图标加标题加状态。
- [ ] 主按钮、次按钮、红色删除确认的层次一致。测试锁住的句子没有改。
- [ ] 已确认的邮件卡、跑腿卡不再显示主按钮。跟进卡不会提交非 draft 的动作。
- [ ] Electron 里桌面卡离开 draft 或 pending 后，「确认」按钮消失。
- [ ] 记忆、知识库、产物的头部对齐。记忆表单默认收起。
- [ ] 知识库拖放区、状态胶囊、重新解析和删除仍可用。
- [ ] 1000px 打开抽屉后，输入条仍可点。860px 抽屉不盖住主列。

## 后端缺口和非目标

缺口。实现时不要假装它们已经存在。

- 没有用户列表。只有管理员 `POST /api/auth/users`。没有停用、删除、改管理员。
- 没有消息搜索，也没有会话标题的服务端搜索。
- 消息时间今天不在 API 里。PR1 只加 `created_at` 一个字段。
- 审计行没有用户名，只有 `user_id`。
- 设备列表没有最后在线时间。撤销后的设备不会留在列表里。
- 产物没有 REST。面板读的是当前会话内存里的那一份。
- 网页没有桌面设置接口。模型地址、密钥、开机启动、更新都在 Electron 桥上。
- `capabilities.desktop_local` 目前没有被界面读取。显隐继续用 `isDesktopShell()`。

非目标。

- 不做多机器人，不建 `/api/bots`，不恢复空列。
- 不复制 DS-Bot 的鲸鱼、`FishLogo` 和供应商标志。
- 不把输入条加号扩成任意文件。
- 不给设备撤销新加确认框。
- 不改确认卡的业务句子、令牌和 `phase` 守卫。
- 不改 `desktop/preload.js` 的注入条件。
- 不在网页里露出注册设备的函数。
- 不加暗色主题，不加毛玻璃，不换 React 或 CSS 框架。
- 不在这三份 PR 里做用户列表的后端。若以后要做，单独开 API PR，再给设置窗加表格。

风险。

- `daylightShell.test.mjs` 会因为删除空列而失败。必须在 PR1 里改测试，不能删掉浅色和输入条顺序的断言。
- `test_desktop_surface.py` 会扫前端源码。PR1 和 PR3 跑它。
- 每一份 PR 都会触发 `.github/workflows/eval.yml` 的前端 `npm test` 和后端 pytest，以及 `desktop-windows-build.yml` 的 `tsc && vite build`。文档 PR 也会跑这些检查，因为它没有路径过滤。
- 设置窗如果再包一层自定义焦点陷阱，会和原生 `<dialog>` 抢 `Esc`。只用现有 `useAdminDialog`。
- 1000px 同时打开侧栏和抽屉时主列大约 412px。不要在 PR1 把抽屉断点改小。
- 旧计划 `docs/plans/windows-desktop-design.md` 仍写着保留空列。以本文为准。

## 本文件怎么算做完

- [ ] 本 PR 的 diff 只有 `docs/plans/frontend-ui-redesign.md`。
- [ ] 上文点名的现有文件在 `release` 上存在。新增文件要到对应实现 PR 才出现。
- [ ] 没有单元测试可跑，因为没有改产品代码。合入后的 CI 仍会跑仓库既有检查，那些检查不读取这份计划。
- [ ] 没有界面可点。视觉验收从 PR1 开始。
- [ ] 没有性能数字可填。空闲请求的基线在 PR1 动手前，对照当时的 `release` 现量。
