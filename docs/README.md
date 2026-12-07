# 文档索引

根目录的 [`README.md`](../README.md) 面向使用者；本页按主题列出其余文档。规则文件是
[`AGENTS.md`](../AGENTS.md)，代码地图是 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

## 架构与决策

- [`ARCHITECTURE.md`](ARCHITECTURE.md)：今天的模块图与依赖方向
- [`architecture/README.md`](architecture/README.md)：目标契约、阅读顺序与长期原则
- ADR：[001 内核替换](architecture/ADR-001-kernel-replacement.md) ·
  [002 能力清单](architecture/ADR-002-capability-manifest.md) ·
  [003 持久状态](architecture/ADR-003-durable-state.md) ·
  [004 上下文/产物/会话](architecture/ADR-004-ai-context-artifacts-sessions.md) ·
  [005 表格分片](architecture/ADR-005-table-splitting.md) ·
  [006 Agent 引擎](architecture/ADR-006-agent-engine-adoption.md) ·
  [007 前端复用](architecture/ADR-007-frontend-reuse.md) ·
  [008 桌面通用学术 Agent](architecture/ADR-008-desktop-general-agent.md) ·
  [009 能力即操作](architecture/ADR-009-operation-first-universal-access.md) ·
  [010 面板即插件](architecture/ADR-010-panels-as-plugins.md)
- [`architecture/panels-plan.md`](architecture/panels-plan.md)：面板插件化与工作区重写（P13 实施计划）
- [`architecture/universal-access.md`](architecture/universal-access.md)：MCP/CLI/OpenAPI 与宿主接入矩阵
- [`architecture/capabilities-kernel.md`](architecture/capabilities-kernel.md)：清单、注册表与生成门禁
- [`architecture/handoff.md`](architecture/handoff.md)：当前状态与下一批工作
- [`architecture/rewrite-plan.md`](architecture/rewrite-plan.md)：已确认决策与剩余项
- [`cleanliness.md`](cleanliness.md)：提交前必须为零的量化整洁标准

## 规则与开发

- [`agent_practices.md`](agent_practices.md)：每条硬规则背后的原因与证据
- [`development.md`](development.md)：目录结构、测试分层、调试与排障
- [`best_practices.md`](best_practices.md)：代码阅读顺序、扩展点选择与反模式
- [`frontend_modules.md`](frontend_modules.md)：无构建前端的模块划分与加载顺序

## 功能

- AI 工作区：[`ai_workspace.md`](ai_workspace.md)（供应商、外部 Agent、工具、技能、会话、上下文、产物）
- 采集：[`collection.md`](collection.md)（平台、模式、字段、选项）与
  [`crawler_rules.md`](crawler_rules.md)（采集端硬规则）
- 采集测量：[`crawler_notes.md`](crawler_notes.md)（每次真站测量与结论）
- 账号与出口：[`account_pool.md`](account_pool.md)
- 工作流：[`workflow.md`](workflow.md)（画布、运行、续跑、节点类型）
- 分析：[`analysis.md`](analysis.md)（清洗、统计、主题、情感、图表契约）
- 质性编码：[`qualitative_coding.md`](qualitative_coding.md)
- MCP：[`mcp.md`](mcp.md)
- HTTP 端点：[`api.md`](api.md)；配置：[`config.md`](config.md)

## 模型

- [`models.md`](models.md)：本地模型目录与数据选择
- [`model_bench.md`](model_bench.md)：基准与取舍
- [`why_finetuned_bert.md`](why_finetuned_bert.md)：微调 BERT 的理由与边界
- [`tendency_model_comparison.md`](tendency_model_comparison.md)：倾向模型对比

## 图表与可视化

- [`zenviz-core.md`](zenviz-core.md)：Chart Studio 的生成源与构建流程

## 能力目录

- [`capabilities/index.md`](capabilities/index.md)：节点、算子、图表、平台与技能的总入口

## 测试

- [`testing/performance.md`](testing/performance.md)：fast tier 的预算与实测
- [`testing/mutation.md`](testing/mutation.md)：变异扫描的读法与盲区
- [`testing/value-inventory.md`](testing/value-inventory.md)：每个测试文件的用例/断言/跳过

## 安装、发布与手册

- [`installer.md`](installer.md)：安装器、组件与服务
- [`release.md`](release.md)：版本、三系统构建与发布清单
- [`live_test_plan.md`](live_test_plan.md)：真站验收计划
- [`manual/`](manual/)：图文使用手册
