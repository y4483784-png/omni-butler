# 前端界面改版

本文只定计划，不改产品代码。对应 PR 只含本文。

颜色已经按 `docs/plans/windows-desktop-design.md` 落到 `frontend/src/styles/tokens.css`。界面仍是浅色原型。会话栏底部是几行会换行的文字链接，设置是五个窄弹窗，确认卡和右侧抽屉没有统一骨架。本计划把工作区收成 DS-Bot 那种明亮布局。图标复用 DS-Bot 的通用线框 SVG。品牌标记另画，不使用 DS-Bot 的鲸鱼。

网页和 Electron 桌面继续共用 `frontend/src/`。不拆两套 CSS，不引入 Tailwind，不引入网页字体。

基线是 `release` 的 `567c8bf`。图标和对照图以 DS-Bot 提交 `9f5c1ee38f2e6da145afeed8e3559384089d22b6` 为准，路径是该提交的 `ds-bot/src/client/icons.js` 和 `docs/images/team.zh.png`。

## 落地顺序

三个实现 PR 按顺序合。后一个从前一个的分支继续，因为它们都改 `frontend/src/styles.css`。

| PR | 内容 | 从哪切 | 等谁 |
|---|---|---|---|
| 本文 | 只加本文件 | `release` | 无 |
| PR-UI-1 | 阶段一。按钮、图标、去掉空列、会话栏、顶栏、空状态、输入条、消息操作 | `release` | 本文审过即可开工。不依赖本文进主干 |
| PR-UI-2 | 阶段二。设置中心、登录页、中文清理、确认框、Markdown 表格 | PR-UI-1 | PR-UI-1 |
| PR-UI-3 | 阶段三。确认卡和右侧抽屉 | PR-UI-2 | PR-UI-2 |

三个实现 PR 都要等操作者看过界面再合。单测绿不够。

## 已经核对过的现状

- `App.tsx` 从左到右挂 `BotRail`、`SessionSidebar`、主列。没有选中会话时只显示「从左侧选择或新建一个会话开始」。
- `BotRail.tsx` 是空的 `<nav className="bot-rail" data-bot-rail="reserved">`。`styles.css` 把它固定成 56px。`daylightShell.test.mjs` 锁了这列和 248px 会话栏。
- `windows-desktop-design.md` 当时要求留这列给以后的多机器人。本计划取消这列。`useStore.ts` 里的 `DEFAULT_BOT_ID = "default"` 留着，测试锁了它，它不是那条空列。
- 会话栏顶部是文字「Omni-Butler」和「新建对话」。底部是改密、设备、桌面设置、用户、审计、记忆、退出，再加上 Google 日历状态。窄宽时这些文字会折成三四行。记忆在顶栏和底部各有一次。
- 顶栏是左对齐标题，加上「列表」「强制知识库」「管理文档」「记忆」。没有产物按钮。产物只在消息里的「查看代码 / 查看图表 / 查看文档」打开。
- 输入条已经是左附件、中输入、右发送。占位符有三句，随知识库开关变化。发送钮是实心 `#4462F6`。`daylightShell.test.mjs` 锁了附件钮、文本框、发送钮的顺序，以及 `beginSend` / `setComposerText` 等调用。
- 助手消息底部始终显示「复制 / 重新生成 / 赞 / 踩」，上面有一条分割线。
- 按钮类至少有 `btn-primary`、`btn-danger`、`auth-submit`、`admin-cancel`、`ghost-btn`、`new-btn`、`sidebar-link`、`del-btn`、`send-btn`、`attach-btn`、`msg-action-btn`。`desktopPanels.test.mjs` 锁了 `.btn-primary` 为 `#4462F6`、白字、圆角 `999px`，`.btn-danger` 为 `#D11A2E`、白字。
- 五个弹窗都是 `dialog.admin-card`，默认宽 `min(420px, 92vw)`，审计宽 `min(720px, 94vw)`。关闭靠底部「关闭」、点遮罩和 Esc。`useAdminDialog.ts` 负责 `showModal`。
- `DesktopSettingsPanel.tsx` 有英文标签 `LLM Base URL`、`API Key`。保存钮是通栏蓝条。只在 `isDesktopShell()` 为真时挂上。`desktopPanels.test.mjs` 要求 `SessionSidebar.tsx` 里「桌面设置」和 `<DesktopSettingsPanel` 都出现在 `isDesktopShell` 之后。
- `DevicesPanel.tsx` 的表格没有表头。撤销是 `sidebar-link`，一点就撤销，没有确认。本机状态条和「重新建立本机设备」只在桌面壳里出现。重建走 `recreateLocalDevice()`，渲染进程不得出现 `/api/desktop/devices/local/recreate`。
- `UserAdminPanel.tsx` 只有创建表单。`backend/app/api/auth.py` 只有 `POST /api/auth/users`。没有用户列表接口，前端也没有 `listUsers`。
- `AuditPanel.tsx` 副标题是「谁在何时调用了搜索 / 沙箱 / 日程。容器重建后仍保留在数据库。」结果列直接显示 `decision`。
- `LoginPage.tsx` 没有品牌标记。错误是一行红字。
- `AcknowledgeCard.tsx` 按钮文案是 `Acknowledge and allow one new attempt` / `Acknowledged`，失败兜底是 `Could not acknowledge the unresolved call`。按钮没有 class。
- `ArtifactsPanel.tsx` 徽章是 `Artifact`，`aria-label` 是「Artifact 面板」。`Markdown.tsx` 的代码块按钮是「在 Artifact 打开」。
- `remark-gfm` 已经接上。`styles.css` 没有聊天气泡里的 `table` 样式。审计表用的是 `.audit-table`。
- `window.confirm` / `window.alert` 只有这些调用。`SessionSidebar.tsx` 79、85、92、109、124 行。`MemoryPanel.tsx` 98 行。`KnowledgeBasePanel.tsx` 95 行。
- 桌面确认卡的 `data-status` 只写在 `ChatWindow.tsx` 的 `[data-mode="desktop"]` 上，值是 `phase ?? "draft"`。`desktop/preload.js` 只在 `""`、`draft`、`pending` 时注入「确认」，离开该状态就删掉按钮。这是 PR 147 的行为。
- 消息表有 `created_at`，`serialize_message` 没有把它返回给前端。`ChatMsg` 也没有这个字段。
- 断点是 `979px` 和 `759px`，不是 1000 或 860。`979px` 隐藏右侧抽屉。`759px` 才允许收起会话栏。Electron 最小窗宽是 860（`desktop/main.js` 的 `minWidth`）。1000px 时抽屉仍在。860px 时抽屉被 979px 规则藏起，会话栏还在。
- DS-Bot `ds-bot/src/client/icons.js`（Apache-2.0，仓库 `https://github.com/Fei2411/DS-Bot`）是 20×20 viewBox 的线框图标。截图里的左栏、居中胶囊标题、底部胶囊输入条、左侧导航设置窗是布局参照。鲸鱼、FishLogo、多机器人、群聊、Harness、插件角标都不要。

## 设计决定

1. 删掉空的左列。不改成假头像，也不留 56px 空白。多机器人以后再做导航，不在这次用空列占位。
2. 按钮收成三档。`btn-primary` 保持测试锁住的蓝底白字胶囊。`btn-secondary` 是白底、`1px` 的 `--ob-line-2`、圆角 `--ob-r-input`。`btn-icon` 是 32×32 圆钮，只有图标和 `aria-label`。`btn-danger` 保留这个类名，因为测试锁了它的红底白字。它只用于已经是破坏性主按钮的「确认删除」，不另起第四套尺寸。
3. 设置收成一个 `dialog`。左导航，右内容。五个面板不再各开一个 `dialog`。桌面专属的三段在网页上不出现。
4. 用户页只保留创建。不编造列表。列表要等后端有 `GET` 再做，不放进这三个 PR。
5. 会话搜索只过滤已经拿到的 `sessions[].title`。不新增接口。
6. 时间分隔依赖消息的 `created_at`。阶段一把这个字段加进现有序列化。不加别的消息字段。
7. Google、Gmail、Drive、Meet 这些产品名保持现有中文句子。测试锁了「来自 Meet」「授权读取 Drive」等。不把它们改成意译。

## PR-UI-1 阶段一

### 依赖

- [ ] `release` 上的 `tokens.css`、`daylightShell.test.mjs`、`desktopPanels.test.mjs` 仍是现在这样。

### 改哪些文件

- [ ] `frontend/src/components/icons.tsx`（新）
- [ ] `NOTICE`（新，仓库根）
- [ ] `THIRD_PARTY_LICENSES/ds-bot-APACHE-2.0.txt`（新，Apache-2.0 许可证全文）
- [ ] `frontend/src/styles.css`
- [ ] `frontend/src/styles/tokens.css`（只补按钮尺寸变量。不改已有色值）
- [ ] 删除 `frontend/src/components/BotRail.tsx`
- [ ] `frontend/src/App.tsx`
- [ ] `frontend/src/components/SessionSidebar.tsx`
- [ ] `frontend/src/components/ChatWindow.tsx`
- [ ] `frontend/src/components/MessageActions.tsx`
- [ ] `frontend/src/components/ArtifactsPanel.tsx`。只为没有产物时能打开抽屉。阶段三再统一抽屉头
- [ ] `frontend/src/store/useStore.ts`。增加「打开空产物抽屉」的动作。现有 `openArtifact` 必须传入一份产物，不能表示空抽屉。打开记忆、知识库、产物中的一个时，其余两个关掉
- [ ] `frontend/src/api/client.ts` 的 `ChatMsg`
- [ ] `backend/app/services/message_format.py`
- [ ] `backend/tests/test_talk.py`。这个文件已经 import `serialize_message`。加一条断言，`created_at` 带时区偏移
- [ ] `frontend/tests/daylightShell.test.mjs`
- [ ] `docs/plans/windows-desktop-design.md` 里「保留 56px 空列」的那几段，改成指向本文，避免两份规范相反

不改 `desktop/preload.js`。不改确认卡组件。阶段一的删除会话仍用现有 `window.confirm`。确认框换成应用内弹层是阶段二。

### 按钮

阶段一新增 `btn-secondary` 和 `btn-icon`。会话栏、顶栏、消息操作用新类。`auth-submit`、`admin-cancel`、`ghost-btn`、`new-btn`、`sidebar-link`、`del-btn` 的规则都先留着。阶段二只删已经没有调用点的 `auth-submit`、`admin-cancel`、`sidebar-link`。`ghost-btn`、`new-btn`、`del-btn` 留到阶段三，因为日程卡、跟进卡、会议简报、记忆、知识库、产物和 `ChartArtifact.tsx` 还在用。阶段三迁完这些文件之后，用 `rg` 确认没有 `className` 再引用它们，然后删规则。

| 档 | 类 | 用于 |
|---|---|---|
| 主按钮 | `btn-primary` | 发送以外的主动作。登录、创建、保存、确认创建。圆角保持 `999px`，底色 `#4462F6`，字 `#FFFFFF` |
| 主按钮危险 | `btn-danger` | 只保留给日程卡的「确认删除」。底色保持 `#D11A2E` |
| 次按钮 | `btn-secondary` | 取消、关闭文字钮、卡片上的次动作 |
| 图标钮 | `btn-icon` | 新建对话、搜索、顶栏、关闭、消息操作。32×32，`border-radius: 50%`，`aria-label` 必填 |

附件钮的 `className` 必须仍是单独的 `"attach-btn"`。`daylightShell.test.mjs` 用 `indexOf('className="attach-btn"')` 锁死这串字符。不要写成 `btn-icon`，也不要写成 `attach-btn btn-icon`。外观改在 `.attach-btn` 上，做成 32×32 圆钮。

发送钮继续用 `send-btn`，不要改成 `btn-icon`。外观与主按钮一致，尺寸 32×32 圆。停止态继续用 `send-btn is-stop`，深色方标，不改 `stopChatStream` 的调用。

`desktop-command` 的背景必须仍算出 `#F7F7F7`。`dialog.admin-card` 的圆角必须仍是 `16px`。这是 `desktopPanels.test.mjs` 的计算样式断言。

高亮主题里的十六进制留着。那是代码着色，不是界面控件。

### 图标和归属

从 DS-Bot 提交 `9f5c1ee38f2e6da145afeed8e3559384089d22b6` 的 `ds-bot/src/client/icons.js` 移植下面这些通用图标到 `frontend/src/components/icons.tsx`。改成 JSX。`viewBox` 保持 `0 0 20 20`。路径不改。线宽保持原文件。`PlusIcon`、`ArrowUpIcon` 是 1.6 和 1.8，`lineIcon` 一组是 1.5，圆头。

要的图标是 `PlusIcon`、`SearchIcon`、`CloseIcon`、`ChevronDownIcon`、`TrashIcon`、`PencilIcon`、`CopyIcon`、`ThumbUpIcon`、`ThumbDownIcon`、`RefreshIcon`、`GearIcon`、`PersonIcon`、`SignOutIcon`、`CalendarIcon`、`MemoryIcon`、`FileIcon`、`ImageIcon`、`CodeIcon`、`LockIcon`、`CheckIcon`、`ArrowUpIcon`、`StopIcon`、`SidebarIcon`、`InfoIcon`、`WarnIcon`、`DownloadIcon`、`SlidersIcon`。

不移植其余图标。不移植 DS-Bot 仓库里的鲸鱼、`FishLogo`、`docs/images/logo.svg`、角色剪影。这些文件不在 Omni-Butler 仓库里。

`icons.tsx` 文件头写明改过。原文：

```
Ported from DS Bot ds-bot/src/client/icons.js
Copyright 2026 Fei2411 and the DS Bot contributors
Licensed under the Apache License, Version 2.0
Changed from React createElement to JSX. Paths unchanged.
BrandMark below is original and is not from DS Bot.
```

仓库根新增 `NOTICE`，只放和这批图标有关的归属，不复制 DS-Bot NOTICE 里无关的第三方段落。

```
The linear icons in frontend/src/components/icons.tsx
are derived from DS Bot (https://github.com/Fei2411/DS-Bot).

DS Bot
Copyright 2026 Fei2411 and the DS Bot contributors

This product is licensed under the Apache License, Version 2.0.
The license text is in THIRD_PARTY_LICENSES/ds-bot-APACHE-2.0.txt.
```

`THIRD_PARTY_LICENSES/ds-bot-APACHE-2.0.txt` 放 Apache-2.0 全文。这满足许可证第 4 条。给接收者一份许可证。改过的文件带修改说明。带上与所取部分有关的 NOTICE。不把整个 Omni-Butler 改成 Apache-2.0。许可证第 6 条不授予 DS Bot 的商品名，归属里写出「DS Bot」即可。

`BrandMark` 写在同一文件，路径自己画。28×28 圆角方块，填充 `--ob-accent`。里面是白色的圆头加一条短的水平领结，两段路径，不使用动物轮廓，不加星星。装饰性，`aria-hidden`。旁边的字仍是 `Omni-Butler`。

删掉 `ChatWindow.tsx` 底部私有的 `AttachIcon`、`SendIcon`、`StopIcon`，改从 `icons.tsx` 引入。附件钮的 DOM 顺序不改。仍是隐藏的 file input，然后 `attach-btn`，然后 `textarea`，然后 `send-btn`。

裸的 `×` 在阶段一换掉的范围是会话删除、输入条图片移除、顶栏还不碰的面板可以留到阶段二、三。阶段一至少换掉会话行和输入条上的 `×`。

### 去掉空列

- [ ] `App.tsx` 不再渲染 `<BotRail />`，不再 import 它。
- [ ] 删除 `BotRail.tsx` 和 `.bot-rail` 规则。
- [ ] `daylightShell.test.mjs` 去掉所有读 `BotRail.tsx` 的代码。文件顶部现在有 `const rail = read("../src/components/BotRail.tsx")`。删掉组件后，这一行会让整个测试文件在加载时失败。
- [ ] 同一测试里删掉「the bot rail is an empty reserved column」整段。56px 那段只去掉对 `.bot-rail` 的宽度和 `#F3F3F3` 断言，会话栏 248px 和 `#F7F7F7` 留着。删掉 `assert.match(app, /<BotRail/)`。tokens 测试里删掉 `\.bot-rail` 的宽度断言。`assert.match(app, /app-shell/)` 若类名删了，也一起删。保留 `DEFAULT_BOT_ID`、知识库门控、`data-mode="desktop"`、输入条顺序、禁止 `backdrop-filter` 和 `transition: all`。
- [ ] `App.tsx` 去掉没有样式的 `app-shell`、`with-artifact` 类。`with-kb` 若仍控制抽屉显示就留着。

### 会话栏

`SessionSidebar.tsx` 顶部一行。左是 `BrandMark` 加「Omni-Butler」。右是搜索图标钮和新建图标钮。`aria-label` 分别是「搜索会话」「新建对话」。

点搜索展开一个输入框，过滤当前 `sessions` 的 `title`，不区分大小写。清空或 Esc 恢复完整列表。分组仍走 `groupSessions`。没有匹配时显示「没有匹配的会话」。不请求新接口。

会话行保持双击改名。悬停或键盘焦点时才显示重命名、删除图标。删除仍调用现有 `onDelete`，阶段一不改确认文案。当前行用现有 `active` 背景。标题后那个闪烁的间隔号留着，它表示生成中。

底部改成两截。

1. 用户行。圆形首字，加上 `user.name || user.username`，单行省略。点它打开弹出菜单，点外面或 Esc 关闭。菜单项按这个顺序，没有的就不渲染。
   - 桌面设置。仅 `isDesktopShell()`。
   - 设备。
   - 用户。仅 `user.is_admin`。
   - 审计。仅 `user.is_admin`。
   - 修改密码。
   - 退出。
2. 日历状态一行。未连接时灰点加「连接 Google 日历」。已连接时绿点、邮箱省略、一个「断开」。缺 Gmail 或 Drive 授权时，沿用现在的三句里的一句，不新写文案。`calendarNotice` 仍在这行下面。

记忆从底部拿掉。有会话时，顶栏打开记忆、知识库和产物。`App.tsx` 在 `activeId` 为空时不挂 `ChatWindow`，空状态没有顶栏。空状态右侧放同样三个图标钮，否则刚登录或删掉当前会话后打不开这三块。三个抽屉同时只开一个。打开其中一个时，其余两个关掉。`useStore.ts` 现在只让记忆和知识库互相关掉，产物不参与。阶段一补上。底部不再放「改密」「设备」这些文字链，所以 248px 宽不会再折成三四行。

`desktopPanels.test.mjs` 仍要求本文件里「桌面设置」出现在某次 `isDesktopShell` 之后，并且 `<DesktopSettingsPanel` 也如此。阶段一继续在本文件里按这个条件挂现有面板。阶段二改测试，不在这里留一个假的 `<DesktopSettingsPanel`。

### 顶栏、空状态、输入条、消息操作

顶栏改成中间一个圆角胶囊，里面是当前会话标题，单行省略。右侧是图标钮。

- 侧栏。`aria-label`「会话列表」。只在现有 `759px` 断点下显示，替换文字「列表」。
- 记忆。`MemoryIcon`，`aria-label`「记忆」。
- 知识库。仅 `kbEnabled`。`FileIcon`，`aria-label`「知识库」。
- 产物。`CodeIcon`，`aria-label`「产物」。`useStore` 增加一个不需要产物对象就能把 `artifactOpen` 设为真的动作。`ArtifactsPanel` 在打开且没有产物时不再 `return null`，而是显示「还没有产物」。有产物时仍走现有预览。
- 「强制知识库」留在顶栏，收成一个开关，`aria-label` 仍是「强制知识库」。不删这个行为。`daylightShell.test.mjs` 里对「管理文档」「强制知识库」字符串位置的断言改到新标记上，同一 PR 里改测试。

空状态替换 `App.tsx` 里那一行灰字。居中 `BrandMark`，一句「今天要我帮你做什么？」，三个可点的句子。

- 看看我接下来 7 天的日程
- 帮我起草一封跟进邮件
- 记住：我希望回答先给结论

点一句就 `createSession`，然后和会话栏的新建一样调用 `listSessions` 写回 `sessions`，再 `setActive`，再 `startChatStream` 把这句发出去。`ChatWindow` 的标题来自 `sessions` 里的那一行。不刷新列表的话，胶囊标题是空的，侧栏也没有这一行。失败在阶段一用 `window.alert`，文案仍是「新建会话失败」。这句写在 `App.tsx`。阶段二改 `App.tsx`，把它换成 Toast。阶段二的文件清单因此包含 `App.tsx`。

输入条保持胶囊。占位符统一为「给 Omni-Butler 发消息」。知识库是否强制看顶栏开关，不再换三句占位符。左圆 `+` 仍是图片附件，`aria-label`「添加图片」。右发送仍是实心蓝圆钮，图标用 `ArrowUpIcon`。空内容时仍禁用。`maxLength` 仍是 10000。Enter 发送、Shift+Enter 换行不改。

助手操作收进 `MessageActions.tsx`。默认透明，悬停 `.row.assistant` 或焦点进入时显示。已赞或已踩的那一个保持可见。四个 `btn-icon`，`aria-label` 为「复制」「重新生成」「赞」「踩」。复制成功两秒内 `aria-label` 改为「已复制」。去掉那条永远在的分割线。流式输出中仍不渲染这排，和现在一样。

时间分隔写在 `ChatWindow.tsx` 的消息列表里。相邻两条 `created_at` 的本地日期不同时，插入一行居中的「M月D日」。`serialize_message` 增加 `created_at`，用带时区的 ISO 字符串。`Message.created_at` 是不带时区的 `DateTime`。SQLite 读回来的值 `tzinfo` 是空的，直接 `isoformat()` 会得到没有偏移的字符串。序列化时若没有时区，按 UTC 补上再输出。阶段一加一条后端测试，断言返回值带偏移。`ChatMsg` 增加可选 `created_at?: string`。没有这个字段的消息不插分隔，也不用客户端猜。正在发送、尚未写库的那条可以没有分隔，hydrate 之后再出现。不改消息正文、卡片或反馈字段。

### 阶段一完成后能看到

- [ ] 最左不再有 56px 灰条。会话栏仍是 248px、`#F7F7F7`。
- [ ] 顶部是标记、名字、搜索、圆形新建。底部是头像加名字，日历单独一行。
- [ ] 1000px 和 860px 窗宽下，底部不再是三四行文字链。
- [ ] 未选会话时能看见标记、问候和三个句子。点一句会新建会话并发出这句。
- [ ] 顶栏标题在中间胶囊里。右侧是记忆、知识库、产物图标。
- [ ] 输入条占位符是「给 Omni-Butler 发消息」。发送仍是蓝圆钮。
- [ ] 助手气泡上，操作图标在悬停时出现。
- [ ] 跨日的历史消息之间有日期行。同一天没有。

### 阶段一验收

单测：

- [ ] `cd frontend && npm test` 全绿。`daylightShell.test.mjs` 已按删列和新顶栏改过，其余前端测试不改断言。
- [ ] `cd frontend && npm run build` 通过。
- [ ] `cd backend && .venv/bin/python -m pytest tests/test_talk.py tests/test_call_owner.py tests/test_calendar_create_receipt.py` 通过。这些文件 import 了 `serialize_message`。新增的 `created_at` 偏移断言也要绿。

现场。Electron 窗口和网页各做一遍。对照 DS-Bot 仓库 `docs/images/team.zh.png`（`https://github.com/Fei2411/DS-Bot`）看布局，不要求像素相同。那张图不在本仓库。

- [ ] 登录后主界面没有空的左列。
- [ ] 空状态三个句子都能发出去。
- [ ] 搜索能滤出会话，Esc 恢复。
- [ ] 新建、改名、删除仍可用。删除确认框可以仍是浏览器的，阶段二再换。
- [ ] 顶栏记忆能打开记忆抽屉。没有选中会话时，空状态上的记忆钮也能打开。打开产物时，记忆和知识库关掉。知识库在 `kb_enabled` 为假时不出现。
- [ ] 发送、停止、贴图的顺序和禁用态与改前一致。
- [ ] 1000×820 和 860×580 各看一次。会话栏仍在。底部用户行不换行撑破。860 时从顶栏打开记忆、知识库或产物，抽屉盖在主列右侧，可以关闭，不把整页改成上下堆叠。

窄宽。现在 `@media (max-width: 979px)` 把 `.artifacts` 和 `.kb-panel` 设成 `display: none`。`daylightShell.test.mjs` 锁了这段里的 `display: none`，并禁止这段出现 `flex-direction: column`。阶段一改成固定定位的覆盖层，同一 PR 删掉测试里的 `display: none` 断言。保留「这段不得把壳层改成纵向排列」。覆盖层宽度 `min(340px, 100vw)`，不参与主列的 flex 分宽。同一时刻只显示一个覆盖层。点遮罩或关闭钮收起。

性能。指标是生产包不新增字体家族。`frontend/src/main.tsx` 已经引入 `katex/dist/katex.min.css`，构建会放出几十个 `KaTeX_*` 的 woff、woff2 和 ttf。探针是 `cd frontend && npm run build` 后列出 `frontend/dist` 里的字体文件。基线是这些文件名都以 `KaTeX_` 开头。出现任何一个不是 `KaTeX_` 的字体文件即失败。不要把「字体文件数为 0」当成通过。

## PR-UI-2 阶段二

### 依赖

- [ ] PR-UI-1 已合。`btn-primary`、`btn-secondary`、`btn-icon` 和 `icons.tsx` 已在。

### 改哪些文件

- [ ] 新 `frontend/src/components/SettingsCenter.tsx`
- [ ] 新 `frontend/src/components/ConfirmDialog.tsx`
- [ ] 新 `frontend/src/components/Toast.tsx`，或同等的一条顶部提示，不要两套
- [ ] `DesktopSettingsPanel.tsx`、`DevicesPanel.tsx`、`UserAdminPanel.tsx`、`AuditPanel.tsx`、`ChangePasswordPanel.tsx` 去掉各自的 `<dialog>`，改成设置页里的一块内容
- [ ] `SessionSidebar.tsx` 改为只挂一个设置窗，并用初始页签打开
- [ ] `App.tsx`。阶段一在空状态里加的 `window.alert` 改成 Toast，并把 Toast 挂在这里
- [ ] `LoginPage.tsx`
- [ ] `AcknowledgeCard.tsx`
- [ ] `frontend/src/api/client.ts` 的 `acknowledgeUnknown`。失败兜底句和卡片上的兜底句是同一句英文，只改卡片的话，空响应仍会显示英文
- [ ] `ArtifactsPanel.tsx` 的徽章和 `aria-label`。若阶段三才统一抽屉头，这里至少先把英文徽章换成中文
- [ ] `Markdown.tsx` 的「在 Artifact 打开」
- [ ] `MemoryPanel.tsx`、`KnowledgeBasePanel.tsx` 的 `window.confirm`
- [ ] `styles.css` 的设置窗、表格、登录错误、气泡内表格
- [ ] `frontend/tests/desktopPanels.test.mjs` 改挂载断言。不改「重新建立本机设备」和 `recreateLocalDevice` 的断言

### 设置中心

一个 `dialog.admin-card.settings-center`。`useAdminDialog` 仍管打开、点遮罩和 Esc。宽度 `min(960px, calc(100vw - 48px))`，高度 `min(640px, calc(100vh - 48px))`，左导航 200px，右内容滚动。圆角仍是 `.admin-card` 的 16px，这样现有测试不用放宽。右上角 `CloseIcon`，`aria-label`「关闭」。底部不再放通栏「关闭」。

网页上不渲染桌面三段。判断用现有 `isDesktopShell()`，不用新的能力位。

| 页签 | 谁看见 | 内容 | 来自 |
|---|---|---|---|
| 通用 | 仅桌面 | 「开机自动启动」「系统通知」两个开关。下面保留「本机设备状态」、`打开设备`、`打开日志目录`。文案不改 | `DesktopSettingsPanel.tsx` |
| 模型 | 仅桌面 | 「模型地址」替代 `LLM Base URL`。「密钥」替代 `API Key`。密钥下加一句「保存在本机」。保存是右对齐的 `btn-primary`，文案仍是「保存」/「保存中…」。去掉 `desktop-llm-save` 的 `width: 100%` | 同文件 |
| 更新 | 仅桌面 | 「当前版本」、现有更新句子、「检查更新」「立即重启并更新」。不改 IPC | 同文件 |
| 设备 | 所有登录用户 | 见下 | `DevicesPanel.tsx` |
| 用户 | 仅管理员 | 现有创建表单。没有列表 | `UserAdminPanel.tsx` |
| 审计 | 仅管理员 | 见下 | `AuditPanel.tsx` |
| 安全 | 所有登录用户 | 现有改密表单。主按钮右对齐「保存」 | `ChangePasswordPanel.tsx` |

弹出菜单点哪项，设置窗就打开到那一页。从「通用」里的「打开设备」切到「设备」页，不关窗再开另一个窗。

设备页。桌面壳里保留状态卡。绿点对应 `active`，红点对应 `revoked`，灰点对应 `not_enrolled`。句子保持「本机工具已就绪」「本机设备已撤销，本地工具已停用」「本机设备尚未建立」。非活跃时主按钮仍是「重新建立本机设备」，仍调用 `recreateLocalDevice()`。网页不显示这张卡，也不调用 `getLocalDeviceStatus`。表格加表头「名称」「建立时间」「操作」。撤销改成 `btn-secondary is-danger`，先走确认框，确认文案「确定撤销这台设备？撤销后这台设备不能再调用本机工具。」现在是一点就撤销。

用户页。字段仍是用户名、初始密码、显示名称。成功句仍是「已创建用户「…」」。不画空列表，不请求不存在的 `GET /api/auth/users`。

审计页。删掉「容器重建后仍保留在数据库」。副标题改为「搜索、沙箱和日程的调用记录。」表头保持时间、用户、工具、结果、请求号。偶数行浅底。`decision` 为 `allow` 显示「允许」，`deny` 显示「拒绝」，`error` 显示「出错」，其他值原样显示，避免把新状态藏掉。`user_id` 仍是数字，因为没有用户列表接口。

`desktopPanels.test.mjs` 改为断言 `SettingsCenter` 的桌面页签和 `<DesktopSettingsPanel` 的内容组件仍被 `isDesktopShell()` 包住。字符串「桌面设置」「开机自动启动」「本机设备已撤销，本地工具已停用」「重新建立本机设备」都还在。`client.ts` 仍不得出现 `enrollDevice` 和 `/api/desktop/devices/local/recreate`。

### 登录页

`LoginPage.tsx` 在标题上增加 `BrandMark`。卡片继续居中，使用现有阴影层级，不加大面积蓝底。错误从一行红字改成 `--ob-danger-bg` 底、`--ob-danger` 字的横幅。句子仍来自接口，例如「用户名或密码错误」。

### 中文和反馈

`AcknowledgeCard.tsx`：

| 现在 | 改成 |
|---|---|
| `Acknowledge and allow one new attempt` | 确认并允许再试一次 |
| `Acknowledged` | 已确认 |
| `Could not acknowledge the unresolved call` | 没能确认这次未完成的调用。`AcknowledgeCard.tsx` 和 `client.ts` 的 `acknowledgeUnknown` 各有一处 |

按钮使用 `btn-primary`。`data-mode="acknowledge"` 和 `data-call-id` 不改。

`ArtifactsPanel` 徽章改为「产物」。类型用现有 `kind`。`code` 显示「代码」，`image` 显示「图表」，`document` 显示「文档」。`aria-label` 改为「产物」。`Markdown.tsx` 的按钮改为「在产物中打开」。不改 `backend/app/agents/workflow.py` 里给模型的「Artifact」句子。那不是界面。

确认框 `ConfirmDialog` 替换全部 `window.confirm`。文案保持现有三句，另加设备撤销那句。

- 确定删除该会话吗？删除后内容将无法恢复。
- 确定删除这条记忆？删除后新会话将不再使用它。
- 确定删除该文档及其分块？

取消是 `btn-secondary`。确认删除是 `btn-danger`。

`window.alert` 改成同一条 Toast。失败句不改。「新建会话失败」「删除失败」「重命名失败」「断开失败」，以及面板里已经写在状态里的错误可以继续留在面板内。Toast 只替换原来会弹出浏览器对话框的那些。

### 气泡里的表格

只给 `.bubble table` 加样式，不改 `.audit-table`。`remark-gfm` 已经会输出 `table`。样式是满宽、`border-collapse`、单元格底边 `--ob-line`、表头字色 `--ob-ink-2`、偶数行浅底。代码块样式不动。

### 阶段二完成后能看到

- [ ] 侧栏菜单打开的是同一个大设置窗，不是五个窄窗。
- [ ] 网页上看不见通用、模型、更新。桌面上看见，而且模型地址和密钥是中文标签。保存钮在右边，不是通栏。
- [ ] 设备表有表头。撤销要再确认一次。
- [ ] 用户页仍只能创建。
- [ ] 审计副标题不再提容器和数据库。
- [ ] 登录页有标记。错误是浅红横幅。
- [ ] 确认卡按钮是中文。产物徽章是「产物」。
- [ ] 删除会话、记忆、文档不再调用 `window.confirm`。源码里不再有 `window.alert` 和 `window.confirm`。
- [ ] 一条含 Markdown 表格的回复能看出表头和行。

### 阶段二验收

单测：

- [ ] `cd frontend && npm test` 全绿。
- [ ] `cd frontend && npm run build` 通过。
- [ ] `rg -n "window\\.(confirm|alert)" frontend/src` 无匹配。

现场。Electron 和网页。

- [ ] 登录错误横幅。正确密码能进主界面。
- [ ] 每个看得到的设置页签都能打开、Esc 关闭。关闭后焦点回到会话栏底部的用户行。菜单项在打开设置窗时会卸掉，不能把焦点还到已经不在的菜单按钮上。`useAdminDialog.ts` 可以不动，焦点由设置窗在关闭时交回用户行。
- [ ] 网页没有桌面三段。桌面有，保存密钥后对话仍可用。
- [ ] 撤销设备会先问。取消则列表不变。
- [ ] 管理员能创建用户。非管理员看不到用户和审计。
- [ ] 1000px 与 860px 下设置窗不溢出窗口。860 时左导航仍可点。
- [ ] 聊天气泡里贴一张 Markdown 表，表头和单元格对齐。

性能。字体探针同阶段一。只失败于非 `KaTeX_` 的新字体文件。设置窗不得新增对 `/api/auth/users` 的 GET。探针是桌面或网页打开用户页时，网络面板里没有该方法。出现即失败。

## PR-UI-3 阶段三

### 依赖

- [ ] PR-UI-2 已合。`btn-primary`、`btn-secondary`、`btn-danger`、`btn-icon`、`icons.tsx` 已在。

### 改哪些文件

- [ ] 新的展示组件，例如 `frontend/src/components/CardHeading.tsx`。只负责图标、标题、状态胶囊。不持有提交逻辑
- [ ] `ScheduleCard.tsx`、`FollowupCard.tsx`、`MeetingBriefCard.tsx`、`MailSendCard.tsx`、`ErrandCard.tsx`、`UpcomingEvents.tsx`、`AcknowledgeCard.tsx`
- [ ] `ChatWindow.tsx` 里桌面确认卡的头部。`data-*` 留在最外层节点
- [ ] `MemoryPanel.tsx`、`KnowledgeBasePanel.tsx`、`ArtifactsPanel.tsx`、`ChartArtifact.tsx`
- [ ] `styles.css`
- [ ] 迁完后删除已经没有 `className` 引用的 `ghost-btn`、`new-btn`、`del-btn`
- [ ] 若类名或锁住的句子被挪走，同一 PR 改对应的 `frontend/tests/*.test.mjs`

### 确认卡

所有卡的外层继续是 `schedule-card confirm-card`。头部统一成图标、标题、一枚状态胶囊。主按钮在右，次按钮在左，用 `btn-secondary` 或文字型 `btn-secondary`。不改每张卡自己的提交函数。

状态颜色用现有语义色。待确认用 `--ob-warn`。已完成用 `--ob-success`。失败、过期、未知用 `--ob-danger`。只读信息用 `--ob-ink-2`。

| 组件 | 头部 | 主按钮 | 必须留住的句子和结构 |
|---|---|---|---|
| `ScheduleCard.tsx` | 日程图标加标题加现有状态句 | `确认创建` / `确认修改` 用 `btn-primary`。`确认删除` 用 `btn-danger` | `待确认删除`、`结果未知，未再次写入`、`确认删除`、`先不删`、`会前准备`、`会后跟进`、`schedule-form`、`schedule-meta`、`schedule-meet`、`时长`。列表模式不出现「确认」「参与人」 |
| `FollowupCard.tsx` | 有标题时才加头。粘贴、授权、找不到这些状态保持现在的整段说明 | `确认加到日历` | `来自 Meet`、`来自日程附件`、`授权读取 Drive`、`复制邮件`、`用邮件应用打开`，以及测试锁住的四段说明 |
| `MeetingBriefCard.tsx` | 「这场会」 | 无确认钮 | 源码不得出现「确认」。`briefingCard.test.mjs` 有这条 |
| `MailSendCard.tsx` | 主题加状态 | `确认发送`。`phase === "confirmed"` 时不渲染该钮 | `已发送`、`结果未知，未再次发送。` |
| `ErrandCard.tsx` | 商家名。确认后显示「已确认」，并继续隐藏按钮 | `确认下单` | `commitErrand` 仍在按钮之前。不渲染密码、卡号 |
| `UpcomingEvents.tsx` | 「近日日程」 | 无 | 无阴影、圆角 12px。测试锁了 `.upcoming-events` |
| `AcknowledgeCard.tsx` | 阶段二的中文按钮放进这个头部 | `确认并允许再试一次` | `data-mode="acknowledge"` |
| 桌面卡，`ChatWindow.tsx` | 现有 `desktopActionTitle` | React 不渲染确认钮 | 见下节 |

桌面卡的外层节点必须继续带这些属性。`data-mode="desktop"`、`data-confirm-token`、`data-action`、`data-fingerprint`、`data-summary`、`data-local-target`、`data-local-args`、可选的 `data-device-id`、`data-status={phase ?? "draft"}`。不得把 `scheduleCard.content` 或 `scheduleCard.arguments` 写进 DOM。`preload.js` 继续查找 `[data-mode='desktop']` 并注入 `button[data-desktop-confirm]`，文案「确认」。样式可以改这个注入按钮，让它看起来像 `btn-primary`，但选择器不能改。

`data-status` 的守卫不改。没有这个属性、空字符串、`draft`、`pending` 显示确认。`confirmed`、`cancelled`、`expired`、`unknown`、`finished` 不显示。过期计算 `scheduleExpiry.ts` 今天不会改写桌面卡的 `phase`。这次也不改。一张过期但仍是 `draft` 的桌面卡，确认钮会还在。那是现有行为，不在视觉 PR 里顺手改。

卡片上的行内错误继续留在卡里，不改成 Toast。例如日程的 `schedule-note`、邮件的「发送失败」。

### 右侧抽屉

三个抽屉共用一个头。左图标加中文标题，右 `CloseIcon`，`aria-label`「关闭」。列表项用白底、`1px` 的 `--ob-line`、圆角 `--ob-r-card`。

`MemoryPanel.tsx`。标题「记忆」。说明收成一句「只保留以后还会用到的身份、习惯和实体。」添加表单默认收起。头上的 `btn-primary` 文案是「添加记忆」，点开后才看到类型、键名、内容和保存。类型标签仍是身份、偏好、实体。删除走阶段二的确认框。编辑和丢弃仍在卡片上，用图标钮，`aria-label` 写出现有动作。

`KnowledgeBasePanel.tsx`。标题「知识库」。上传区可点，也可把文件拖进去，仍调用 `uploadDocuments`。限制不变。单次最多 5 个，扩展名仍是 `.pdf,.docx,.xlsx,.csv,.txt,.md`。状态用现有中文。排队中、解析中、分块中、向量化中、完成、失败。完成用成功色，失败用危险色，进行中用警告色。重新解析和删除改成图标钮。删除走确认框。「优先」勾选留着。

`ArtifactsPanel.tsx`。标题「产物」，类型胶囊是代码、图表或文档。复制和关闭是图标钮。没有产物时显示「还没有产物」。图表导出和文档目录的行为不改。

### 阶段三完成后能看到

- [ ] 每张确认卡都是图标、标题、一枚状态，主按钮是蓝的，取消或次动作是次按钮。
- [ ] 桌面卡在确认之后没有第二颗「确认」。注入按钮在 `confirmed` 时消失。
- [ ] 记忆的添加表单默认不占一屏。
- [ ] 知识库可以把文件拖进上传区。
- [ ] 三个抽屉的头和关闭钮一致。

### 阶段三验收

单测：

- [ ] `cd frontend && npm test` 全绿。锁住的中文句子和 `data-*` 断言不放宽。
- [ ] `cd frontend && npm run build` 通过。
- [ ] `cd desktop && npm install && node --test tests/preloadConfirm.test.mjs` 通过。前端的 `npm test` 不包含这个文件。这台机器若没有 `desktop/node_modules`，要先安装。测试依赖 `happy-dom`。
- [ ] `cd backend && .venv/bin/python -m pytest tests/test_desktop_surface.py` 通过。

现场。Electron 和网页。准备一条带 Markdown 表格的回复、一张日程确认卡、一张邮件卡、记忆、知识库、产物。网页上桌面卡可以不出现，桌面壳里必须出现。

- [ ] 日程卡草稿能改字段并确认。确认后状态变成已有的「已安排」或对应句子，不能再提交。
- [ ] 删除日程仍要「确认删除」和「先不删」。
- [ ] 邮件卡确认后只显示「已发送」，没有第二个发送钮。
- [ ] 跟进卡的授权和粘贴说明没有被头图换掉。
- [ ] 会议简报上没有确认钮。
- [ ] 桌面卡在没有 `data-status`、空字符串、`draft`、`pending` 时有一颗「确认」。`confirmed`、`cancelled`、`expired`、`unknown`、`finished` 没有这颗钮。确认后按钮消失，卡片仍在。
- [ ] 记忆添加默认折叠。知识库拖入一个小 txt 能进入现有状态。产物徽章是中文。
- [ ] 1000px 与 860px 再看一遍主列。860 时抽屉仍是阶段一的覆盖层。打开后能关掉，输入条仍可点。不要把主列挤到宽度 0，也不要把壳层改成纵向排列。

性能。同阶段一的字体探针。打开三个抽屉只打现有列表接口。记忆仍是 `listMemories`，知识库仍是 `listDocuments`，产物不新增列表接口。多出来的列表请求即失败。

## 后端缺口

| 缺口 | 证据 | 这三个 PR 怎么处理 |
|---|---|---|
| 没有用户列表 | `auth.py` 只有 `POST /users`。`client.ts` 只有 `createUser` | 用户页只保留创建。不新增 `GET` |
| 消息时间没有下发 | `Message.created_at` 在 `models.py`。`serialize_message` 的返回字典没有它 | 阶段一只加这一个字段 |
| 桌面过期不改 `data-status` | `scheduleExpiry.ts` 不写桌面 `phase`。`preload.js` 仍把 `draft` 当待确认 | 不改。写在阶段三的风险里 |
| 渲染进程不能注册设备 | `desktopPanels.test.mjs` 禁止 `enrollDevice` 和 recreate 的 HTTP 路径 | 不在网页上加注册表单 |

## 不做

- 不改对话、日程、邮件、跟进的业务规则和已锁中文。
- 不把 `data-status` 挪到别的节点，不在 React 里再画一颗桌面「确认」。
- 不复制 DS-Bot 的鲸鱼、角色、群聊、插件角、用量图、Harness。
- 不把 Omni-Butler 整仓改成 Apache-2.0。
- 不加网页字体、暗色主题、毛玻璃、Tailwind。
- 不在这次做多机器人，也不留空列。
- 不改模型提示词里的 Artifact 字样。
- 不翻译测试锁住的 Google、Gmail、Drive、Meet 句子。

## 风险

- `daylightShell.test.mjs` 和 `desktopPanels.test.mjs` 按源码字符串断言。改挂载方式必须同一 PR 改测试，不能留一个不渲染的假标签去满足正则。
- `btn-primary` 和 `btn-danger` 的计算样式被测试锁死。三档按钮不能把主按钮改成方角或换蓝。
- 设置窗变宽之后，`.admin-card` 的圆角测试仍看 16px。用额外类改宽度，不要改这个圆角。
- 阶段一把 `979px` 的 `display: none` 改成覆盖层，并改 `daylightShell.test.mjs`。不要为了截图把断点改成别的宽度，也不要在这段媒体查询里把壳层设成 `flex-direction: column`。
- 阶段一若先改顶栏文案、却不改 `daylightShell.test.mjs`，`npm test` 会红。两个改动必须在同一个 PR。
