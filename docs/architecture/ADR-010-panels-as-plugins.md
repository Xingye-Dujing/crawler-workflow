# ADR-010：面板即插件，两个宿主共用一份目录

- 状态：**已确认（2026-12-07）**
- 决策者：项目所有者
- 相关：[ADR-001](ADR-001-kernel-replacement.md)、[ADR-002](ADR-002-capability-manifest.md)、
  [ADR-003](ADR-003-durable-state.md)、[ADR-006](ADR-006-agent-engine-adoption.md)、
  [ADR-007](ADR-007-frontend-reuse.md)、[ADR-009](ADR-009-operation-first-universal-access.md)
- 实施计划：[panels-plan](panels-plan.md)
- 外部参考：DeepSeek Harness 的“一切皆插件”与 Cordis 插件树（借理念，不借运行时）

## 背景

### 今天的形状

- **AI 工作区没有面板框架。** 10 个可见面是 `App.tsx` 的布尔量加条件 JSX
  （`App.tsx:90-95`、`417-438`）；Studio 是硬编码的 tab 联合（`Studio.tsx:16`、`182-188`、
  `236-260`）；`present_artifact` 的 kind 是一条 `if` 链（`ToolUIs.tsx:348-422`）；
  命令面板是一个静态数组。没有 `panel id → 组件` 的注册表。
- **经典页的底部面板是一张手写名单。** `DOCKED_PANELS` 列出 11 个 id（`workflow.js:2262`），
  `closeDockedPanels` 逐项关闭；`floating-panels.js` 再管四扇浮窗。名单和排布都不是声明。
- **贡献账本有一半是空的。** `ExtensionRegistry` 声明了 `context_sources`、`artifact_renderers`、
  `ui_commands` 三张表（`extensions/registry.py:9`），没有任何写入者；插件清单里的 `ui`
  贡献被校验却从未被读取（`extensions/manifest.py:59`）。
- **插件账本住在引擎包里。** `ai_host/harness/plugins.py:34` 用 `prefs` 存安装行；面板级插件
  是产品能力，不该由引擎包持有。

### 用户要求

1. 增加知识库、TODO（区别于 AI 的 Plan）、PDF/CSV/TXT/MD 内容展示、产物、Git 仓库管理
   五个面板，并提供对应的工具与技能。
2. 把面板框架抽出去，做成插件系统；**新面板、现有 AI 面板、经典页底部 11 个面板使用同一套
   最新架构**，不放两套。
3. 过时的文档与结构随迁移删除，不保留“旧架构说明”。

### 调研

DeepSeek Harness 的做法：插件向共享 context 贡献服务、类型化事件与**可逆副作用**；模型、工具、
会话日志、Agent 循环都是插件；profile 与 bundle 分层装配，patch 按 id 覆盖；客户端半部由宿主
组装 `window.__DSH_BOOT__`、按 `/plugins/<id>/client.js` 懒加载；插件管理器面板列出每个插件的
运行状态与失败原因。它证明了两件事：**贡献必须可撤销**，**启动图必须是唯一 wire**。

## 决策

### D1. 面板是一份 manifest，不是一段宿主代码

每个面板在 `backend/capabilities_kernel/panels/<id>/manifest.py` 声明一次：id、标题 key、图标、
`placement`（宿主 + 区域 + 顺序 + 渲染器）、权限、只读资源与写动作、贡献的工具/技能/预览/命令/
上下文。内置面板与第三方面板走同一个注册表、同一套健康检查、同一条启用门。

### D2. 两个宿主，一份目录

- **island 宿主**：`ai_ui/` 的 React 岛（AI 工作区）。
- **classic 宿主**：零构建经典页（画布 + 底部停靠面板 + 浮窗）。

服务端把“内置 + 已安装插件 + 账户布局 + 宿主能力”合成一张 **boot map**，经
`GET /api/panels` 提供给两个宿主；前端不持有第二份面板列表。一个面板可以同时出现在两个宿主
（例如 `settings`），每个 placement 自己回答“在哪个宿主、什么区域、用哪个渲染器”。

### D3. 面板的动作就是操作

面板不为业务新开 Flask 路由。`POST /api/panels/<id>/call` 只做“面板 → `Operation`”的归属与
权限校验，然后调用 `capabilities_kernel.operations.run`；权限、审批、审计落在操作层。这样
面板、AI 工具、CLI、MCP 调的是同一个实现（ADR-009 的能力 seam）。

### D4. 启用一个面板 = 启用一组能力；停用即撤下

停用一个面板，它的资源、动作、工具、技能与上下文注入**一起**从该账户撤下，CLI/MCP 的同组操作
按名拒绝（`panel.disabled`），不是“UI 关了但 AI 还能用”。数据不删除。

### D5. 渲染器分三档，安全边界跟着档位走

| 档 | 谁写 | 在哪运行 | 第三方可装 |
|---|---|---|---|
| `builtin` | 产品代码 | 各宿主编译/手写 | 否 |
| `schema` | 数据（manifest 里的视图声明） | 两个宿主的通用渲染器 | 是 |
| `client` | 本地代码（ESM） | 仅本地/桌面，管理员 | 云端按名拒绝 |

第三方默认只能做数据面板；代码面板继承宿主权限，必须显式警告并只允许本机管理员安装。

### D6. Profile + patch，且可查

内置组合（`workspace` / `research` / `focus` / `minimal`）+ 账户布局
（`data/users/<uid>/panels.json`）+ 项目补丁（`.cixi/panels.json`，只能要求可见与排序）。
`cixi panel dump` 打印有效树和每个字段的来源层，与 DSH 的 `--dump-config` 同一用途。

### D7. 插件账本搬出引擎

`services/plugins/` 持有安装、启用、卸载、冲突检查与一次性迁移；`ai_host/harness/plugins.py`
只保留技能/工具/供应商 overlay 的构建。插件是产品能力，引擎是消费方。

### D8. 过期即删，不留双份

同批删除：Studio 的硬编码 tab、`App.tsx` 的面板布尔量、`DOCKED_PANELS` 手写名单、
`openStudio` 旧动词、清单里的 `ui` 贡献、`ExtensionRegistry` 的三张空表；文档同步改写或删除。
迁移开关（`panels_v1`）只在 parity 未绿时存在，带 owner 与 `remove_by`，绿后连同旧 App 一起删。

## 为什么不是别的方案

- **直接引入 Cordis / DSH 运行时**：它是 TypeScript 元框架 + npm 插件包；采析绘是单 Python
  进程 + 零构建经典页。引入它等于同时引入 Node 运行时、第二套热重载与包管理，收益只是
  “服务容器更强”，而缺的那一半是界面贡献 seam。
- **第三方面板用 iframe 沙箱**：会引入第二套设计语言与消息协议，也保不住 OMM-ZEN tokens；
  数据面板已经能覆盖绝大多数第三方需求。
- **只做 island，经典页维持现状**：这正是用户否决的“两套架构”。底部 11 个面板与岛共享
  同一批服务（导出、数据集、运行、设置），没有理由让它们读另一份目录。
- **把 11 个经典面板全部改写成 React**：这是 UI 技术栈迁移，不是本次目标。统一的是**契约与
  框架**；渲染器可以是宿主的原生实现。

## 后果

- 新增 `capabilities_kernel/panel.py`、`capabilities_kernel/panels/`、`backend/panel_host/`、
  `api/panels.py`、`api/documents.py`、`services/{plugins,knowledge,todos,git,documents}/`。
- `ai_ui/` 增加 `shell/` 与 `panels/`；`static/js/` 增加 `panel-host.js`，各面板模块补一行注册。
- 插件清单新增 `panel-pack` kind 与 `panels` 贡献；命令、产物预览与工具卡由客户端模块
  命名导出（`commands` / `previews` / `toolUIs`），清单不列这些名字（见 panels-plan §3.8）。
- 新增 5 组工具、5 个技能、若干操作组（`knowledge.*`、`todo.*`、`git.*`、`document.*`、
  `artifact.*`、`panel.*`）与 `read:/write:` 权限。
- 文档：本 ADR、[panels-plan](panels-plan.md)、[handoff](handoff.md)、
  [rewrite-plan](rewrite-plan.md)、[ADR-007](ADR-007-frontend-reuse.md) 的修订、
  `docs/ARCHITECTURE.md` 的面板层说明，随批次改写；不再保留描述旧面板结构的段落。

## 验收

- 同一份 `GET /api/panels` 同时驱动岛与经典页；删除任一宿主的手写面板名单后，界面不变。
- 停用一个面板后，它的工具/技能/操作在该账户全部按名拒绝；重新启用后一次性恢复。
- 未知渲染器、缺失 chunk、宿主能力不足都显示“为什么不可用”，不白屏。
- 面板动作全部落到操作层：审计有行，审批有卡，面板自己没有第二套权限判断。
- 五个新面板可用：查看器能开 PDF/CSV/TXT/MD；产物带 lineage；TODO 与 Plan 分开；知识库可
  检索/导入/引用；Git 面板的每个按钮都显示并执行同一组 argv。
- 文档没有第二份“旧面板架构”说明；`tools/check_cleanliness.py` 为零。
