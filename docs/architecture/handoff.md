# 交接：当前状态与未完成项

本文件只回答“今天在哪里、下一步做什么”。规则见 [`AGENTS.md`](../../AGENTS.md)，代码地图见
[`docs/ARCHITECTURE.md`](../ARCHITECTURE.md)，决策见 [ADR-001](ADR-001-kernel-replacement.md) 至
[ADR-007](ADR-007-frontend-reuse.md)。历史迁移日志不保留在这里。

## 1. 现状

- **产品形态**：本地桌面的通用学术 Agent（ADR-008）——一句话任务 → 可交付物，内置采析绘的采集、
  清洗、分析、图表、文献计量与 LaTeX/PDF 能力；不做云主机/多端同步/云浏览器/SSH GPU。
- **接入形态**：能力即操作（ADR-009）——同一份清单投影为 MCP / CLI / OpenAPI / SDK / 技能；外部
  Agent（ChatGPT 网页经用户隧道、Codex、WorkBuddy、Kimi、DeepSeek Harness、Claude）与本机画布共用
  同一服务层；设计见 [`universal-access.md`](universal-access.md)。
- **Agent 引擎**：`backend/ai_host/harness/` 是唯一运行时（LangGraph 1.2 + Deep Agents 0.7，ADR-006）。
  旧 `agent_workspace` wheel、`vendor/` 产物、import 与回滚开关全部删除；只有这一条路径。
- **存储**：`backend/ai_host/store/` 是内联 MIT 存储，沿用 `<account>/ai_workspace/ai.db`；LangGraph
  checkpointer 在 `<account>/harness/checkpoints.sqlite`。历史会话零迁移。
- **领域层**：`backend/ai/`（工具、技能、产物、校验、供应商目录、上下文）；HTTP/SSE 表面是
  `backend/api/ai_workspace.py`（`/api/ai/ws`）。域层不 import 引擎（`test_agent_engine_boundary.py`）。
- **AI 前端**：仍是 `backend/static/js/ai/` 的 24 个手写模块、6,165 行；assistant-ui 切换尚未开始（ADR-007）。
- **验证基线（2026-12-04）**：fast `12,672 passed / 7 skipped`，10:45；`ruff check`/`format --check` 干净，
  product 与 tests 两个 pylint tier 均 `10.00/10`；`doctor.py --all` 全绿；独立数据根冒烟 10 个端点 200。

## 2. P11 未完成

- **请求字段对齐**：`ChatRequest` 的 `references` 已接进 harness；`thinking`、`web_search`、`agent_mode`
  仍未逐项消费。换前端前必须实现或按名拒绝，不能静默忽略。
- **10 题任务完成率评测**：允许 1–3 步，完成率 ≥ 8/10。P0 的单步路由指标已判失效（它测的是路由层，
  不是 agent 循环），不再作为门禁。
- **桌面打包实测**：Windows/macOS 构建后冷启动 + AI 冒烟；本地快测不覆盖。
- **AI 面板切换**：`ai_ui/` 只是 4 个文件的 Vite/React 原型（仅文本流式），没有 Flask 路由、构建产物、
  工具卡/审批/产物/续传，也没有 OMM-ZEN 主题。

## 3. 已知接缝

- **工具上下文**：`HarnessRunner` 每轮绑定 `account/provider/model/api_key/dataset_id/run_id`，产品工具的
  `ctx` 回退值因此可用；不在请求里的字段不会凭空出现。
- **审批**：`request_approval` 是控制工具，暂停经 LangGraph `interrupt`，答案作为同一次调用的结果返回；
  引擎不记忆授权，每次重新问。
- **技能**：显式选择的技能正文钉进本轮（`HarnessWorkspace._pinned_skills`）；未知 id 按名拒绝。
- **取消**：`HarnessRunner.stop()` 在下一个流式块返回 `paused`；没有硬 cancel。
- **同一会话的并发回合**：`turn_inbox` 的存储与读取方法存在，但 `HarnessService.turn` 尚未把第二条消息
  排队；当前会直接开始新一轮。接回邮箱之前，不要在前端承诺“排队”。
- **上下文**：`HarnessPolicy` 从设置读 7 个旋钮，`0` 保留原义（温度 0、工具结果 0=不限）。

## 4. 下一批（按顺序）

1. 对齐 `thinking` / `web_search` / `agent_mode`，或对不支持的组合按名拒绝。
2. 建 10 题任务评测并记录结果；不达标先改工具描述，再考虑路由适配器。
3. assistant-ui 岛：Vite 构建 → `/api/ai/ws` 事件适配 → OMM-ZEN 主题 → 功能/视觉 parity → 删除旧 `ai/*.js`。
4. P12 通用接入：操作清单 + `cixi` CLI + stdio MCP + 五种宿主包已落地；`.cixi/` 项目目录与 workflow
   revision 已可用。下一步把画布改为读写项目文件、写操作审批，再在真实 Codex/WorkBuddy 里安装跑通。
5. 桌面打包实测（Windows 与 macOS）。
