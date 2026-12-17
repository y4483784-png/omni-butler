---
version: alpha
name: Omni-Butler Daylight Workspace
description: Bright, calm, high-contrast desktop chat workspace design system inspired by DS-Bot (Apache-2.0) and tailored for Omni-Butler Windows Desktop Edition and Web.
colors:
  surface:
    canvas: "#FCFCFC"
    sidebar: "#F7F7F7"
    rail: "#F3F3F3"
    card: "#FFFFFF"
    assistant-bubble: "#EEEEEE"
    user-bubble: "#070707"
    hover: "rgba(119, 119, 119, 0.09)"
    active: "rgba(119, 119, 119, 0.17)"
    scrim: "rgba(20, 20, 20, 0.32)"
  ink:
    primary: "#141414"
    secondary: "#5E5E5E"
    muted: "#6E6E6E"
    on-user-bubble: "#FCFCFC"
    on-accent: "#FFFFFF"
  border:
    subtle: "rgba(20, 20, 20, 0.08)"
    strong: "rgba(20, 20, 20, 0.15)"
  accent:
    primary: "#4462F6"
    hover: "#3B59EC"
    soft: "rgba(68, 98, 246, 0.10)"
  semantic:
    success: "#0B7A4B"
    success-bg: "#EFFAF5"
    warn: "#8A5A00"
    warn-bg: "#FEF9EC"
    danger: "#D11A2E"
    danger-bg: "#FDF2F3"
  scrollbar:
    thumb: "#8E8E8E"
    track: "transparent"
typography:
  title-page:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Microsoft YaHei UI\", \"Helvetica Neue\", Helvetica, Arial, sans-serif"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 1.35
  title-card:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Microsoft YaHei UI\", \"Helvetica Neue\", Helvetica, Arial, sans-serif"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 1.35
  body-chat:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Microsoft YaHei UI\", \"Helvetica Neue\", Helvetica, Arial, sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.65
  body-ui:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Microsoft YaHei UI\", \"Helvetica Neue\", Helvetica, Arial, sans-serif"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 1.45
  label-compact:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Microsoft YaHei UI\", \"Helvetica Neue\", Helvetica, Arial, sans-serif"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 1.35
  code-mono:
    fontFamily: "ui-monospace, \"SF Mono\", \"Cascadia Code\", Consolas, \"Liberation Mono\", Menlo, monospace"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 1.55
rounded:
  tag: 4px
  control-sm: 6px
  input: 8px
  row: 10px
  card: 12px
  bubble: 12px
  bubble-joined: 4px
  modal: 16px
  composer-multi: 18px
  composer-single: 22px
  pill: 999px
  circle: 50%
spacing:
  2xs: 2px
  xs: 4px
  sm: 6px
  md: 8px
  base: 12px
  lg: 16px
  xl: 20px
  2xl: 24px
motion:
  hover-color:
    duration: 150ms
    delay: 0ms
    timingFunction: "cubic-bezier(0.22, 1, 0.36, 1)"
  panel-slide:
    duration: 200ms
    delay: 0ms
    timingFunction: "cubic-bezier(0.22, 1, 0.36, 1)"
  modal-enter:
    duration: 180ms
    delay: 0ms
    timingFunction: "cubic-bezier(0.22, 1, 0.36, 1)"
  press-tap:
    duration: 140ms
    delay: 0ms
    timingFunction: "cubic-bezier(0.22, 1, 0.36, 1)"
components:
  assistant-bubble:
    background: "{colors.surface.assistant-bubble}"
    color: "{colors.ink.primary}"
    borderRadius: "{rounded.bubble}"
    typography: "{typography.body-chat}"
  user-bubble:
    background: "{colors.surface.user-bubble}"
    color: "{colors.ink.on-user-bubble}"
    borderRadius: "{rounded.bubble}"
    typography: "{typography.body-chat}"
  composer-bar:
    background: "{colors.surface.card}"
    borderColor: "{colors.border.subtle}"
    borderRadius: "{rounded.composer-single}"
    typography: "{typography.body-chat}"
  send-button:
    background: "{colors.accent.primary}"
    color: "{colors.ink.on-accent}"
    borderRadius: "{rounded.pill}"
  confirm-card:
    background: "{colors.surface.card}"
    borderColor: "{colors.border.subtle}"
    borderRadius: "{rounded.card}"
    typography: "{typography.body-ui}"
---

# Omni-Butler 明亮桌面工作区设计规范 (`DESIGN.md`)

> 本规范严格遵循 [`google-labs-code/design.md`](https://github.com/google-labs-code/design.md) 规范格式、[`google-gemini/demolab/skills/gemini-frontend-design`](https://github.com/google-gemini/demolab/tree/main/skills/gemini-frontend-design) 工程化美学约束、[`GoogleChrome/modern-web-guidance`](https://github.com/GoogleChrome/modern-web-guidance) 现代 Web 平台实践，并以 [`Fei-Craft/DS-Bot`](https://github.com/Fei-Craft/DS-Bot)（Apache-2.0）的 DeepSeek 明亮浅色主题为视觉参考基准，服务于 Omni-Butler Windows 桌面版（Electron 33）与保留的网页版。

## Overview

Omni-Butler 是一个面向办公与本机工具协作的个人智能助手工作区。本次前端改版彻底替换旧版蓝色用户气泡与平直方框布局，转向**明亮、克制、高信噪比**的浅色工作区风格：

- **直接进入工作区**：登录后直接呈现三栏对话主界面，不设宣传式 Hero Banner 或营销文案。
- **桌面版与网页版共用同一套明亮界面（已定）**：本设计规范与改版后的 `frontend/` 代码**同时服务于 Windows 桌面版与保留的虚拟机网页版**，两端共用同一套样式与组件，**不拆分两套视觉主题或双份 CSS**（仅通过 `/api/capabilities` 与 `window.omniDesktop` 门控知识库入口和桌面设置面板显隐）。
- **风格红线**：**明确不采用深色玻璃（Atmospheric Glass / backdrop-blur 暗色毛玻璃）风格**；全站以极浅灰白底色 `#FCFCFC`、充足留白与极淡 `1px` 分割线构成清晰的平面层次。
- **视觉焦点收敛**：消息流采用「助手浅灰圆角块 `#EEEEEE`（左）」与「用户深色圆角块 `#070707`（右）」的黑白灰对比，底部输入框为白色浮起长圆角条；品牌蓝 `#4462F6` **克制地仅用于发送按钮、主确认动作与焦点环等小控件**。
- **单机器人 + 左侧留空列**：本版仅使用单个机器人，不做群聊与多机器人管理，但在最左侧单独保留 `56px` 宽的独立机器人列（本版留空），并在布局与状态边界上预留未来多机器人演进接口。
- **零新框架侵入**：本仓库前端现有技术栈为 React 18.3 + TypeScript 5.5 + Vite 5.4 + Zustand 4.5 + 原生 CSS（`frontend/src/styles.css`），与 DS-Bot 同样不使用 Tailwind。本规范全部通过 CSS Custom Properties（`--ob-*`）落地，避免无谓的构建栈迁移。

## Colors

### 1. 调色来源与 WCAG AA 校核

基础 8 色参考 `Fei-Craft/DS-Bot`（`ds-bot/src/shared/theme-palette.js` 中 `BUILT_IN_THEMES.deepseek.light`，Apache-2.0）：`bg: #fcfcfc`、`sidebar: #f7f7f7`、`bubble: #eeeeee`、`card: #ffffff`、`text: #141414`、`user: #070707`、`userText: #fcfcfc`。

在保持 DS-Bot 视觉观感不变的前提下，对两处可访问性细节进行微调以 100% 满足 WCAG 2.1 AA（正文 `>= 4.5:1`，非文本 UI 组件 `>= 3.0:1`）：

1. **强调蓝**：DS-Bot 原值 `#4D6BFE` 在白底上对比度为 `4.33:1`（仅满足大号/图标 `3:1`，略低于小字 `4.5:1`）。Omni-Butler 将强调蓝微调至 `#4462F6`（白字对比度 `4.86:1`，悬停 `#3B59EC` 对比度 `5.49:1`），同时兼顾发散感与按钮文字无障碍合规。
2. **次要/弱文字与滚动条滑块**：`ink.secondary` 使用 `#5E5E5E`（白底 `6.32:1`、浅灰气泡 `5.59:1`），`ink.muted` 使用 `#6E6E6E`（白底 `4.97:1`），滚动条滑块 `#8E8E8E`（`3.19:1`，满足 WCAG 1.4.11）。

| 文本 / 控件前景 | 背景表面 | 色值对 | 实测对比度 | WCAG 等级 |
|---|---|---|---|---|
| 主正文 (`ink.primary`) | 主画布 (`surface.canvas`) | `#141414` / `#FCFCFC` | `17.96:1` | AAA |
| 主正文 (`ink.primary`) | 助手气泡 (`surface.assistant-bubble`) | `#141414` / `#EEEEEE` | `15.88:1` | AAA |
| 主正文 (`ink.primary`) | 会话侧栏 (`surface.sidebar`) | `#141414` / `#F7F7F7` | `17.20:1` | AAA |
| 次要说明 (`ink.secondary`) | 助手气泡 (`surface.assistant-bubble`) | `#5E5E5E` / `#EEEEEE` | `5.59:1` | AA |
| 弱文字 (`ink.muted`) | 主画布 (`surface.canvas`) | `#6E6E6E` / `#FCFCFC` | `4.97:1` | AA |
| 用户气泡字 (`ink.on-user-bubble`) | 用户气泡 (`surface.user-bubble`) | `#FCFCFC` / `#070707` | `19.63:1` | AAA |
| 发送按钮字 (`ink.on-accent`) | 强调蓝 (`accent.primary`) | `#FFFFFF` / `#4462F6` | `4.86:1` | AA |
| 悬停强调字 (`ink.on-accent`) | 强调蓝悬停 (`accent.hover`) | `#FFFFFF` / `#3B59EC` | `5.49:1` | AA |
| 危险提示 (`semantic.danger`) | 危险浅底 (`semantic.danger-bg`) | `#D11A2E` / `#FDF2F3` | `4.92:1` | AA |
| 警告提示 (`semantic.warn`) | 警告浅底 (`semantic.warn-bg`) | `#8A5A00` / `#FEF9EC` | `5.64:1` | AA |
| 成功提示 (`semantic.success`) | 成功浅底 (`semantic.success-bg`) | `#0B7A4B` / `#EFFAF5` | `5.04:1` | AA |
| 滚动条滑块 (`scrollbar.thumb`) | 主画布 (`surface.canvas`) | `#8E8E8E` / `#FCFCFC` | `3.19:1` | AA (UI) |

### 2. CSS 变量命名约定（`frontend/src/styles/tokens.css`）

所有组件严禁硬编码十六进制色值，统一引用 `:root` 语义变量（`--ob-*`）：

- 表面：`--ob-bg-canvas`、`--ob-bg-sidebar`、`--ob-bg-rail`、`--ob-bg-card`、`--ob-bg-bubble`、`--ob-bg-user`、`--ob-bg-hover`、`--ob-bg-active`
- 文字：`--ob-ink`、`--ob-ink-2`、`--ob-ink-3`、`--ob-user-ink`、`--ob-accent-ink`
- 边框：`--ob-line`（`rgba(20, 20, 20, 0.08)`）、`--ob-line-2`（`rgba(20, 20, 20, 0.15)`）
- 强调与状态：`--ob-accent`、`--ob-accent-hover`、`--ob-accent-soft`、`--ob-success`、`--ob-success-bg`、`--ob-warn`、`--ob-warn-bg`、`--ob-danger`、`--ob-danger-bg`
- 色彩克制规则：同一视口内蓝色强调面积不得超过两处（主要为发送按钮与当前焦点/主确认按钮）；严禁大面积蓝色头部或蓝色用户气泡。

## Typography

遵循 `gemini-frontend-design` 与 `DS-Bot`（`app/src/fonts.css`）的字体收敛策略：

1. **最多两套字族**：
   - **界面与对话字族**：`-apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei UI", "Helvetica Neue", Helvetica, Arial, sans-serif`。在 Windows 上原生走 Segoe UI + Microsoft YaHei UI，不引入额外 Webfont 阻塞冷启动。
   - **等宽字族（严格限定范围）**：`ui-monospace, "SF Mono", "Cascadia Code", Consolas, "Liberation Mono", Menlo, monospace`，**仅用于代码块、行内代码、终端命令输出、文件路径、request_id / audit ID 与版本号**，不得用于普通装饰标签。
2. **字号阶梯收敛（3 档正文 + 1 档紧凑表格/元信息）**：
   - `16px / 600`（`title-page`）：顶栏会话标题、登录页标题、设置弹窗主标题。
   - `15px / 600`（`title-card`）：确认卡标题、右侧面板标题。
   - `14px / 400 / lh 1.65`（`body-chat`）：对话正文、输入框文本、主操作按钮。
   - `13px / 400 / lh 1.45`（`body-ui`）：会话列表项、卡片说明、设置行、侧栏表单正文。
   - `12px / 500 / lh 1.35`（`label-compact`）：审计表格单元格、时间戳、表单校验错误与小辅助按钮（不用于首屏主阅读文案）。
3. **排版细节（对齐 Modern Web Guidance & DS-Bot `ui-standard.md`）**：
   - 对话正文最大行宽控制在 `<= 65ch`（主对话容器 `max-width: 780px` 居中，单条气泡最大宽度 `min(80%, 65ch)`），长文不摊满超宽屏幕。
   - 时间、审计耗时（`elapsed_ms`）、文件大小、版本号与计数全部启用 `font-variant-numeric: tabular-nums`。
   - 标题与空状态引导使用 `text-wrap: balance`；多行段落与列表使用 `text-wrap: pretty; overflow-wrap: anywhere; text-autospace: normal;`；代码块显式豁免 `text-autospace: no-autospace`。
   - 所有英文/中文 UI 标签统一 Sentence Case，禁止 `text-transform: uppercase; letter-spacing: 0.1em` 式的跟踪全大写装饰眉题。

## Layout

### 1. 三栏基础工作区骨架（含最左侧空机器人列）

界面自左向右划分为 **3 个固定职责区 + 1 个按需右侧抽屉**，均使用语义化 HTML Landmark（`<aside>` / `<nav>` / `<main>`）：

```text
+--------+--------------------+-----------------------------------------+------------------------+
| Bot    | Session Sidebar    | Main Chat Workspace                     | Right Drawer (按需展开) |
| Rail   | (248px)            | (flex: 1, min-width: 420px)             | (320px~380px)          |
| (56px) |                    |                                         |                        |
|        | [新对话 +]          | Header (52px): 会话标题 · 记忆/产物/设置  | MemoryPanel            |
|        |                    | --------------------------------------- | ArtifactsPanel         |
|  (本版  | 会话列表            | Message Flow (max-width: 780px centered)| KnowledgeBasePanel     |
|   留空) |  - 今日会话...      |   [助手浅灰圆角块 #EEEEEE]               |   (仅 kb_enabled=true) |
|        |  - 昨日会话...      |                    [用户深色圆角块 #070707]|                        |
|        |                    |   [统一浅色确认卡 #FFFFFF]               |                        |
|        | ------------------ | --------------------------------------- |                        |
|        | 底部工具栏：        | Composer Dock (max-width: 780px)        |                        |
|        | 账号 · 设备 · 审计  |  ( 长圆角白色输入条 + [蓝发送键] )        |                        |
+--------+--------------------+-----------------------------------------+------------------------+
```

- **桌面窗口默认尺寸**：`1280 × 820`，最小宽高 `860 × 580`（窄于 `980px` 时自动收起右侧抽屉；窄于 `760px` 时会话栏可折叠，保障主对话列始终 `>= 420px`）。
- **第 1 列：最左侧空机器人列（`.bot-rail`，宽 `56px`）**：
  - 背景 `--ob-bg-rail`（`#F3F3F3`），右侧一条 `1px solid var(--ob-line)` 极淡分割线。
  - **本版内容**：保持干净留空（不渲染假头像、不渲染「敬请期待」占位卡片、不渲染禁用按钮），仅保留语义容器 `<nav className="bot-rail" aria-label="机器人" data-bot-rail="reserved" />`（避免读屏工具向用户承诺当前尚未存在的「切换」功能）。
  - **为何预留此列**：为后续多机器人版本提供稳定的左侧一级导航槽位，用户从单机器人升级到多机器人时整体工作区重心不跳变。
- **第 2 列：会话列表栏（`.session-sidebar`，宽 `248px`）**：
  - 背景 `--ob-bg-sidebar`（`#F7F7F7`），右侧 `1px solid var(--ob-line)`。
  - 顶部 `52px` 基准轨放置产品名 `Omni-Butler` 与「新建对话」按钮；中部滚动列出全部会话（支持重命名、删除、高亮当前项）；底部轻分割线下方放置现有入口：**设备（Devices）**、**记忆（Memory）**、**产物（Artifacts）**、**审计（Audit，仅管理员）**、**桌面设置（仅桌面端）**、**账号/修改密码/退出**；知识库入口仅当 `/api/capabilities` 返回 `kb_enabled: true` 时显示（VM 网页版保留，桌面第一版隐藏）。
- **第 3 列：主对话工作区（`<main className="chat-workspace">`）**：
  - 背景 `--ob-bg-canvas`（`#FCFCFC`）。
  - 顶部 `52px` 轻顶栏：左侧当前会话名（单行省略 + `min-width: 0`），右侧高频面板开关（记忆、产物、待办/近期日程摘要、以及网页模式下的知识库）。
  - 中部消息流：采用居中阅读列（`max-width: 780px; padding-inline: 24px`），充足上下呼吸间距（同发送者连续消息间距 `4px`，不同轮次间距 `16px`）。
  - 底部输入停靠区：居中 `max-width: 780px`，悬空感白底长圆角条，底部保留 `16px` 安全留白。
- **右侧抽屉（`.side-drawer`，宽 `340px`，按需挂载）**：
  - 承载 `MemoryPanel`、`ArtifactsPanel`、`KnowledgeBasePanel`（按能力开关）；与主对话区通过 `1px solid var(--ob-line)` 分隔，绝不遮盖输入框。

### 2. 未来多机器人平滑演进边界（本版不实现后端能力）

为确保未来扩展「新建/改名/删除机器人、会话归属、独立提示词与独立记忆」时零破坏演进，本版在前端与数据边界上明确以下约定：

| 层级 | 本版实现（单机器人） | 未来多机器人演进方式（不需重构布局） |
|---|---|---|
| **DOM / 布局槽位** | `<BotRail />` 组件独立挂载在最左侧 `56px` 列，渲染为空容器（`data-bot-rail="reserved"`），样式表预定义 `.bot-rail` 轨道与激活态槽位变量 | 在 `<BotRail />` 内直接渲染机器人头像列表 + 底部 `+` 新建按钮，点击切换 `activeBotId`；会话栏与主对话区布局宽度零改动 |
| **前端 Store (`useStore.ts`)** | 在既有 `frontend/src/store/useStore.ts` 中新增只读默认常量 `DEFAULT_BOT_ID = "default"` 与可选状态字段 `activeBotId: string`（默认 `"default"`，不发额外 API），并保持 `sessionChats`、`previewUrls` 与 `releasePreviewUrls` 现有结构与断言不变 | 将 `sessions` 列表按 `bot_id` 过滤，拉取 `/api/bots` 填充 `bots[]`，切换 `activeBotId` 时切换会话过滤与机器人设置弹窗 |
| **API 契约预留** | 现有 `/api/sessions`、`/api/chat`、`/api/memory` 保持向后兼容，不新增多机器人表或接口 | 未来在 `sessions` 与 `memories` 表新增可空外键 `bot_id`（默认迁移归属 `default` 机器人），新增 `bots` 表存储 `name`、`system_prompt`、`avatar_color`；旧客户端不传 `bot_id` 自动路由至默认机器人 |
| **明确排除** | 本版**不建** `bots` 表、**不写** `/api/bots` 接口、**不拆**多机器人记忆、**不做**群聊与机器人互发消息 | 未来如需多机器人独立演进，作为独立 PRD 与独立数据库迁移切片上线 |

## Elevation & Depth

本系统以**克制的平面分割**为主，彻底摒弃厚重阴影与深色玻璃模糊（严禁 `backdrop-filter: blur(...)` 模拟毛玻璃）：

| 层级 | 边框 | 阴影 | 适用元素 |
|---|---|---|---|
| **Level 0（平面）** | `1px solid var(--ob-line)` | `none` | 侧栏分割、确认卡、面板内列表卡片、普通输入框 |
| **Level 1（微浮起）** | `1px solid var(--ob-line-2)` | `0 2px 8px -1px rgba(0, 0, 0, 0.06), 0 1px 2px rgba(0, 0, 0, 0.04)` | 底部长圆角输入条、返回底部胶囊按钮 |
| **Level 2（弹出层）** | `1px solid var(--ob-line-2)` | `0 10px 20px -3px rgba(0, 0, 0, 0.10), 0 4px 6px -4px rgba(0, 0, 0, 0.06)` | 下拉菜单、右键/操作弹出菜单、Hover 提示 |
| **Level 3（模态对话框）** | `1px solid var(--ob-line-2)` | `0 24px 64px rgba(0, 0, 0, 0.18)` + 遮罩 `var(--ob-scrim)` | 设置弹窗、设备管理弹窗、审计弹窗、修改密码弹窗 |

## Shapes

严格收口为受控圆角阶梯（参考 `DS-Bot` `docs/design/ui-standard.md` §5）：

- `4px` (`--ob-r-tag`)：极简代码标签、连续堆叠气泡的内侧衔接角。
- `6px` (`--ob-r-control-sm`)：菜单项、行内紧凑图标按钮、表格操作按钮。
- `8px` (`--ob-r-input`)：表单输入框、下拉选择框、普通次级按钮。
- `10px` (`--ob-r-row`)：会话列表行、侧栏导航项、分段控件外框。
- `12px` (`--ob-r-card` / `--ob-r-bubble`)：助手气泡、用户气泡、全部日程/邮件/工具/跟进确认卡、Toast。
- `16px` (`--ob-r-modal`)：通用对话框（设备、审计、设置、登录卡片）。
- `18px` (`--ob-r-composer-multi`)：多行文本或带聊天图片附件时的底部输入框容器。
- `22px` (`--ob-r-composer-single`)：单行默认态的底部长圆角输入条（最小高度 `44px`）。
- `999px` (`--ob-r-pill`)：蓝色发送按钮、开关轨道、主操作胶囊按钮。
- `50%` (`--ob-r-circle`)：圆形图标按钮、状态圆点。

## Motion & Micro-interaction

遵循 `gemini-frontend-design` 与 `GoogleChrome/modern-web-guidance`（`guides/ui-behaviors/motion.md`）：

- **时长与曲线**：所有界面过渡保持轻快克制（`140ms–200ms`），统一使用 `cubic-bezier(0.22, 1, 0.36, 1)`，禁止慢吞吞的 `500ms+` 或弹性过冲动画。
- **显式过渡属性**：**严禁 `transition: all`**。仅允许对 `background-color`、`border-color`、`color`、`opacity`、`transform`（优先合成器属性）声明显式过渡。
- **无障碍动效门控**：采用 Modern Web Guidance 推荐的 opt-in 方式——静态状态为默认态，位移动画与抽屉滑入包裹在 `@media (prefers-reduced-motion: no-preference)` 中；在 `prefers-reduced-motion: reduce` 下仅保留颜色/透明度切换，禁用位移、缩放与旋转动画，且严禁全局 `animation-duration: 0.01ms`。
- **消除布局偏移（CLS）**：聊天图片附件预设固定缩略图尺寸与 `aspect-ratio`；异步确认按钮在 `busy` 态保持最小宽度稳定，不挤压相邻取消按钮。

## Voice & Content Strategy

- **简体中文为主、语气平和专业**：所有按钮、确认卡、托盘菜单、启动等待窗与错误提示使用清晰直白的中文，不暴露内部术语（如不向普通用户展示 `TaskRun`、`SQLITE_BUSY`、`PackageProof` 等内部类名）。
- **克制信息密度**：不堆砌装饰性徽章（如「AI 驱动」「安全加密」等无交互价值的 pill）；错误提示必须给出可执行的下一步（例如「重试」「查看日志」「打开设置」）。
- **思考过程折叠**：沿用现有 DeepSeek `thinking` 折叠块设计，在浅色主题下采用 `--ob-bg-canvas` + `1px solid var(--ob-line)` 轻边框呈现，默认不抢占正文视觉层级。

## Components

### 1. 消息气泡（核心视觉锚点）

- **助手消息（`.msg-assistant`）**：
  - 左对齐，最大宽度 `min(80%, 65ch)`。
  - 背景 `--ob-bg-bubble`（`#EEEEEE`），文字 `--ob-ink`（`#141414`），圆角 `12px`，内边距 `10px 14px`，字号 `14px`，行高 `1.65`。
  - 内部 Markdown 代码块使用浅白底 `#FFFFFF` + `1px solid var(--ob-line)` + `8px` 圆角（避免在浅灰气泡里塞入刺眼的纯黑代码块，保持明亮通透）。
  - 连续两条助手消息时，内侧连接角收敛为 `4px`（`border-top-left-radius: 4px`）。
- **用户消息（`.msg-user`）**：
  - 右对齐，最大宽度 `min(75%, 60ch)`。
  - 背景 `--ob-bg-user`（`#070707`），文字 `--ob-user-ink`（`#FCFCFC`），圆角 `12px`，内边距 `10px 14px`，字号 `14px`，行高 `1.65`。
  - 用户附带的聊天图片显示在深色气泡上方独立圆角缩略图容器（`12px` 圆角、`1px solid var(--ob-line)`），点击可预览大图。
- **长会话滚动性能（Modern Web Guidance）**：
  - 对消息流中**非最近 12 条的历史气泡**应用 `content-visibility: auto; contain-intrinsic-size: auto 140px;`，同时通过 `.msg-list > :nth-last-child(-n+12) { content-visibility: visible; }` 确保首屏与最新流式输出永不触发延迟渲染，且验证键盘顺序可达。

### 2. 底部长圆角输入条（`.composer-bar`）

- 居中容器 `max-width: 780px`，白底 `#FFFFFF`，`1px solid var(--ob-line-2)`，Level 1 微浮起阴影。
- **形态**：单行默认最小高度 `44px`、圆角 `22px`；当输入超过 1 行或附带聊天图片时平滑切换为 `18px` 圆角；焦点态边框变为 `--ob-accent`（`#4462F6`）并配 `0 0 0 3px var(--ob-accent-soft)` 轻光环。
- **内部排布**：左侧为紧凑圆形图片附件按钮（`32×32px`，浅灰悬停），中间为自适应高度 `<textarea>`（无内框、无拖拽角标、最大高度 `180px` 内部滚动），右侧为圆形蓝色发送按钮（`32×32px`、`border-radius: 999px`、背景 `--ob-accent` `#4462F6`、白色上箭头图标；流式输出时切换为深灰停止按钮 `#141414`；空输入时 `opacity: 0.35` 禁用）。
- **蓝色约束**：发送按钮是整个主对话区底部**唯一**的高饱和蓝色填充控件。

### 3. 统一浅色圆角确认卡与信息卡

Omni-Butler 现有 8 类卡片在视觉上统一为**同一套轻卡片骨架**，杜绝「卡片套卡片」嵌套笼子：

- **统一容器规范**：背景 `#FFFFFF`，边框 `1px solid var(--ob-line)`，圆角 `12px`，内边距 `14px 16px`，最大宽度 `min(560px, 100%)`，位于消息流左对齐列；顶部一条轻量语义标题行（`15px / 600` + 最多 1 个语义状态点，不用彩色大横幅）；中部参数区采用紧凑键值对网格（标签 `--ob-ink-2`，值 `--ob-ink`）；底部操作栏右对齐（次要按钮用白底浅灰边样式，主操作按钮用 `--ob-accent` 蓝底白字胶囊/圆角样式；破坏性操作确认使用 `--ob-danger`）。**文案契约护栏**：仅调整视觉样式，**严禁改写现有前端单测锁定的业务文案与类/属性契约**（例如 `ScheduleCard.tsx` 的「待确认删除」「确认删除」「先不删」及 `schedule-form`/`schedule-meta`/`schedule-meet`、`MailSendCard.tsx` 的「已发送」「结果未知，未再次发送。」、`FollowupCard.tsx` 的既有提示语；通用「确认 / 取消」文案仅用于桌面本地工具按钮 `preload.js` 与新增桌面设置对话框）。
- **逐类卡片覆盖清单**：
  1. `ScheduleCard.tsx`（日程创建/修改/取消确认卡；保留 `scheduleCard.test.mjs` 锁定的文案与 class）
  2. `MailSendCard.tsx`（邮件发送确认卡；保留 `mailSendCard.test.mjs` 锁定文案）
  3. `ErrandCard.tsx`（代办/跑腿确认卡；保留 `ChatWindow.tsx` 中 `<ErrandCard card={m.scheduleCard} onChange={onScheduleChange} />`）
  4. `FollowupCard.tsx`（跟进提醒卡；保留 `ChatWindow.tsx` 中 `<FollowupCard card={m.scheduleCard} onAsk={onAsk} sessionId={sessionId} />` 及锁定文案）
  5. `MeetingBriefCard.tsx`（会议简报卡）
  6. `AcknowledgeCard.tsx`（确认回执卡）
  7. `UpcomingEvents.tsx`（近期日程条——改为轻盈无阴影浅色条目，不压迫主标题）
  8. **桌面本地工具确认卡（`ChatWindow.tsx` 中 `[data-mode="desktop"]` + `desktop/preload.js` 注入按钮）**：
     - 同样采用上述统一白底 `12px` 圆角卡片样式，清晰展示操作类型（写文件/修改文件/终端命令/进程管理）、目标路径或命令（等宽字族浅灰代码底 `#F7F7F7`）与本机设备标签。
     - **关键源码与测试契约不得破坏**：桌面卡片渲染必须留在 `ChatWindow.tsx` 内，继续保留 `data-mode="desktop"`、`data-action`、`data-confirm-token`、`data-fingerprint`、`data-summary`、`data-local-target`、`data-local-args`、`data-device-id`，严禁将 `scheduleCard.content`/`scheduleCard.arguments` 写入 DOM；`desktop/preload.js` 保持注入 `button[data-desktop-confirm]`（`dataset.desktopConfirm = "1"`，文案「确认」，载荷仅 `{ confirm_token, action, fingerprint }`）且对 `contextBridge` 做安全存在性检查以兼容 `vm` 测试桩，确保 `frontend/tests/*.test.mjs` 全量与 `backend/tests/test_desktop_surface.py` 100% 通过。

### 4. 侧栏面板、登录页与新增桌面设置

- **右侧面板**（`MemoryPanel.tsx`、`ArtifactsPanel.tsx`、`KnowledgeBasePanel.tsx`）：白底 `#FFFFFF` 抽屉，顶部 `52px` 标题栏与主顶栏等高对齐；列表项采用极淡底分割线（`1px solid var(--ob-line)`）替代厚边框盒子。
- **模态管理页**（`DevicesPanel.tsx`、`AuditPanel.tsx`、`ChangePasswordPanel.tsx`、`UserAdminPanel.tsx`）：优先使用原生 `<dialog>`（带 `::backdrop` 轻遮罩与原生 `Esc`/焦点回退，符合 Modern Web Guidance）。
  - `DevicesPanel.tsx`：保留现有活跃设备列表（`GET /api/desktop/devices` 由 `desktop_devices.py:36` 过滤 `revoked_at IS NULL`）与每行「撤销」按钮。因已撤销设备会被列表过滤掉，**「重新建立本机设备」入口绝不能挂在已撤销行内**；改为在弹窗顶部（仅 Electron 桌面模式下可见）放置常驻**「本机设备状态」条**（读取桌面状态 `{ state: "active" | "revoked" | "not_enrolled", label }`）：活跃时显示当前主机名与「本机工具已就绪」；撤销后即便下方表格为空（`rows.length === 0`），顶部状态条仍清晰提示「本机设备已撤销，本地工具已停用」并提供主按钮「重新建立本机设备」（触发 Electron IPC `desktop-recreate`）。
  - `AuditPanel.tsx`：紧凑表格（`12px` + `tabular-nums`），工具名/request_id 用等宽字体，水平溢出由表格容器自身滚动承载。
- **登录页（`LoginPage.tsx`）**：继续保留完整登录流程（Decision #15 明确不取消登录）；全屏 `#FCFCFC` 居中一张简洁白色 `16px` 圆角登录卡片（宽 `380px`，`1px solid var(--ob-line)`），输入聚焦蓝环，登录主按钮使用 `--ob-accent`。
- **桌面设置面板（新增 `DesktopSettingsPanel.tsx`，仅在 Electron 桌面环境可见）**：
  - 开关 1：**开机自动启动**（默认关闭，调用 Electron IPC `desktop-settings:set-login-item`）
  - 开关 2：**系统通知**（默认开启，可关闭；任务完成、待确认卡、到点日程提醒、后端异常时触发 Windows 系统通知）
  - 模型连接区（无向导、普通表单）：**LLM Base URL 与 API Key**（写入本地 `runtime-secrets.json`，确保脱离 `.env` 的干净安装包在设置后即可完成对话）
  - 状态区：**当前版本与更新状态**（展示版本号、上次检查时间、「检查更新」或「发现新版本，空闲后将自动安装」及「立即重启并更新」主动覆盖入口）
  - 本机状态：**本机设备状态**（展示当前活跃/已撤销状态，提供快捷跳转 `DevicesPanel` 与「打开日志目录」）。

### 5. 现有前端文件改造清单

| 现有文件 | 改造内容 | 是否破坏现有契约 |
|---|---|---|
| `frontend/src/styles/tokens.css`（新增） | 定义全部 `--ob-*` 颜色、字体、圆角、间距、动效 Token 与滚动条样式 | 无 |
| `frontend/src/styles.css` | 全面迁移为明亮 DS-Bot 风格，引入三栏 `.app-shell`、`.bot-rail`、气泡、长圆角输入条、统一确认卡与 `<dialog>` 样式，清理旧版 `#185fa5` 蓝色气泡 | 保留全部 `data-*` 选择器与 `schedule-form`/`schedule-meta`/`schedule-meet` |
| `frontend/src/components/BotRail.tsx`（新增） | 最左侧 `56px` 独立空机器人列占位组件（本版空内容 + `aria-label="机器人"`） | 无 |
| `frontend/src/components/DesktopSettingsPanel.tsx`（新增） | 桌面偏好弹窗（开机启动、系统通知、LLM Base URL / API Key、版本/更新状态、日志目录），仅 `window.omniDesktop` 存在时显示 | 网页版不渲染 |
| `frontend/src/App.tsx` | 重构为 3 栏骨架（`BotRail` + `SessionSidebar` + `ChatWindow` + 可选右侧抽屉）；启动拉取 `/api/capabilities` 控制知识库入口显隐 | 网页版保留全部入口 |
| `frontend/src/components/SessionSidebar.tsx` | 浅灰侧栏 `#F7F7F7`、轻盈会话项、底部整合设备/记忆/产物/审计/桌面设置/账号入口 | 保留全部现有功能 |
| `frontend/src/components/ChatWindow.tsx` | 助手浅灰左气泡 + 用户深黑右气泡 + 长圆角浮起输入条 + 蓝色圆形发送按钮 + `content-visibility` 历史优化 + 保留 `[data-mode="desktop"]` 与 `beginSend`/`setComposerText` 生命周期契约 | 保持 `frontend/tests/*.test.mjs` 全部用例与 `test_desktop_surface.py` 全绿 |
| `frontend/src/components/Markdown.tsx`、`MessageActions.tsx` | 统一浅色正文排版、白底浅边代码块与克制的悬停操作图标（复制/反馈） | 不改 Markdown 渲染与反馈接口 |
| `frontend/src/components/ScheduleCard.tsx` 等 7 个卡片组件 | 统一应用 `.confirm-card` 浅色圆角卡片样式 | 严格保留测试锁定中文文案、class 与 props 签名 |
| `frontend/src/components/ArtifactsPanel.tsx`、`ChartArtifact.tsx`、`DocumentArtifact.tsx` | 统一明亮白底抽屉、浅灰网格图表配色与文档目录排版 | 保留下载与目录切换功能 |
| `frontend/src/components/MemoryPanel.tsx`、`KnowledgeBasePanel.tsx`、`AuditPanel.tsx`、`ChangePasswordPanel.tsx`、`UserAdminPanel.tsx` | 统一浅色抽屉与原生 `<dialog>` 模态框，审计表启用 `12px` + `tabular-nums` | 保留原全部交互与权限门控 |
| `frontend/src/components/DevicesPanel.tsx` | 统一样式 + 桌面模式下在弹窗顶部增设常驻「本机设备状态」条（因 `listDevices()` 过滤已撤销行，撤销后在顶部状态条通过 Electron IPC `desktop-recreate` 一键「重新建立本机设备」） | 保留原列表与 `revokeDevice` API |
| `frontend/src/components/LoginPage.tsx` | 明亮极简居中白卡样式 | 保留登录流程与 cookie 机制 |
| `frontend/src/store/useStore.ts` | 增加 `capabilities`（`kb_enabled`、`desktop_local` 等）与预留 `activeBotId = "default"` 字段 | 保持 `sessionChats`、`previewUrls`、`releasePreviewUrls` 与 `composerLifecycle.test.mjs` 契约不变 |
| `frontend/src/api/client.ts` | 新增 `getCapabilities()`（绝不新增 `enrollDevice`，满足 `test_desktop_surface.py` 断言）；本机重建走 Electron IPC，不暴露明文 Token 接口 | 无破坏性变更 |

## Do's and Don'ts

### Do（必须遵守）
- **Do** 使用 `--ob-*` 语义变量和极浅灰白底色 `#FCFCFC`，让信息密度靠留白与对比度呼吸。
- **Do** 将蓝色 `#4462F6` 严格克制在发送按钮、主确认动作与键盘焦点环等小控件。
- **Do** 使用语义化 `<nav>`、`<aside>`、`<main>`、原生 `<dialog>`、标准 `scrollbar-color` / `scrollbar-width: thin`（附 `@supports not (scrollbar-color: auto)` 的 WebKit 回退）与 `min-width: 0` 防 Flex 撑爆。
- **Do** 在桌面端通过 `preload.js` 暴露最小只读能力对象 `window.omniDesktop`（绝不暴露 `OMNI_LOCAL_DESKTOP_TOKEN` 或 Node 原生 API）。
- **Do** 保持最左侧 `56px` 机器人列为空但结构独立，为多机器人演进保留清晰接缝。

### Don't（严禁出现）
- **Don't** 使用深色玻璃（Atmospheric Glass）、暗色渐变或大面积 `backdrop-filter: blur()`。
- **Don't** 将用户消息改回旧版蓝色气泡，或把顶栏涂成高饱和蓝色。
- **Don't** 在界面里堆砌「AI 驱动」「安全」等无交互的装饰性 badge/chip。
- **Don't** 使用 `transition: all` 或对所有消息无差别添加 `content-visibility: auto`（最后 12 条必须保持 `visible`）。
- **Don't** 在本版提前渲染假机器人列表、群聊入口、首次引导向导、远程主机连接表单或桌宠/浮窗。
