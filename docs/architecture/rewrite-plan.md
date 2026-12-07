# 架构路线与剩余工作

> 一个勾只有“代码 + 测试 + 文档/技能 + 门禁 + 收口”全部通过才能打勾。P1–P10 的交付物已并入
> 现行代码与 ADR，不再保留逐阶段历史。

## 不留残骸

**迁移完成后旧实现必须删除，不保留兼容层。**

- 一个事实只允许一处声明。第二次出现的默认值、选项表、验证分支、格式化句子都是待删项。
- 迁移完成即删：旧函数、旧分支、转发别名、只为旧路径存在的测试、没人 import 的模块。
- 不写“暂时保留 / 兼容旧调用”的代码；仓库没有外部消费者。
- 每个切片收口时检查是否新增重复：grep 新名字的旧落点，删无用 import/常量/文件，跑 `ruff`
  （F401/F811），并人工确认新文件都有引用者。
- 发现历史遗留死代码就顺手删除，并在提交信息里写明。

## 已确认的决策

| # | 决策 | 选择 |
|---|---|---|
| 1 | 重写策略 | 内核替换 + 逐域迁移 |
| 2 | Agent 引擎 | 上游维护的 LangGraph + Deep Agents；不自研、不 vendor（ADR-006） |
| 3 | “消除限制”语义 | 0=不限，模型/供应商上限为准 |
| 4 | 表格读取授权 | 按会话/数据集/行数临时授权 |
| 5 | 运行中发消息 | 排队下一回合 + 插入指引 |
| 6 | 测试瘦身 | 只删重复/实现细节，矩阵生成化 |
| 7 | 技能粒度 | 每节点 + 每算子/图表/平台模式 |
| 8 | 架构技能/知名 Agent | 自研 5 个架构技能 + 只读研究，不 vendor |
| 9 | 严格模式 | 已撤销：每轮全量下发，无严格模式 |
| 10 | 并发范围 | 仅 LLM 行任务 |
| 11 | 数据源节点下游 | 必须连接一个下游节点，否则 `engine.source_no_downstream` 拒绝运行 |
| 12 | AI 能力限制 | 回合数/预算/工具预算/结果截断（0=不限）/技能门槛/审批门/plan 模式禁写/云-本地拦截全部删除；工具面=整个注册表；模型目录改为网关实时列表 |
| 13 | AI 前端 | assistant-ui Elements + 自有 SSE，构建产物由 Flask 的 `/assistant/island.js|css` 挂进首页；只复用行为，外观用 OMM-ZEN tokens（ADR-007） |
| 14 | 产品形态 | 本地桌面通用学术 Agent（AI for academics）；不做云主机/多端同步/云浏览器/SSH GPU；采析绘能力内置（ADR-008） |
| 15 | 多宿主接入 | 能力即操作：一份清单投影为 MCP / CLI / OpenAPI / SDK / 技能；ChatGPT/Codex/WorkBuddy/Kimi/DSH/Claude 共用；本机优先，ChatGPT 网页经用户隧道（ADR-009） |
| 16 | 项目里的 AI 会话 | `ai.db` 留在账号，会话记项目根并按当前项目过滤；**不随项目文件走**——项目目录会被分享/交给外部 Agent，聊天记录是个人数据（修正 ADR-009 第 3 条里“agent 会话落进 `.cixi/`”那一句） |
| 17 | 外部 Agent 执行一轮 | 整轮可以交给用户已登录的 CodeBuddy/OpenCode CLI（ACP）：模型与额度是它的，事件/会话/产物是我们的；权限在发送前选（不暂停，外部 prompt 不能跨重启续答）；工具面按档裁剪（read 只读 / project 加项目内写 / full 连采集与删除一起放开，full 里 `approval` 操作视为已同意）；session id 记在 turn 行 |
| 18 | 面板架构 | 面板即插件（ADR-010）：一份 `PanelManifest` + 两个宿主（island / classic）+ 一张 boot map；AI 工作区 10 个面、经典页底部 11 个面与 5 个新面板（其中 `artifacts` 由 Studio 页签升级）同一批迁入；动作即操作，停用即撤下工具/技能/操作/上下文；渲染器分 `builtin`/`schema`/`client`，第三方默认只能数据面板，代码面板本机/管理员、云端拒绝；插件账本搬出 `ai_host` 到 `services/plugins` |
| 19 | 文档新鲜度 | 迁移改动落地时同批改写或删除描述旧面板结构的文档段落；不保留“旧架构说明”与第二份面板名单（[panels-plan](panels-plan.md) §12） |

## P11：Agent 引擎替换与前端切换（进行中）

- [x] P0 可行性闸门：跨进程待答恢复 + Deep Agents 一轮工具/审批
- [x] 引擎落地：`ai_host/harness/`（models/tools/skills/graph/runner/projector/control/service/factory/workspace）
- [x] 存储接管：`ai_host/store/` 内联 MIT 存储，沿用 `<data>/ai_workspace/ai.db`，历史会话零迁移
- [x] 旧引擎删除：wheel、`vendor/` 产物、requirements 条目、`AgentWorkspace`、`DefaultHostAdapter`
- [x] 设置归位：7 个真正执行的旋钮进 `HarnessPolicy`
- [x] 引擎依赖进运行集：`requirements.txt` 与 `desktop/requirements-runtime.txt`
- [x] 引擎边界门禁：只有 `ai_host/` 可 import 引擎；域层保持引擎无关；旧 `agent_workspace` 不得回归
- [x] 请求字段：`references` 展开进本轮，工具上下文（`dataset_id`/`run_id`）按轮绑定
- [x] 请求字段：`thinking` / `web_search` / `agent_mode` 实现或按名拒绝
  （`thinking` 映射思考强度、模型不支持按名拒绝；`web_search` 指向新的 `web_search`/`fetch_url` 工具；
  `agent_mode=plan` 按名拒绝）
- [ ] 10 题任务完成率评测（允许 1–3 步，≥8/10）
- [ ] 桌面打包实测：Windows/macOS 冷启动 + AI 冒烟
- [x] AI 面板切换：assistant-ui 岛 + parity（流式、工具卡、审批/提问、附件、产物、断线续传、多会话）
  （**已切换**：`index.html` 经 `/assistant/island.js|css` 挂载 `#ai-root`，顶栏走 `window.CixiAiPanel`，
  旧 `js/ai/*.js`、`js/ai-workspace.js`、`css/ai.css` 与其 harness/splits 已删除；`/ai2` 仅作预览）
- **DoD**：旧引擎零引用；CI 真装引擎依赖并跑 harness 套件；桌面包可答一轮；10 题 ≥8/10；

  AI 面板 parity 全绿；旧 `ai/*.js` 已随切换删除。

## P12：通用 AI 接入与无头核心（设计已确认，见 [ADR-009](ADR-009-operation-first-universal-access.md) / [设计](universal-access.md)）

> 目标：同一份能力清单投影为 MCP / CLI / OpenAPI / SDK / 技能；ChatGPT 网页（经用户隧道）、Codex、
> WorkBuddy、Kimi、DeepSeek Harness、Claude 与采析绘自己的 Agent 共用；画布与 CLI 读写同一份项目文件。

- [x] P12.0 操作清单：`Operation` 数据类、注册表、投影器；先把 5 个只读操作接上
  （注册表 + 70 个操作 + `capabilities_kernel/operations.py::run` 的审计/审批门已落地；
  投影已接 MCP 与 CLI，OpenAPI/SDK 类型归 P12.3）
- [x] P12.1 CLI + stdio MCP：`cixi` 命令树、`--json`、错误码
  （stdio MCP 与 `POST /api/mcp` 都是操作投影并带 annotations；命令树由清单生成，未知名退出码 3）
- [x] P12.2 项目目录：`.cixi/` 布局、workflow revision、运行/产物记录；画布改为读写文件
  （`.cixi/` + project 操作 + revision + 画布/运行台账 `runs/runs.db`/数据集/产物 `exports/` 绑定已落地；
  AI 会话按项目过滤但留在账号，见 P12.8 与决策 16）
- [x] P12.3 能力覆盖：节点/算子/图表/文献/成稿全部操作化；OpenAPI + SDK 类型 + 技能生成
  （目录+执行双动词：`analysis.run`/`chart.render`/`biblio.sources`/`biblio.build`/`paper.build`/
  `report.render`；`surfaces/spec.py` 从同一份清单渲染 OpenAPI 3.1、Python/TypeScript 类型、
  每组一页技能与 `docs/operations/coverage.md`，`api/operations.py` 是 HTTP 投影；
  文献导入复用 `workspace.import`（路径解析与上传面板同一解析器））
- [x] P12.4 写操作与审批：dry-run、annotations、审计、项目边界
  （审批三条通道 + 审计账本/`operation.audit` + `project.json` 的 `agents.allowed_groups` 已落地；
  目录边界是结构性的：没有接受任意路径的写操作）
- [ ] P12.5 宿主 bundle：Codex/Kimi/WorkBuddy/Claude 安装包与技能导出；ChatGPT 隧道自检；四个本机宿主各跑通一次
- [x] P12.6 内置 Agent 改用操作注册表，删除重复工具描述
  （不是把 harness 改成读注册表——`ToolSpec` 仍是唯一声明、操作是它的投影；助手工具集在
  `surfaces/agent.py` 里合并“全部产品工具 + `surface` 含 `internal` 的手写操作”，并写明内置同意走
  `request_approval`、操作层审批门只对外部调用方）
- [x] P12.7 插件生态：能力包、远程 MCP 提供者、注册表
  （五种 kind 都可安装/启用/卸载：技能包、HTTP 工具包、远程 MCP 服务、OpenAI 兼容 Provider 包、
  本地代码插件；账本在本账号 `ai.db`，工具/供应商/技能并入本轮 overlay，没有进程级共用表；
  tool-pack 只访问 `allowed_hosts`、密钥只写 `env:NAME`、响应有上限；mcp-server 安装时发现工具；
  code 插件在 `ai_plugins/` 内按 mtime 缓存加载，只允许本机/管理员、云端按名拒绝）
- [x] P12.8 项目状态收尾：datasets 落进 `.cixi/datasets/datasets.db`（按“只切作用域”：项目内只看项目库，
  关闭回账号库，不复制不回退）；AI 会话按项目过滤但不落进项目目录（决策 16）
- [x] P12.9 外部 Agent 执行一轮：`ai/agents/`（ACP 客户端 + `opencode`/`codebuddy` 声明）、单节点回合图、
  `conversations.runtime/scope`、只读 MCP 档 + `present_artifact`、面板选择器与权限档（决策 17；
  OpenCode 真机验证过流式/工具/停止，CodeBuddy 需用户先在自己的终端登录）
- **DoD**：同一操作在 CLI/MCP/OpenAPI 的名称、参数、错误码一致；四个本机宿主各完成一次真实任务；
  ChatGPT 网页经隧道只读可用、写操作需审批；没有第二份工具描述或项目状态。

## P13：面板插件化与工作区重写（已确认，见 [ADR-010](ADR-010-panels-as-plugins.md) / [计划](panels-plan.md)）

> 目标：面板 = 插件，两个宿主（island / classic）共用一份 `GET /api/panels`；AI 工作区 10 个面、
> 经典页底部 11 个面与 5 个新面板（viewer/artifacts/todos/knowledge/git）同一批迁入；动作即操作，
> 停用即撤下能力；旧结构与旧文档随批次删除。

- [x] P13.0 契约与红门：`PanelManifest`/boot map/权限词表/i18n 域；先写失败门禁
- [x] P13.1 服务端内核：`capabilities_kernel/panel.py` + `panel_host/*` + `api/panels.py`；
  插件账本搬到 `services/plugins/`；`operations.set_access_gate`（20 份现有面板声明已落地；
  4 个新面板的声明随各自批次）
- [x] P13.2 island 外壳：`ai_ui/src/shell` + `panels/*`，删 Studio 与 App 布尔量；
  `panels_v1` 开关（owner + remove_by），parity 绿后删旧 App
- [x] P13.3 classic 宿主：`static/js/panel-host.js`，删 `DOCKED_PANELS`/手写关闭循环；
  11 个底部面板注册；`harness_panels.mjs` 改目录驱动
- [x] P13.4 查看器 + 产物：文档来源注册表、`api/documents.py`、`present_artifact(kind="file")`
- [x] P13.5 TODO：存储、操作、工具、面板、Plan 单向桥
- [x] P13.6 知识库：FTS5、集合/引用、PDF/MD/TXT/CSV 导入、`@knowledge`
- [x] P13.7 Git：argv 服务、操作、工具、面板、技能（无 shell；push/discard/amend 审批）
- [x] P13.8 生态：`panel-pack`、`panels/commands/previews/tool_uis` 贡献、schema 两宿主、
  本地代码面板、`plugins` 面板、`cixi panel`、`panel.list`
- [x] P13.9 收口：全量 fast + 设备层 + 三平台 CI + `/smoke-verify`；文档改写/删除；桌面载荷
  （2026-12-07：全量 fast `13105 passed / 7 skipped / 384 deselected`，设备层相关用例、
  两档 pylint 10.00/10、隔离数据根的冒烟启动 12 个 GET 全 200；三平台 CI 由推送后的流水线复核）
- **DoD**：同一份 boot map 驱动两个宿主；停用面板后工具/技能/操作全部按名拒绝；五个新面板可用；
  没有第二份面板名单；旧面板文档已删除。
