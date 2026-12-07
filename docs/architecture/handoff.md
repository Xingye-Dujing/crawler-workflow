# 交接：当前状态与未完成项

本文件只回答“今天在哪里、下一步做什么”。规则见 [`AGENTS.md`](../../AGENTS.md)，代码地图见
[`docs/ARCHITECTURE.md`](../ARCHITECTURE.md)，决策见 [ADR-001](ADR-001-kernel-replacement.md) 至
[ADR-010](ADR-010-panels-as-plugins.md)。历史迁移日志不保留在这里。

## 0. 当前主线：P13 面板插件化（P13.0/P13.1 已落地）

- **决策**：[ADR-010 面板即插件](ADR-010-panels-as-plugins.md)；**计划**：
  [panels-plan](panels-plan.md)（契约、模块地图、24 份面板声明（20 个现有 + 4 个全新；`artifacts` 由
  Studio 页签升级）、5 个新面板、批次与门禁）。
- **已落地（`f7b2c1be`）**：`capabilities_kernel/panel.py` + 20 份现有面板声明、
  `panel_host/`（catalog/layout/dispatch/access/health/events/profiles）、`GET /api/panels` 与
  `POST /api/panels/<id>/call`、插件账本搬到 `services/plugins/`、`operations.set_access_gate`、
  `shell` i18n 域；测试 `tests/unit/panels/` + `tests/api/test_panels.py`。
- **已落地（P13.2）**：`ai_ui/src/shell/`（boot 解析、store、rail、outlet、health）+
  `panels/<id>/`（chat/sessions/settings/skills/plugins/memory/python/artifacts/monitors/workspace）；
  删除 `Studio.tsx` 与 `App.tsx` 的面板布尔量；`CixiAiPanel.openStudio` 改为 `openPanel`；
  boot 解析与“每个 island 渲染器都有目录”的门禁在 `tests/unit/frontend/test_ai2_panels.py`。
- **已落地（P13.3）**：`static/js/panel-host.js`（boot map → 渲染器表、单槽规则、停用隐藏）；
  删除 `DOCKED_PANELS` 与手写 `closeDockedPanels`，11 个底部面板改由 `PanelHost` 驱动；
  `harness_panels.mjs` 的 id 来自 `PanelHost.panels()`，渲染器表与 classic 清单的相等性在
  `test_frontend_panels_js.py`。
- **已落地（P13.4）**：`services/documents/`（签名句柄、exports 来源、路径 allowlist、
  PDF 分页文本）、`api/documents.py`（Range/ETag/MIME、`/text`）、`viewer` 面板（PDF/CSV/MD/TXT/
  图片）、`artifacts` 面板合并运行产物与提案产物、`present_artifact(kind="file")`、
  `export_list` 带句柄、`document_meta`/`document_read` 工具与 `evidence_reader`/`artifact_librarian`
  技能；`/api/exports/tree` 的每个文件带 `handle`。
- **已落地（P13.5）**：`services/todos/`（账户 `todos.db`：清单/条目/显式排序/本地日期/来源）、
  `todo.list/add/update/complete/delete` 操作（删除需审批）、`todo_*` 工具、`todo_keeper` 技能、
  `todos` 面板、Plan 卡片的“转为待办”单向桥（用户点击才写入）。Plan 与 TODO 不共享存储。
- **已落地（P13.6）**：`services/knowledge/`（账户 `knowledge.db`、FTS5、CJK 单字+双字索引、
  集合/关联/附件、项目标签）、`knowledge.list/search/read/write/import/delete` 操作（删除需审批）、
  `knowledge_*` 工具、`knowledge_curator` 技能、`knowledge` 面板（知识库 + 记忆页签，原记忆面板并入）、
  `@knowledge` 引用；`ai/knowledge.py` 改名 `ai/capability_docs.py`，消除与用户知识库的重名。
- **已落地（P13.7）**：`services/git/`（仓库发现、argv 构造、无 shell 执行、每仓库锁、超时、按字节解码、
  凭据脱敏）、`git.*` 操作（读 5 个、写 8 个、审批 3 个：push/discard/amend）、16 个 `git_*` 工具、
  `repo_steward` 技能、`git` 面板（每个写按钮先 `git.plan` 显示 argv，确认后执行同一组 argv）。
- **已落地（P13.8）**：`panel-pack` 插件类型（`panels` 贡献；旧的 `ui` 贡献按名拒绝）、
  两个宿主的 `schema` 通用渲染器（list/detail/stats，只读）与 `client` 半部（本地/管理员，
  云端 404）、插件管理器显示各包面板健康、面板 id 冲突检查、`cixi panel list/dump/set`
  （`panel.list/dump/set` 操作）。`commands/previews/tool_uis` 贡献留到前端注册表重构后再加。
- **范围**：AI 工作区 10 个面、经典页底部 11 个面、5 个新面板（viewer/artifacts/todos/knowledge/git）
  全部迁入同一份 `PanelManifest`；两个宿主（island / classic）共读 `GET /api/panels` 的 boot map；
  面板动作即操作，停用即撤下工具/技能/操作/上下文。
- **已确认**（2026-12-07）：面板范围选 B（经典 11 个同批迁入，不保留两套架构）；知识库账户级 +
  项目标签；第三方面板 = 数据型 `schema` + 本地管理员 `client`（云端拒绝代码）；PDF 用原生
  iframe + `pypdf` 抽取；Git 默认项目根 → 工作目录 → 手动；旧面板结构与旧文档随批次删除。
- **下一步**：P13 已收口（2026-12-07）。剩余的是推送后的三平台 CI 复核，以及 P13.8 里有意推迟的
  `commands/previews/tool_uis` 贡献（需要前端注册表重构）。

## 1. 现状

- **产品形态**：本地桌面的通用学术 Agent（ADR-008）：一句话任务 → 可交付物，内置采析绘的采集、
  清洗、分析、图表、文献计量与 LaTeX/PDF 能力；不做云主机、多端同步、云浏览器、SSH GPU。
- **接入形态**：能力即操作（ADR-009）。同一份 `Operation` 清单投影为 `cixi` CLI、MCP（stdio/HTTP）、
  OpenAPI 3.1 + Python/TypeScript 类型 + 每组技能页（`docs/operations/`，`api/operations.py` 现场提供）；
  设计见 [`universal-access.md`](universal-access.md)。
- **引擎**：`backend/ai_host/harness/` 是唯一运行时（LangGraph 1.2 + Deep Agents 0.7，ADR-006）。
  旧 `agent_workspace` wheel、`vendor/` 产物、import 与回滚开关全部删除。
- **存储**：`backend/ai_host/store/` 内联 MIT 存储，沿用 `<account>/ai_workspace/ai.db`；checkpoint 在
  `<account>/harness/checkpoints.sqlite`。历史会话零迁移。
- **领域层**：`backend/ai/`（工具、技能、产物、校验、供应商、上下文）；HTTP/SSE 是
  `backend/api/ai_workspace.py`（`/api/ai/ws`）。域层不 import 引擎。
- **项目目录**：`.cixi/` 由 `services/projects/` 管理。打开后画布（`workflows/`）、运行台账
  （`runs/runs.db`）、数据集库（`datasets/datasets.db`）与产物（`exports/`）都写进项目；cookies、计划任务
  仍属于账号，AI 会话按项目过滤但保存在账号 `ai.db`（决策 16）。绑定
  （`runtime/project_context.py` 的指针文件）是账号级、调用时解析，画布、CLI、MCP 走同一个
  `services.projects.store.bind/unbind`。运行中或排队时切换按名拒绝（`project.busy`）。
- **AI 前端**：assistant-ui 岛已是首页的 AI 面板。`ai_ui/` 构建到 `backend/static/ai2/`，首页经
  `/assistant/island.js|css` 挂载到 `#ai-root`（文件名读 `build.json`，重建不会留下过期哈希），
  顶栏 **AI 工作区** 走 `window.CixiAiPanel`。自有 SSE + `useExternalStoreRuntime`，主回路、流式、
  思考、工具卡/工具组、审批/提问、计划、会话列表、`@` 引用、附件上传、停止/重试/断线续传、
  刷新后产物卡匹配、运行监控与配方条、右侧面板栏杆（对话、技能、插件、知识库、待办、产物、
  查看器、Git、Python 脚本、工作目录）、产物应用（工作流装载/运行、图表渲染、技能/插件进面板）、
  设置（供应商/模型/Key/本地-only/范围/余额用量/测试）、停靠外壳（拖动改宽、全屏、固定、关闭）、
  入口 facade（askAbout/会话与轨迹/面板/产物分组/供应商模型技能）、产物分组挂载。旧的
  `js/ai/*.js`（24 个模块）与 `css/ai.css` 已删除，`/ai2` 是同一份产物的预览页（ADR-007 修订）。
  面板列表由 `GET /api/panels` 的 boot map 提供，岛与经典页读同一份（ADR-010）。
- **回合开关**：`/api/ai/ws/chat` 的 `thinking`（映射思考强度，模型不支持按名拒绝）、`web_search`
  （本轮指向 `web_search`/`fetch_url` 工具，走 DeepSeek 独立检索 API）、`agent_mode`（只接受 build，
  plan 按名拒绝）都已消费。

- **内置助手的工具面**：`surfaces/agent.py` 把全部产品工具与 `surface` 含 `internal` 的手写操作合并
  （`project_status`、`project_policy`、`operation_audit`）；它的同意是 `request_approval` 卡片，
  操作层审批门只对外部调用方。`project.status`/`project.policy` 不带 root 时回答“当前打开的项目”。

**验证基线（最近一次全量 fast tier，2026-12-05）**：`12,778 passed / 7 skipped / 383 deselected`，
`10:37`（P12.7 插件生态后；不含 device tier）。

## 2. 已提交的 P12 进展

| 提交 | 内容 |
|---|---|
| `28233461` | P12.0 操作注册表 + `cixi` CLI（5 个只读操作） |
| `59109ad9` | P12.1 MCP 改为操作投影 + 五种宿主包生成器 |
| `073b967e` | P12.2 `.cixi/` 项目目录 + workflow revision |
| `7afc2a64` | P12.2 项目台账与导出绑定（`runs/runs.db`、`exports/`、`project.busy`） |
| `758dc963` | P12.4 审批三条通道 + 审计账本与 `operation.audit` |
| `6602556d` | P11 回合开关（thinking/web_search/agent_mode）+ `web_search`/`fetch_url` 工具 |
| `f344d1fd` | P12.4 项目边界：`agents.allowed_groups` 限定外部宿主 |
| `bc616426` | P12.4 边界读写入口（`project.policy` / `policy_write`） |
| `2521fd73` | `docs_search` 真工具 + 技能名单对齐与债务门禁 |
| `23455674` | Python 扩展接回助手工具面（7 个 `python_*`） |
| `8c17f3d0` | `workspace_import` + `run_cmd`（无 shell、白名单），技能债务清零 |
| `674c835e` | P12.6 助手工具面 = 产品工具 + `internal` 操作，注册收敛到 `surfaces.register_all` |
| `37bda02d` | P12.8 数据集库随项目（只切作用域、不回退） |
| `ec57e8fe` | AI 会话按项目过滤（决策 16，记录留在账号 `ai.db`） |
| `55cd82f6` | 交接文档记录会话分项目提交 |
| `d36c6fd2` | 改正发现的过时文档（工具/操作计数、项目状态） |
| `739c84ec` | assistant-ui 面板 `/ai2` 预览（Elements 源码 + 自有 SSE；经典面板仍默认） |
| `889676ff` | `/ai2` 的 `@` 引用、缺 Key 按名拒绝、`reasoning_effort` 显式字段 |
| `e13a994b` | `/ai2` 产物卡刷新后按 payload 匹配并可应用 |
| `d0d3dfa7` | `/ai2` 样式完整性：2px 全局圆角、图标默认黑边清除、无黑底 |
| `8025d36a` | `/ai2` 运行监控（含自动分析）与配方条 |
| `a08c9a98` | `/ai2` 工作室：技能/记忆/插件/Python 脚本 |
| `fa5979f5` | `/ai2` 产物应用经 `__cixiHost` 桥（工作流/图表/记忆/编辑器） |
| `c582cd56` | `/ai2` 设置页完整字段（模型/本地-only/余额用量/能力禁用） |
| `648e3ac0` | `/ai2` 停靠外壳（拖动/全屏/固定/关闭，`?chrome=dock` 预览） |
| `82213b59` | `/ai2` 外部入口 facade、工作目录、轨迹跟随、产物分组 |
| `96b58bbf` | 首页切换 assistant-ui 岛；删除旧 `js/ai`、`ai-workspace.js`、`css/ai.css` |
| `e4f2c281` | AI 岛设备层浏览器用例（挂载/开关/拖动/全屏/askAbout）；修复顶栏开关不持久化 |
| `4cba4868` | 项目边界的面板入口（`/api/projects/policy` 调同一操作） |
| `30e62dd1` | OpenCode Go 引擎会话头 + AI 停靠位 z-index；免费模型实测通过 |
| `39836a80` | P12.3 操作清单投影：OpenAPI 3.1、Python/TS 类型、分组技能、`/api/operations*` |
| `e7022807` | P12.3 覆盖：`analysis.run`/`chart.render`/`biblio.*`/`paper.build`/`report.render` + 覆盖矩阵 |
| `b8fffcda` | P12.7 插件：HTTP 工具包与远程 MCP 服务可安装/启用/卸载 |
| `ec58a42b` | P12.7 插件：Provider 包按账号解析；删除失效的 scopes 注册表 |
| `f9c18f6f` | P12.7 插件：本地代码插件按账号加载（本机/管理员，云端拒绝） |
| `288958c2` | P12.4 操作审计 + 项目写操作 `--dry-run` |
| `dd4a9ea4` | P12.2 画布/运行绑定 `.cixi` 项目 |

- **操作**：`backend/capabilities_kernel/operations.py`；`surfaces/tool_operations.py` 包装领域工具，
  `surfaces/product.py` 与 `surfaces/project.py` 补手写操作。MCP 名基本沿用原工具名。
- **CLI**：`python tools/cixi.py <group> <verb> --json`；未知/越界/冲突按名拒绝，退出码 3。
- **MCP**：`python tools/mcp_server.py`（stdio）与 `POST /api/mcp`；协议默认 `2026-07-28`，
  `initialize` 回显客户端版本；工具带 `outputSchema`/`annotations`。
- **HTTP 与文档**：`GET /api/operations`（目录）、`GET /api/operations/openapi.json`（注册表现场渲染）、
  `POST /api/operations/<group>/<verb>`（同一份参数 schema、审批门与错误码；信封
  `{ok,result}` / `{ok,error:{code,message}}`）。`python tools/gen_operations.py` 生成
  `docs/operations/`（OpenAPI、Python/TypeScript 类型、每组技能、能力覆盖页），freshness 与
  “每格非空”由 `tests/unit/operations/test_operation_projection.py` 守住。
- **宿主包**：`python tools/gen_host_bundles.py --out build/host-bundles` 生成 Codex、WorkBuddy、Kimi、
  Claude、ChatGPT 五份；包内使用本机 Python + `tools/mcp_server.py` 绝对路径。技能目录含总览
  `caixihui/SKILL.md` 与每个操作组一页 `cixi-<group>/SKILL.md`（与 `docs/operations/skills/` 同源渲染）。
- **插件**：`/api/ai/ws/plugins` 安装/启用/卸载，账本在本账号 `ai.db`，五种 kind 的贡献并入本轮
  overlay（没有进程级共用表）：技能包、HTTP 工具包（限 `allowed_hosts`、密钥只写 `env:NAME`、响应截断）、
  远程 MCP 服务（安装时 `tools/list` 发现）、OpenAI 兼容 Provider 包、本地代码插件
  （`ai_plugins/` 内相对 `.py`，按 mtime 缓存，本机/管理员，云端拒绝）。
- **项目**：`cixi project init/open/close/status`、`project workflow_list/read/write`；画布文件面板有
  “打开项目文件夹 / 关闭项目”。写工作流需要 revision，盲覆盖/过期冲突按名拒绝；`--dry-run` 不落盘。
- **审计**：非只读操作写一行到 `<账号>/audit.jsonl`（调用方、账号、操作、参数摘要、结果码、run_id、
  dry_run；key/token/password 脱敏、按大小裁剪），同一行照旧进 `ai.auditLog`；查询是 `operation.audit`。
- **审批**：7 个“花钱/销毁”操作（`workflow.run`、`run.rerun_node`、`workflow.delete`、`export.delete`、
  `node_result.apply`、`codebook.apply`、`dataset.request_access`）声明 `approval=True`，由 `run()` 统一把关：
  CLI 用 `--yes`，内置助手用 `request_approval`，外部宿主拿到 `approval.required` 后由主人本机执行
  `cixi approval grant <digest>`（摘要绑定操作+参数，单次、10 分钟）。`cixi approval list` 看未用授权。
- **项目边界**：`project.json` 的 `agents.allowed_groups` 限定外部宿主可用的操作组，越界按名拒绝
  （`project.forbidden`）；有边界的项目不能由宿主 `project.open/init/close/policy_write`，本机 `cixi` 与
  面板不受限。读写边界用 `cixi project policy` / `policy_write`，面板的文件面板有“Agent 边界…”
  入口（`/api/projects/policy` 调同一操作，不复制组校验）。

## 3. 已知接缝与缺口

- **项目里缺的只剩产物/记忆**：数据集库已随项目（`datasets/datasets.db`，按你选的“只切作用域”：
  打开项目后只看见项目的表，关闭回来；不复制、不回退）。AI 会话按项目过滤但不落进项目目录（决策 16）；
  `ai.db` 与记忆仍在账号。
- **项目数据集是隔离而非合并**：打开项目后账号库里已有的数据集在项目内不可见（按名拒绝），这是一个
  有意选择；需要它们进项目时，重新导入或（以后）给一个显式的“复制进项目”动作。
- **项目台账的保留期**：启动清扫只处理“当前打开”的项目台账；关闭着的项目要等下次打开才清（没有项目
  注册表），账号删除也不会动项目目录（项目是用户自己的文件夹，含运行记录与产物）。
- **项目选择 UI**：文件面板用文本输入路径，没有原生文件夹选择器；路径来自 CLI 也可。
- **CLI/MCP 与多账号**：`cixi` 与 stdio MCP 是没有登录的本地进程，`paths.active()` 对它们是本机主人树；
  开启账号系统后，它们打开的项目与某个账号在页面里打开的项目不是同一个指针。要多账号共用，得先给
  CLI/MCP 一个账号身份（登录令牌或 `--user`），这是宿主实测阶段要一起定的。HTTP 操作面（`/api/operations*`）
  走的是登录门绑定的账号，没有这个缺口。
- **项目边界只在外部调用方生效**：`agents.allowed_groups` 不约束 `cli` 与面板；想连本机主人也锁住，需要
  另一层（目前没有需求）。读写边界用 `cixi project policy` / `policy_write`，面板的文件面板也有入口。
- **宿主实测**：五种包已生成，但没有在真实 Codex/WorkBuddy/Kimi 里安装验收；ChatGPT 网页的
  Secure MCP Tunnel 只写了步骤，未做过端到端。
- **外部 Agent 执行一轮（决策 17）**：`ai/agents/`（ACP 客户端 + `opencode`/`codebuddy` 声明）与单节点
  回合图已落地，`conversations.runtime/scope`、`turns.runtime_session`、按档裁剪的 MCP 工具面与
  `present_artifact`、面板选择器与权限档都有。OpenCode 真机验证过流式回答、工具调用、停止与同会话复用
  （**只用免费模型**测）。CodeBuddy CLI 已装（`npm i -g @tencent-ai/codebuddy-code`，2.189.0），但本机未登录：
  ACP 的 `session/new` 返回 `-32000 Authentication required`，需要用户在自己的终端登录一次。边界：权限档决定
  工具面（read 只读、project 加项目内写、full 连采集/删除一起放开，`approval` 操作在 full 视为已同意）；
  不能中途暂停（外部 prompt 不能跨重启续答）；多账号下 MCP 仍是本机主人树。覆盖：
  `tests/unit/ai/test_acp_client.py`（脚本化子进程）、`test_agent_runtimes.py`、`test_runtime_surface.py`。
- **请求字段**：`references`、`thinking`、`web_search`、`agent_mode` 都已逐项消费（前两个生效，`plan` 按名
  拒绝）。assistant-ui 岛没有 Plan 开关，只发 build。
- **技能的工具债务：已清零**。`docs_search`、`workspace_import`、`run_cmd`、7 个 `python_*` 都是产品工具；
  `capabilities` 改名 `capability_catalog`；`project_facts` 从名单移除（它本来就在系统提示里）。
  `tests/unit/gates/test_skill_tools.py` 的债务表为空：任何技能再写一个不存在的工具都会失败。
- **并发回合**：`turn_inbox` 存储存在但 `HarnessService.turn` 未接线；第二条消息会直接开新一轮。
- **AI 面板**：assistant-ui 岛是首页面板（`#ai-root` + `/assistant/island.js|css`），外部入口经
  `window.CixiAiPanel` 命令，旧 `js/ai/*.js` 与 `css/ai.css` 已删除；`/ai2` 保留为预览页。
  设备层用例在 `tests/integration/test_ui_layout.py`：首页挂载与宿主桥、顶栏开关（含 prefs）、
  键盘改宽并跨刷新、全屏/Escape、askAbout 预填不发送。OpenCode Go 免费模型
  `iceman-contributor-free` 已实测：网关直连、产品 `/chat`、首页岛内真实发送与一次工具轮都通过
  （cost=0；引擎客户端必须带 `x-opencode-session`）。
- **断线续传的服务端半边**：`/turns/<id>/events` 能重放已写入的事件，但一次运行的生成器绑在发起请求的
  线程上；读者断开后 turn 可能停在 `streaming`，`/conversations` 的 `settle_streams` 又只在没有 active turn
  时执行。面板重连会显示“运行中”而没有新事件。修法是把 run 与请求解耦，或让 settle 能证明没有写者。
- **评测/打包**：10 题任务完成率评测、Windows/macOS 桌面冷启动 + AI 冒烟都未做。

## 4. 测试范围（用户要求）

**小改动只跑相关域**；大改动或多个小改动成批收口时才跑全量 fast tier。全量约 10.5 分钟。
改动前后查 `python tools/check_cleanliness.py`；缓存/残留用 `--clean`。提交走 `.githooks/pre-commit`。

## 5. 下一批（按顺序）

1. **P13 面板插件化**：按 [panels-plan](panels-plan.md) 推进；P13.0 先写契约与红门，之后
   P13.1 服务端内核 → P13.2 island 外壳 → P13.3 classic 宿主 → 五个新面板 → 生态 → 收口。
2. **10 题任务评测**：允许 1–3 步，≥8/10；需要可用模型/Key。
3. **桌面打包实测**：Windows/macOS 冷启动 + AI 冒烟。
4. **宿主实测**：本机 Codex + WorkBuddy 安装生成包，跑
   `cixi project init` → `dataset preview` → `workflow validate` → `workflow_run`（会被
   `approval.required` 拦一次，验证授权通道）→ `cixi approval grant <digest>` → 重试；记录缺口。
5. **P12.5**：宿主包安装验收与 ChatGPT 隧道自检。

## 6. 关键命令

```bash
# 项目
python tools/cixi.py project init ./paper --name paper --json
python tools/cixi.py project open ./paper --json
python tools/cixi.py project status ./paper --json
python tools/cixi.py project workflow_write ./paper demo --workflow @wf.json --expected-revision <sha> --json
python tools/cixi.py project close --json

# 能力 / 运行
python tools/cixi.py ops --json
python tools/cixi.py dataset preview <id> --rows 5 --json
python tools/cixi.py workflow validate --workflow @wf.json --json
python tools/cixi.py run status <run_id> --json
python tools/cixi.py run log <run_id> --limit 100 --json

# 审批 / 审计（花钱或销毁的操作）
python tools/cixi.py workflow run demo --yes --json          # 本机主人直接确认
python tools/cixi.py approval grant <digest> --json          # 宿主被拒后，主人在这里放行一次
python tools/cixi.py approval list --json
python tools/cixi.py operation audit --limit 20 --caller mcp --json

# MCP / 宿主包
python tools/mcp_server.py
python tools/gen_host_bundles.py --out build/host-bundles
```

## 7. 工作树

干净；`main` 上最近的提交见 `git log -1`（P13 文档提交之后）。`data/` 未被改动；
`build/host-bundles/` 与 `build/tmp-*` 是本地生成物，已被 gitignore。
