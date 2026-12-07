# 架构（工作文档）

本目录保存**目标契约、决策与验收门禁**；今天的代码形状以 [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md)
为准。与 ADR 冲突的改动必须先写成决策，不能默默绕过。

## 先读什么

每次会话第一步：本文件 → ADR-001/002/003 → ADR-004/005 → ADR-006/007 → [handoff](handoff.md) →
[rewrite-plan](rewrite-plan.md) 的未勾选项。代码可能有意落后于契约。

1. [ADR-001：内核替换，而不是推倒重来](ADR-001-kernel-replacement.md)
2. [ADR-002：能力清单（Manifest）与完整性门禁](ADR-002-capability-manifest.md)
3. [ADR-003：持久状态机与中断恢复](ADR-003-durable-state.md)
4. [ADR-004：AI 上下文、产物分组与会话执行](ADR-004-ai-context-artifacts-sessions.md)
5. [ADR-005：表格分割采用分片列](ADR-005-table-splitting.md)
6. [ADR-006：Agent 引擎交给成熟框架](ADR-006-agent-engine-adoption.md)（现行引擎：LangGraph + Deep Agents）
7. [ADR-007：Agent 界面复用成熟组件](ADR-007-frontend-reuse.md)（现行前端：assistant-ui Elements + 自有 SSE）
8. [ADR-008：本地桌面通用学术 Agent](ADR-008-desktop-general-agent.md)（产品形态：不做云主机/多端/云浏览器）
9. [ADR-009：能力即操作，所有宿主共用一套协议](ADR-009-operation-first-universal-access.md)
   / [通用接入与无头核心](universal-access.md)（MCP/CLI/OpenAPI 与宿主矩阵）
10. [ADR-010：面板即插件，两个宿主共用一份目录](ADR-010-panels-as-plugins.md)
    / [面板插件化实施计划](panels-plan.md)（P13，已确认未开始）
11. [能力内核](capabilities-kernel.md)：清单、注册表、全量迁移与生成门禁
12. [交接](handoff.md)：今天的位置与下一批工作
13. [实施计划](rewrite-plan.md)：已确认决策与 P11/P12/P13 剩余项
14. [项目整洁标准](../cleanliness.md)：提交前必须为零的量化检查

## 十条长期原则

1. **Contract-first，不是 code-first**：先声明能力、参数、端口、权限、版本。
2. **Generate，不是 duplicate**：同一事实只写一次；生成物有 freshness 门禁。
3. **Durable，不是 in-memory**：运行、回合、中断、配方都有持久状态与恢复路径。
4. **Asset-centric，不是 task-centric**：节点输出是有身份的资产，支持血缘、增量、缓存、契约。
5. **Capability-based security**：每个工具/插件声明权限，策略引擎按账号/会话/模式授权。
6. **Progressive disclosure**：技能/工具/文档分层加载，每轮有预算。
7. **Version everything**：manifest/API/数据 schema 都有版本和弃用窗口。
8. **Observe everything**：trace/metrics/audit 默认开启，内容默认脱敏。
9. **复用成熟的 UI 组件**：AI 工作区用 assistant-ui Elements（自有 SSE，ADR-007，构建产物由
   `/assistant/island.js|css` 挂载）；其余面板仍是零构建 custom elements + design tokens + 渐进增强，
   按痛点逐批迁移，不一次性重写。
10. **Local-first，cloud-refusable by name**：本地能力默认可用；云端按名拒绝并隐藏入口。

## 状态

- 当前阶段：**P11 AI 引擎替换收口（前端已切换）+ P12 通用接入已落地主干**。引擎是 LangGraph 1.2 +
  Deep Agents 0.7，旧引擎与 `vendor/` 已删除；AI 面板已是 assistant-ui 岛（ADR-007）；
  **P13 面板插件化已确认、未开始**：AI 工作区 10 个面、经典页底部 11 个面与 5 个新面板将迁入
  同一份面板契约（ADR-010 / [panels-plan](panels-plan.md)）。剩余项见
  [rewrite-plan](rewrite-plan.md) 与 [handoff](handoff.md)。
- 已确认的方向决策见 [rewrite-plan 的决策表](rewrite-plan.md#已确认的决策)。
- 一个勾选项只有在“代码 + 测试 + 文档/技能 + 门禁 + 收口”全部通过后才能打勾。
