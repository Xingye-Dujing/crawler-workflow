# ADR-007：Agent 界面复用成熟组件，自有 SSE（原 AG-UI 方案已复核去掉）

- 状态：**已确认（2026-12-04）**：只替换 AI 工作区；画布与其它面板按痛点后迁
- 决策者：项目所有者 + 架构实施
- 相关：[ADR-006](ADR-006-agent-engine-adoption.md)、[ADR-008](ADR-008-desktop-general-agent.md)（产品形态）

## 背景

前端是 92 个文件、61,322 行手写 JavaScript（`backend/static/js`，零构建，`index.html` 顺序加载），其中 AI
工作区 24 个文件、6,165 行。用户要求“前端也尽量复用别人写的，不要自己写”，并允许完全重写；目标形态是
本地桌面的通用学术 Agent（ADR-008），能力面对标 ClawsGO Science，但**不做它的云主机/多端/云浏览器**。

零构建与“复用成熟前端”在技术上互斥：所有成熟的 Agent 界面都是 npm 生态的 React 组件。必须二选一。

## 决策

1. **Agent 界面用 assistant-ui 的 Elements**（MIT，React）：Thread、工具卡/工具组、审批卡、产物卡、会话列表、
   连接恢复、思考指示、计划/待办、成本表等 151 件以 **源码** 复制进 `ai_ui/src/components/`，可以任意改；
   不自研聊天 UI，也不把库当成黑盒依赖。**只复用行为，不复用外观**：不引入库自带主题/品牌色，
   所有颜色、圆角、字体来自采析绘的 OMM-ZEN tokens（`backend/static/css/`），不出现第二套设计语言。
2. **不引入 AG-UI**。后端继续用已有的 `/api/ai/ws` 事件与 `turn_events(seq)` 续传；前端用
   `useExternalStoreRuntime` 自己持有消息（一轮一个气泡、工具调用/问题/产物都在同一气泡内），
   不把同一套生命周期写成第二份协议。理由见下方“2026-12 复核”。
3. **构建用 Vite + React + TypeScript**，产物为 `backend/static/ai2/`，由 Flask 原样服务（`/ai2`），
   WebView2 承载。**Node 只在构建期存在**，运行时仍是单 Python 进程。Tailwind 也只在这个构建期存在，
   且只 emit 工具类（不装 reset），shadcn 变量映射到 OMM-ZEN tokens。
4. **不全量重写**。按 strangler 推进：先 `/ai2` 预览覆盖 parity 清单（流式、工具卡、审批/提问、附件、
   产物、断线续传、多会话），再替换现有 `#ai-chat` 并删除旧 `ai/*.js`（已完成，2026-12-05）；画布若迁移，
   用 **React Flow**（MIT，39.3k★）而不是继续手写拖拽/连线/命中测试。
5. **不采用 OpenBot 作为依赖**（见下），只把它作为能力对标与“云端团队版”的备选。
6. **岛与页面只通过一个宿主桥合作**。经典脚本的 `workflow`/`canvas`/`LayoutStrategy` 是顶层 `const`，
   不是 `window` 属性；`app.js` 用 getter 暴露 `window.__cixiHost`，岛据此装载/运行工作流、复用页面的
   确认对话框、调用页面自己的图表查看器。缺哪一项就按名拒绝（`ai.artifactNeedsCanvas` /
   `ai.chartPainterMissing`），岛内不保留第二份画布写入器或图表注册表。
7. **外部入口只发命令，不碰 React**。数据集/运行/节点面板的“问 AI”、运行轨迹链接、产物分组与
   工作室入口统一走 `window.CixiAiPanel`（`askAbout`/`open-conversation`+`follow`/`mount-group`/
   `studio`）；岛的命令桥把命令应用到当前会话，未挂载时丢弃而不是无限排队。

## 为什么不是更省事的几个选择

- **OpenBot**（CopilotKit，MIT 模板，14.6k★）：它是 ClawsGO 那一层的开源实现——对话、例程、记忆、技能、
  计算机使用、Cedar 策略、审计、桌面/Web/移动多端。但它是**平台**：React/Vite + Hono + Bun + PostgreSQL +
  Chromium 容器 + Docker/K8s，且记忆与自动学习走单独授权的 CopilotKit Intelligence。把它作为依赖，维护面
  从一个 Python 进程变成一套容器编排，与“易于维护、本地优先的桌面产品”相反。
- **CopilotKit**：AG-UI 的客户端实现，功能全，但通常要它的 runtime 中转（Node）；采析绘只需要一个能直连
  AG-UI 端点的组件库，assistant-ui 更贴合。
- **LangGraph Agent Chat UI**：是 Next.js 整应用，不是组件；且绑定 LangGraph Server 这一独立服务。
- **Open WebUI / LibreChat / LobeChat / Dify**：都是完整产品，接管整个 UI 与后端，采析绘的画布、数据集、
  运行控制台无处安放。
- **Chainlit / Gradio**：Python 侧起步快，但视觉与交互是“开发工具”形态，且是独立服务，不能嵌进现有窗口。

## 后果

- **放弃零构建**：这是本次唯一不可回避的架构让步。代价是构建链、依赖锁、产物校验；换来的是不再维护
  6 万行 UI 基础设施。
- **AG-UI 不再是传输契约**：不新增 Python 发射器，也不把产品绑在 0.1.0 上。现有的 turn 事件已经是
  一份有 seq、可续传、可持久化的契约；前端只需一个约 300 行的外部存储适配器，升级面比双协议小。
- **外观必须是 OMM-ZEN，不是 assistant-ui 的默认皮肤**：Tailwind 的主题变量全部映射到
  `--paper/--ink/--line/--radius/--font`；不打包库的默认主题。验收加一条浏览器测量：主色、圆角、
  字号来自 token，关闭/打开面板的像素行为与现有面板一致。
- **Tailwind 的 `important` 是隔离手段**：经典页的 reset 是 unlayered，会压过所有 `@layer` 工具类；
  AI 岛只 emit 工具类并加 `important`，不引入 preflight，页面其它部分不受影响。
- 桌面包必须携带 `backend/static/ai2/`；`pywebview`/WebView2 对现代 React 无兼容问题。当前产物
  1.18 MB（gzip 363 KB），低于 1.5 MB 目标。
- 前端测试栈从“无”变为 Vitest + Playwright（只覆盖 AI 面板与关键路径），不追求全量覆盖。
- 旧 `ai/*.js` 已在 parity 绿后删除（2026-12-05）；其余前端保持原样，直到各自的迁移批次。

## 2026-12 复核（取代最初的 AG-UI 决定）

复核时的公开事实：

- assistant-ui 仍是“已有自家传输与设计系统的褐地 React 应用”的默认选择；它现在把 Thread、工具卡/工具组、
  审批卡、产物卡、会话列表、连接恢复、思考指示、计划/待办、成本表等 151 件作为 **shadcn registry 源码**
  提供，复制进项目后可改。这正是“复用别人的成熟实现、减少自维护代码”的形态。
- `ag-ui-langgraph` 到 2026-11-27 才发布 0.1.0，且以 FastAPI + LangGraph 平台模型为中心；assistant-ui 的
  AG-UI runtime 把 interrupts 与 thread list 标为 experimental。我们的 `turn_events(seq)` + `pending_calls`
  已经是同一套生命周期的唯一事实，再写一份 AG-UI 投影只会增加同步面。
- AI Elements 于 2026-11 起迁往 shadcn/ui；CopilotKit 是“agent 驱动整个应用”的重框架；LibreChat /
  Open WebUI / TinyWebUI 是独立产品（进程 + 数据库），不能作为右侧面板嵌入，也保不住 OMM-ZEN。

因此：**保留 assistant-ui，改用 Elements 源码，去掉 AG-UI**。这次复核的产物是 `/ai2` 预览：
`ai_ui/` 构建到 `backend/static/ai2/`，Flask 用 `/assistant/island.js|css` 挂进首页 `#ai-root`；
`/ai2` 保留为预览页。

## OpenBot 复核（2026-12-04）

用户提出“直接上 OpenBot，把画布做成它的插件，云服务先空着”。复核仓库与 compose 后的结论：

- **不能空着云服务**：CopilotKit Intelligence 是 server 的启动硬依赖（三个地址/密钥缺一拒启），可本地自托管、
  个人免费，但要登录且许可 30 天续期。
- **画布只能做工具，不能做面板**：第三方扩展只有 MCP；自定义 UI 仅限 `app/src/components/gallery/` 的编译期
  组件或 `/admin/playground` 沙箱组件，没有第三方面板 API。要在对话里看见可拖拽画布，必须 fork 前端并重建。
- **它是一套 Docker 平台**：最小 4 个容器；Windows 源码需 WSL 2，桌面安装包也内置 Docker 后端。

因此决定不变：**桌面发行版用 assistant-ui；OpenBot 作为云端/团队版的候选外壳**。两者的共同前置是
“画布抽成 HTTP MCP server”，这条先做，对两条路都不浪费。

## OpenChamber 复核（2026-12-06）

用户提出参考 OpenChamber（OpenCode 的桌面客户端）改进 AI 面板。复核其仓库后的结论：**不引入为依赖，只借模式**。

- **它是整套产品，不是组件**：Electron/Web 外壳 + `@opencode/client` 类型 + Node ≥24 运行时 + 自家主题令牌。`packages/ui` 里的组件与 OpenCode 的 server API、主题、路由耦合，复制过来等于引入第二套运行时与设计语言。
- **可复用的是交互模式和不绑定宿主的独立包**：声明式 UI 块（模型产出结构化的卡片/表格/指标，由客户端按目录渲染，服务端校验同一棵树）、长会话分页、供应商熔断、会话导出为静态页、改动走查。这些都是“行为”，在自己的契约上重写一遍，语言与框架都与本仓库一致。
- **落点**（本次实现）：`ai/ui_blocks.py`（块目录 + 校验 + 提示词汇总）、`present_artifact(kind="ui_block")`；`ai_host/store/transcript.py` 的游标分页 + 面板“加载更早”；`ai/providers/circuit.py` 跨回合熔断；`export?format=html` 的自包含静态页；`ai/previews/workflow.py` 的按 DAG 深度的替换走查（载入工作流是整体替换，不是合并）。

## 验收

- AI 面板功能 parity：流式、工具卡、审批/提问、附件、产物预览、断线续传、多会话，一项不缺。
- **视觉 parity**：颜色/圆角/字号/间距全部来自 OMM-ZEN tokens，没有 assistant-ui 默认主题的残留；
  浏览器测量断言主色与圆角，而不是“看起来差不多”。
- 断网/重启后从 `seq` 续传不缺不重；审批在刷新后仍可答（与 ADR-003 同一套断言）。
- 构建产物可由 Flask 直接服务，桌面三系统启动无 Node 依赖。
- 迁移在 `/ai2` 预览内完成；parity 全绿后一次性切换并删除旧 `ai/*.js`（已完成，2026-12-05），
  不长期并存两套 AI 前端。

## 2026-12-07 修订：面板层交给 ADR-010

- 本 ADR 关于 AI 面板的结论不变：assistant-ui Elements（源码）、自有 SSE、OMM-ZEN tokens、
  单一宿主桥 `window.__cixiHost`、外观不复用库默认主题。
- **“其余前端保持原样，直到各自的迁移批次”被 [ADR-010](ADR-010-panels-as-plugins.md) 取代**：
  AI 工作区 10 个面与经典页底部 11 个面现在同一批迁入面板插件契约
  （`PanelManifest` + 两个宿主 + 一份 boot map），见 [panels-plan](panels-plan.md)。
- 迁移的是**框架与名单**，不是 UI 技术栈：经典面板仍用零构建 JS 渲染，不改写成 React，
  也不因此引入 React Flow；画布是否迁移仍是独立决策。
- 验收补充：两个宿主读同一份 `GET /api/panels`；删除任一宿主的手写面板名单后，界面不变。
