# ADR-009：能力即操作，所有宿主共用一套协议

- 状态：**已确认（2026-12-04）**
- 决策者：项目所有者
- 相关：[ADR-006](ADR-006-agent-engine-adoption.md)（内置引擎）、[ADR-007](ADR-007-frontend-reuse.md)（前端）、
  [ADR-008](ADR-008-desktop-general-agent.md)（产品形态）、[通用接入设计](universal-access.md)

## 背景

采析绘已经有一套能力清单（节点、算子、图表、平台）和一个内置 Agent。用户要求它不仅能被自己的
Agent 调用，还能以插件/连接器的形式接入 **ChatGPT 网页、Codex、DeepSeek Harness、Kimi、WorkBuddy**
等外部 Agent；同时保留人工使用的可视化画布。也就是说，能力必须有一个**与宿主无关的调用面**，
而不是只存在于 Flask 路由或内置 Agent 的工具表里。

2026 年的生态已经收敛出一个共同点：**MCP（Model Context Protocol）是所有主流 Agent 的工具接入协议**。
ChatGPT 网页用远程 MCP（public HTTPS `/mcp` 或 Secure MCP Tunnel），Codex 用 stdio/Streamable HTTP +
`AGENTS.md` + `.agents/skills`，WorkBuddy 用 MCP + `SKILL.md` + Connector 包，Kimi 用 MCP + 插件 +
Skills，DeepSeek Harness 用 MCP 客户端插件。CLI 也被 WorkBuddy/Codex/Kimi 当作一等接入方式。

如果继续把能力写进 `api/ai_workspace.py` 的工具表，每接一个宿主就要复制一遍描述、参数、权限与错误
语义——这正是要避免的“第二份事实”。

## 决策

**能力即操作（Operation），一次声明，四种投影。**

1. 每个可被外部调用的能力声明为一条 **Operation Manifest**：`id`、`kind`、`title`、`description`、
   输入/输出 JSON Schema、权限、是否只读/幂等/破坏性、成本、所需会话/模型/浏览器、示例、拒绝码、
   人工 UI 提示。清单只依赖标准库与内核（保持现有 `capabilities_kernel` 的约束）。
2. 同一份清单投影为：
   - **MCP server**：tools / resources / prompts（stdio + Streamable HTTP）；
   - **CLI**：`cixi <group> <verb>`，全部支持 `--json`；
   - **OpenAPI 3.1**：给 GPT Actions、企业内部 Agent、任意 HTTP 客户端；
   - **SDK / 前端类型 / 技能文档**：Python 与 TypeScript 生成物。
3. **项目目录是唯一状态**：`.cixi/` 下的 project、datasets、workflows、runs、exports、agent 会话与产物；
   SQLite 只是索引/运行记录。内置 Agent、外部 Agent、CLI、画布都读写同一份文件与同一套操作。
4. **MCP 是外部接入的首选面**；CLI 是本地与脚本面；OpenAPI 是兜底面；assistant-ui 岛是产品 UI 面。
5. **本地优先，桥接可选**：核心不依赖云。ChatGPT 网页需要公网 HTTPS，使用 OpenAI Secure MCP Tunnel
   或用户自己的隧道把**本机** MCP 暴露给它；我们不运营云主机。WorkBuddy/Codex/Kimi/DSH 直接跑本机
   stdio，无需任何服务器。
6. **权限按调用方收敛**：CLI 本机全权但危险操作需 `--yes`；MCP 写工具带 `destructiveHint` 并在宿主
   不支持审批时提供 `request_approval` 工具；HTTP 需要 bearer token；每次调用写审计行。
7. **技能是教学层**：一个 `skills/` 源，导出为 Codex/Kimi/WorkBuddy/Claude/ChatGPT 的目录格式；
   技能只描述“何时用、怎么调 CLI/MCP、边界与拒绝”，不复制参数表。

## 为什么不是别的方案

- **只做内置 Agent 的工具表**：每个宿主都要复制一份，无法被 ChatGPT/Codex 直接调用。
- **只做 OpenAPI**：ChatGPT 网页、Codex、WorkBuddy、Kimi 的原生接入都是 MCP；OpenAPI 只能当兜底。
- **只做 CLI**：WorkBuddy/Kimi 支持 CLI 连接器，但 ChatGPT 网页与 Codex 的推荐面是 MCP；CLI 作为
  第二投影更稳。
- **把画布当唯一状态**：AI 无法在没有 UI 的情况下编辑；CLI/MCP 需要一个无头项目目录。
- **为每个宿主写一套插件代码**：宿主格式在变；从一份清单生成 bundle，升级只改生成器。

## 后果

- `capabilities_kernel` 从“节点/算子/图表/平台清单”扩展为“操作清单 + 投影器”；旧清单成为操作清单的
  一种 kind，不另起一套。
- 新目录：`backend/capabilities_kernel/operations/`（或 `operations.py` 注册表）、`backend/surfaces/`
  （mcp/cli/openapi/bundles）。Flask 路由与内置 Agent 工具都改为调用同一服务层。
- 工具数量收敛：外部面按“用户任务”分组（约 25 个），而不是把 57 个内部工具原样暴露；内部工具仍可
  全量存在，操作清单决定哪些投影到外部。
- 每个操作必须有：只读/写入标注、稳定的错误码、分页/上限、`--dry-run`（写入类）、示例。
- 画布仍是人用的第一界面，但它是项目文件的编辑器/查看器；保存时使用 revision 做乐观并发。
- ChatGPT 网页的可用性取决于用户是否运行隧道；这是明确的部署前置，不是隐藏依赖。

## 验收

- 同一操作在 CLI、MCP、OpenAPI 三个面的名称、参数、错误码一致（生成物对比测试）。
- WorkBuddy 通过 `connector-meta.json` + `mcp.json` + Skills 安装后，能用自然语言完成一次
  “导入数据 → 分析 → 出图”；Codex 通过 `.agents/skills` + `codex mcp add` 完成同一任务。
- ChatGPT 网页通过 Secure MCP Tunnel 连接本机 MCP，只读工具可用；写工具触发审批。
- 画布保存与 CLI 修改同一工作流时，revision 冲突按名拒绝并可合并。
- 没有第二份工具描述、第二套项目状态、第二套权限表。

## 修订

- **2026-12：AI 会话不随项目文件走**（[`rewrite-plan.md`](rewrite-plan.md) 决策 16）。决策第 3 条把
  “agent 会话”列进了 `.cixi/`；实现时改成：`ai.db` 留在账号，会话记下当时的项目根，面板与会话列表按
  当前项目过滤，跨项目继续按名拒绝（`conversation.otherProject`）。理由：项目目录会被压缩、发给合作者
  或交给外部 Agent，而聊天记录是个人数据，不应随工作产物一起流出去。
