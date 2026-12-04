# ADR-007：Agent 界面复用成熟组件，协议走 AG-UI

- 状态：**已确认（2026-12-04）**：只替换 AI 工作区；画布与其它面板按痛点后迁
- 决策者：项目所有者 + 架构实施
- 相关：[ADR-006](ADR-006-agent-engine-adoption.md)、[ADR-008](ADR-008-desktop-general-agent.md)（产品形态）

## 背景

前端是 92 个文件、61,322 行手写 JavaScript（`backend/static/js`，零构建，`index.html` 顺序加载），其中 AI
工作区 24 个文件、6,165 行。用户要求“前端也尽量复用别人写的，不要自己写”，并允许完全重写；目标形态是
本地桌面的通用学术 Agent（ADR-008），能力面对标 ClawsGO Science，但**不做它的云主机/多端/云浏览器**。

零构建与“复用成熟前端”在技术上互斥：所有成熟的 Agent 界面都是 npm 生态的 React 组件。必须二选一。

## 决策

1. **Agent 界面用 assistant-ui**（MIT，13.5k★，React）：线程、消息、工具卡、审批、附件、Markdown、推理展示
   全部复用其组件；不自研聊天 UI。**只复用行为，不复用外观**：组件不引入库自带主题/品牌色，
   所有颜色、圆角、间距、字体、动效来自采析绘的 OMM-ZEN tokens（`backend/static/css/`），
   不出现第二套设计语言。
2. **交互协议用 AG-UI**（MIT，22.6k★，开放协议）：后端把 LangGraph 的流式输出、工具调用、中断、状态快照
   映射为 AG-UI 事件；前端用 `@assistant-ui/react-ag-ui` 直连，不引入 CopilotKit 的 Node runtime。
3. **构建用 Vite + React + TypeScript**，产物为静态 `dist/`，由 Flask 原样服务，WebView2 承载。
   **Node 只在构建期存在**，运行时仍是单 Python 进程。
4. **不全量重写**。按 strangler 推进：先替换 AI 工作区（React 岛挂进现有 `#ai-chat`），再按维护痛点迁移面板；
   画布若迁移，用 **React Flow**（MIT，39.3k★）而不是继续手写拖拽/连线/命中测试。
5. **不采用 OpenBot 作为依赖**（见下），只把它作为能力对标与“云端团队版”的备选。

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
- AG-UI 的 Python 适配器 `ag-ui-langgraph` 目前是 0.1.0。P0 必须验证；不达标就自持一个约 250 行的
  事件发射器（协议本身是 SSE + JSON，不复杂），不把产品绑在 0.1.0 上。
- **外观必须是 OMM-ZEN，不是 assistant-ui 的默认皮肤**：`Thread`/`Composer`/工具卡通过
  `components` 覆盖，样式只用 OMM-ZEN 变量；不打包库的默认样式表，也不允许“先长成库的样子再慢慢改”。
  验收加一条浏览器测量：主色、圆角、字号来自 token，关闭/打开面板的像素行为与现有面板一致。
- 桌面包必须携带 `dist/`；`pywebview`/WebView2 对现代 React 无兼容问题，但首屏体积要量（目标 < 1.5MB gzip）。
- 前端测试栈从“无”变为 Vitest + Playwright（只覆盖 AI 面板与关键路径），不追求全量覆盖。
- 旧 `ai/*.js` 在 parity 绿后删除；其余前端保持原样，直到各自的迁移批次。

## OpenBot 复核（2026-12-04）

用户提出“直接上 OpenBot，把画布做成它的插件，云服务先空着”。复核仓库与 compose 后的结论：

- **不能空着云服务**：CopilotKit Intelligence 是 server 的启动硬依赖（三个地址/密钥缺一拒启），可本地自托管、
  个人免费，但要登录且许可 30 天续期。
- **画布只能做工具，不能做面板**：第三方扩展只有 MCP；自定义 UI 仅限 `app/src/components/gallery/` 的编译期
  组件或 `/admin/playground` 沙箱组件，没有第三方面板 API。要在对话里看见可拖拽画布，必须 fork 前端并重建。
- **它是一套 Docker 平台**：最小 4 个容器；Windows 源码需 WSL 2，桌面安装包也内置 Docker 后端。

因此决定不变：**桌面发行版用 assistant-ui；OpenBot 作为云端/团队版的候选外壳**。两者的共同前置是
“画布抽成 HTTP MCP server”，这条先做，对两条路都不浪费。

## 验收

- AI 面板功能 parity：流式、工具卡、审批/提问、附件、产物预览、断线续传、多会话，一项不缺。
- **视觉 parity**：颜色/圆角/字号/间距全部来自 OMM-ZEN tokens，没有 assistant-ui 默认主题的残留；
  浏览器测量断言主色与圆角，而不是“看起来差不多”。
- 断网/重启后从 `seq` 续传不缺不重；审批在刷新后仍可答（与 ADR-003 同一套断言）。
- 构建产物可由 Flask 直接服务，桌面三系统启动无 Node 依赖。
- 迁移在 `/ai2` 预览内完成；parity 全绿后一次性切换并删除旧 `ai/*.js`，不长期并存两套 AI 前端。
