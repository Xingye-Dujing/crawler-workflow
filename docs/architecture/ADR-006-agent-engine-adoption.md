# ADR-006：Agent 引擎交给成熟框架，采析绘只保留领域层

- 状态：**已确认并落地（2026-12-04）**；剩余收口项见 [rewrite-plan.md](rewrite-plan.md) 的 P11
- 决策者：项目所有者 + 架构实施
- 相关：[ADR-003](ADR-003-durable-state.md)（持久状态）、[ADR-007](ADR-007-frontend-reuse.md)（前端与协议）

## 背景

AI 工作区的引擎曾由本项目自研、独立仓库、以 wheel 钉版引入，本仓库只做领域翻译。它兑现了 ADR-003
的全部要求：轮次状态机、后台 runner、事件序号与断线续传、pending call 跨重启、审批与提问、技能与工具
注册、多供应商。代价是这套引擎由项目自己维护：轮次状态机、上下文预算、工具路由、审批策略、供应商传输、
SQLite 存储、Flask 适配，每一层都要随需求演进而改。

用户明确要求**不再维护 Agent 框架本身**，改用成熟开源实现，并要一个“本地、可读写文件、可执行命令、
有会话与权限、能挂工具”的产品级 harness，而不是一个只会调工具的循环。

约束（全部来自现有架构，不可协商）：

1. Python、Windows 桌面打包（PyInstaller）、Flask 单 Web 表面、零构建后端。
2. 本地优先：Ollama 本地模型（qwen3.5:4b 级）、DeepSeek、OpenRouter、OpenAI 兼容网关；无云端控制面。
3. SQLite 持久状态，关闭面板/刷新/重启后待答问题仍可回答（ADR-003）。
4. 领域工具、技能、产物校验/预览、数据集行授权、监控、Python 脚本运行时必须保留。
5. 许可证必须允许闭源分发与本地部署。

## 决策

采用 **LangGraph 1.2 + Deep Agents 0.7** 作为唯一 Agent 运行时与 harness：

- **LangGraph** 提供图执行、持久 checkpointer（SQLite）、`interrupt()` / `Command(resume=)`、流式事件。
- **Deep Agents**（`create_deep_agent`）提供现成 harness：虚拟文件系统、技能渐进披露、子代理、上下文压缩、
  `AGENTS.md` 记忆、`interrupt_on` 审批、文件权限；模型无关，Ollama 与 OpenAI 兼容端点同一套接口。
- 采析绘保留 `backend/ai/`（工具、技能、产物、校验、领域服务）与 `backend/api/ai_workspace.py`（HTTP/SSE
  表面），`backend/ai_host/` 是 Deep Agents 适配层。
- **删除**旧 wheel 与对它的全部 import；不保留双引擎，也没有回滚开关。

## 为什么是这一套

- 五条硬约束里，LangGraph 是唯一同时满足“持久化 + 跨进程中断恢复 + 纯 Python + MIT + 可嵌 Flask”的底座。
- Deep Agents 把“harness”这一层也做完了，且与采析绘现有概念几乎一一对应：`SKILL.md` 对应技能，
  `metadata.include_tools` 对应技能的工具白名单，`pinned_skills` 对应 `@` 提及，`FilesystemPermission`
  对应导出目录边界，`interrupt_on` 对应审批。这不是“套一个通用框架”，而是“把已有声明换成标准声明”。
- 引擎边界只有 `ai_host/`；域层（`ai/`、`services/`、`nodes/`、`engine/`）保持引擎无关，
  由 `tests/unit/gates/test_agent_engine_boundary.py` 钉住。

## 后果（必须接受的代价）

- 依赖变重：`langchain` + `langgraph` + `deepagents`（并硬依赖 `langchain-anthropic`、
  `langchain-google-genai`、`langsmith`）。桌面包体积与冷启动需要实测；未使用的供应商包在打包时排除。
- Deep Agents 是 0.x（PyPI classifier 为 Beta），API 会变。必须钉死版本，且只在 `ai_host/` 内 import；
  升级视为一次独立变更，跑完整 harness 套件。
- 引擎不再由我们修 bug：遇到框架缺陷只能绕过、等上游或换层实现。`ai_host/` 必须自带回归用例，
  不能让产品行为只由框架测试覆盖。
- LangSmith 默认关闭（`LANGSMITH_TRACING=false`，不配置 key），否则本地数据会外发；这一条进打包门禁。
- 自研引擎里为中文小模型调过的启发式（工具预算、BM25、技能地板）被删除；若 4B 模型回归不达标，
  降级方案是 `create_agent` + 自选 middleware，而不是恢复自研引擎。

## 被否决的替代方案

- **Pydantic AI**：类型系统与代码质量最好，但持久执行依赖 Temporal / AWS Lambda，纯本地 SQLite 场景要自建
  “停表 + 重开一轮”，轮次身份会断；且没有现成 harness。
- **OpenAI Agents SDK**：`RunState` 可序列化、可跨进程恢复，审批 API 完整；但 OpenAI 优先、默认上报 trace、
  0.x 且迭代快，本地 sandbox 在 Windows 上缺失。与“本地优先、可离线”冲突。
- **Claude Agent SDK**：最接近目标形态，但受 Anthropic 商业条款约束、只接 Anthropic 系模型，Ollama 无解。
  只作为设计参考。
- **Goose / oi-kit + ACP**：产品形态最像目标，但 Rust 二进制，等于在 Python 桌面应用里再养一个进程与协议；
  产物、画布、审批语义要全部改写成 MCP 工具。
- **Agno / AgentOS**：想拥有应用（FastAPI + 自己的 UI），与 Flask 单表面冲突；版本迭代破坏性大。
- **Google ADK / Strands / Microsoft Agent Framework**：分别绑 Gemini、AWS、Azure 生态，本地模型支持较弱。
- **CrewAI / smolagents / AutoGen**：角色编排、极简代码代理或已归档，持久化与审批都要自建。
- **Vercel AI SDK**：TypeScript 前端库，不能做 Python 后端运行时；只借它的消息流与 `needsApproval` 语义
  作为 wire protocol 参考。

## 验收

- 旧引擎零引用；`test_agent_engine_boundary.py` 只允许 `ai_host/` import 引擎。
- 待答问题跨重启可答、SSE 断线按 `seq` 续传不缺不重、同一 `tool_use` 不重复执行。
- 引擎依赖由 CI 真装并跑 harness 套件；桌面包可答一轮。
- 回滚：不保留双引擎。回滚是一次代码 revert，不是运行时开关。
