# 采析绘 — 架构地图

结构优先的代码地图，只描述当前的形状；规则与不变量见 [AGENTS.md](../AGENTS.md)。目标接入面（操作清单、
MCP/CLI/OpenAPI、项目目录）见 [ADR-009](architecture/ADR-009-operation-first-universal-access.md) 与
[universal-access.md](architecture/universal-access.md)；本文件描述的是今天的代码。

## 运行模型
- 单进程 Flask，**从 `backend/` 启动**（`python app.py` → `:5000`）。`backend/` 是 `sys.path` 根，导入一律顶层
  （`from config import Config`，从不写 `backend.`）。
- 单服务进程：运行态默认在 gitignore 的 `data/`（SQLite `history.db`/`ai.db`/`lexicon.db` 等）与 `logs/`，
  `data/workflows/` 是唯一入库的例外。**打开 `.cixi/` 项目后 `runs.db`、`datasets.db` 与 `exports/` 落在项目里**
  （`paths.active()` 叠加）；账号级状态在 `data/users/<id>/`，路径在调用时解析。
- `CRAWLER_DATA_ROOT` 给一个进程独立的 `data/`+`logs/`；同一份 `data/` 只应有一个服务进程。
- 一次只跑一个运行，第二次“执行”进内存队列；队列整表镜像进 `runs.db` 的 `run_queue`，重启按位置回填。

## 后端布局
| 区域 | 内容 |
|---|---|
| `app.py` | 组合根：WSGI 对象、请求钩子（来源守卫、登录门、no-store、语言钉住）、Blueprint 注册、时钟接线、启动恢复、PEP-562 读缝，唯一路由 `/`。运行门在 `api/workflow.py`，编排在 `engine/run/`，运行记录簇在 `api/runs.py`。 |
| `core/` | `config.py`（路径/环境/常量）、`refs.py`（`as_bool`、`platform_for`、`sanitize_filename`；不再 import pandas）、`values.py`（`safe_int`/`safe_float`/`optional_*`/`float_with_default`——人输入的数字，服务层读它而不读 HTTP 层）、`machine.py`（按 OS 的 Chrome/驱动/xelatex/Node 位置）、`procs.py`（`popen_kwargs()`、驱动进程树回收）、`asset.py`（`DataAsset`：节点输出/上传/报告的身份、内容哈希、来源与血缘，以及 `rows_digest`/`artifact_digest` 这两个“什么算同一份内容”的定义；写方是 `engine/run/asset.py`，存方是 `services/runs/store/assets.py`；只导入标准库）。根上没有 `utils/`。 |
| `runtime/` | `state.py`（运行态、`_RUN_QUEUE`、数据集缓存、控制台缓冲）、`stores.py`（store 注册表与惰性 getter，测试的接缝）、`settings.py`（`data/settings.json`）、`settings_schema.py`（每个设置键的唯一声明）、`gate.py`（同平台采集闸门）、`transport.py`（本机才有的传输在云模式的具名拒绝）、`paths.py`（账号树解析；`active()` 再叠加打开中的 `.cixi/` 项目：workflows/runs/exports）、`project_context.py`（打开的是哪个项目，调用时解析的指针文件）、`policy.py`（机器级入口的唯一权限判定：无账号=本机主人，有账号=仅管理员）。 |
| `i18n.py` + `i18n_catalog/` | zh/en 机制（`t()`、线程本地 `set_lang`、`audit`、合并）；消息是数据，一域一模块（`crawl`/`collect`/`cookie`/`sched`/`run`/`analysis`/`biblio`/`charts`/`api`/`settings`/`accounts`/`ai`/`pool`/`components`/`desktop`），按 `MODULES` 顺序合并，重复键在导入时被拒。 |
| `capabilities/` | 唯一的采集矩阵，按归属拆分：`platforms/<id>.py`（一平台一文件，面板顺序由 `platforms/__init__` 钉住）、`fields.py`（字段原子与模式工厂）、`catbus.py`（第二引擎词汇）、`model.py`/`requirements.py`（数据类与机器门）、`registry.py`（校验、执行、面板共读的查询面）。 |
| `capabilities_kernel/` | 能力清单内核：`manifest.py`（九段 dataclass、结构校验、SHA-256 digest）、`registry.py`（按目录发现/去重/排序/懒加载/`api_version` 检查，迁移类型的 catalogue/defaults/handler 投影）、`panel.py` + `panels/<id>/manifest.py`（面板契约：宿主/区域/渲染器/权限/资源·动作/贡献，独立于数据流清单）、`operations.py`（ADR-009 的 Operation 注册表：MCP/CLI/OpenAPI 投影 + 面板启用门钩子）、`generate.py`（六个固定生成物 + 每个能力一页技能文档与 freshness `check()`）、`knowledge.py`（清单第七段 → L1 技能目录 / L2 七段正文，参数表渲染时重读）、`doctor.py`（同一组事实的逐项检查）、`nodes/<id>/manifest.py`。清单只导入标准库与内核，执行器按 `module:function` 懒加载。 |
| `surfaces/` | 操作投影（ADR-009）：`cli.py`（`python tools/cixi.py`）、`product.py`（手写只读操作）、`academic.py`（执行类动词：`analysis.run`/`chart.render`/`biblio.*`/`paper.build`/`report.render`）、`tool_operations.py`（把领域工具包成操作）、`group_guidance.py`（每个操作组的何时用/何时不用，数据）、`spec.py`（同一份清单渲染 OpenAPI 3.1、Python/TypeScript 类型、每组技能页与能力覆盖页，`tools/gen_operations.py` 落盘并有 freshness 门禁）；MCP 服务（`services/mcp.py`）与 HTTP 投影（`api/operations.py`）读同一份操作。 |
| `panel_host/` | 面板宿主（ADR-010）：`catalog.py`（把声明 + 账户布局 + 宿主能力合成 boot map，带 `rev`/健康/可见与保留两个开关）、`layout.py`（账户 `panels.json` 与项目 `.cixi/panels.json` 的合并）、`dispatch.py`（面板动作 → `operations.run`，唯一权限/审批门）、`access.py`（启用面板 → 工具/技能/上下文/操作；`install_gate()` 是内核唯一策略钩子）、`profiles.py`、`health.py`、`events.py`（`panel.changed` SSE）。它只懂契约，不认识具体面板；两个宿主（island / classic）读同一张图。 |
| `scheduling/` | 定时任务域：`clock.py`（进程内线程，按 `Config.SCHEDULER_TICK_SECONDS` 触发，只从 `__main__` 启动）、`store.py`（`data/schedules.json`）、`cron.py`（五段 cron 与 IANA 时区）。 |
| `engine/` | `workflow.py`（DAG 解析、`effective_workflow`、`node_label`）、`plan.py`（一次运行是什么：形态、传输、是否花模型钱、重跑作废谁）、`run/` 包（一次运行的整套生命周期，按问题拆：`decide.py` 记录决策的纯函数、`node.py` 单节点持久结算、`walk.py` 图遍历与并行池、`records.py` 记录的开/关/采用/擦除、`worker.py` 工作线程全身、`claim.py` 唯一启动路径 `begin_run`、`stop.py` 停止；全部门模块级函数，公开名由 `run/__init__.py` 重导出）、`run_logs.py`（`print()` tee 与持久 `RunLogWriter`）、`run_schedule.py`（定时触发的两扇门）、`executor.py`、`logger.py`。这里不得导入 `app`。 |
| `api/` | **唯一 HTTP 表面**：按域拆的 Blueprint + `http.py`（`_json_body`/`_bad_body`/`_bad_param`；数值解析在 `core/values.py`）+ `resolution.py`（`_resolve_dataframe`、`NoRunDataError`），全在 `app.py` 注册；`auth.py` 是登录页、会话门与云模式启动拒绝；`sessions.py`/`pool.py` 是登录态与账号池的路由（域实现在 `sessions/`、`services/pool/`）。`tests/unit/gates/test_http_surface.py` 拒绝 `api/` 之外的路由。模块：`workflow.py`、`runs.py`、`run_compare.py`、`workflow_history.py`、`data.py`、`analysis.py`、`biblio.py`、`capabilities.py`、`config.py`、`diagnostics.py`、`exports.py`、`history.py`、`lexicon.py`、`llm.py`、`locks.py`、`node_types.py`、`phases.py`、`project.py`（bundle + `/api/projects/*` 目录绑定）、`report.py`、`reusable.py`、`schedules.py`、`settings.py`、`stats.py`、`studio.py`、`visualize.py`、`components.py`、`accounts.py`、`sessions.py`、`pool.py`、`ai_workspace.py`、`ai_surface.py`（打开的工作流上报 + 供应商用量）、`ai_library.py`（Python 扩展的 `/python/*` 路由，注册在同一个 `/api/ai/ws` 蓝图上）、`ai_folders.py`（会话工作文件夹的状态、选择器与绑定，同样注册在这一个蓝图上）、`mcp.py`（MCP over HTTP）、`operations.py`（操作清单的 HTTP 投影：目录、OpenAPI 文档、逐操作调用）、`panels.py`（面板宿主：boot map、布局、动作门、SSE）、`documents.py`（查看器字节门：签名句柄、Range/ETag/MIME、有界文本）、`update.py`、`processes.py`。 |
| `nodes/` | 节点插件：`catalog.py`（全部类型由内核清单按 `order` 合并，无字面表）、`defaults.py`（清单参数默认值；`ui.defaults_from` 类型不冻结参数）、`context.py`（`NodeCall`）、`registry.py`（type→run，全部 handler 由清单注册）、`schema.py`（只走图并按注册表解析）、`executors/`（16 个节点的行为，每个 `run(node, call)` + 自己的列契约；清单名声明类型）。 |
| `services/` | `lock_store.py` 平铺；域包：`projects/`（`.cixi/` 项目目录 + 工作流 revision）、`charts/`（`registry`/`contracts`/`style`/`visualizer`/`tikz`/`pdf`/`outputs`）、`reports/`（`html`/`paper`/`jobs`，`/api/jobs/<id>` 后面的有界内存执行器）、`runs/`（`store/` 断点续跑核心按 mixin 拆，另有 `files`/`windows`/`compare`/`history`/`housekeeping`/`queue`/`payload`/`settlement`）、`analysis/`（`pipeline`/`params`/`process`/`llm`/`lexicon`/`stats`/`contracts`/`ops/`，一算子一模块）、`biblio/`（`importer`/`schema`/`cluster`/`geo`/`store`/`monitor`/`sources` 与 `metrics/`/`charts/`/`formats/`）、`workflows/`（`manager`/`history`/`reusable`/`expand`/`bundle`）、`datasets/`（`store`/`merge`/`dedupe`/`frames`——`frames.py` 是 CSV 与 JSON 预览的 DataFrame→传输层）、`documents/`（签名句柄 + 来源注册表；exports 的路径仍由导出浏览器解析，PDF 用 pypdf 分页）、`knowledge/`（用户知识库：集合/条目/关联/附件 + FTS5，CJK 用单字+双字切分，账户级并带项目标签）、`todos/`（用户待办：清单/条目/显式排序/本地日期，与 Plan 分开）、`git/`（仓库发现、argv 构造、无 shell 执行、每仓库锁、按字节解码、凭据脱敏）、`exports/`（`writer`/`browser`）、`plugins/`（插件账本与安装：账户 `plugins.json`、`panel-pack`/技能/HTTP 工具/MCP/Provider/本地代码六类，代码插件本机·管理员）、`ingest/`（`catbus`/`runtime`/`lifecycle`/`net`/`parts`）、`validation/`（清单静态规则的唯一求值器）、`components/`（目录、断点下载、安全解包、安装/清单、环境探测）。 |
| `analyzers/` | `llm_client`（Ollama/OpenRouter）、`sentiment`/`emotion`/`tendency`（LLM + ML + BERT）、`keyword`、`ner`、`clustering`、`anomaly`、`correlation`、`significance`、`aggression`、`bot`、`cleaner`、`stopwords`。 |
| `ai/` | AI 领域事实：`providers/`（一提供方一传输）、`context.py`（项目事实 + 文档搜索）、`skills.py`（内置技能目录）、`skill_policy.py`（全局策略文本与可用性/选择视图）、`capability_docs.py`（能力技能目录/正文工具；不是用户知识库）、`tools/`（领域工具，一域一模块：`catalog`/`datasets`/`runs`/`workflows`/`models`/`code`/`exports`/`documents`/`todos`/`knowledge`/`git` + `policy` 三张名单，`TOOLS` 由各模块元组合并；规范见 `docs/capabilities/tool-descriptions.md`）、`validators`/`previews`（产物校验与预览，`file` 是一种预览）、`vocabulary.py`/`workflow_draft.py`（画布词汇与草稿）、`workspace.py`（文件夹选择器 + 表格导入）、`monitors.py`（监视事件词汇）、`file_text.py`/`dataset_access.py`/`files.py`；回合引擎、存储与审批在 `ai_host/harness/`，插件账本在 `services/plugins/`（引擎只读 overlay），HTTP 表面是 `api/ai_workspace.py`。 |
| `crawlers/` | `__init__.py` 的平台注册表与 `get_crawler`/`crawler_class`/`is_crawlable`；`core/`（`crawler.py` 契约、`browser.py`、`faults.py`、`video.py`）、`backends/catbus.py`（第二后端，列/身份/可采格读适配器清单）、`commenting/`（`session`/`walks`/`protocol`）、`engine/`（`pacing.py`、`wall.py` 等站点无关机械）、`platforms/<id>/`（目录名=平台 id：zhihu/weibo/xiaohongshu/bilibili/douyin/youtube/twitter/wechat/hongguo/cnki/instagram；`hongguo` 的桌面播放器收割是唯一 Windows 能力）。 |
| `sessions/` | 登录态（纯域，不 import Flask）：`cookies.py`（`data/cookies/<platform>@<account>.json` 与折叠规则）、`flow.py`、`profiles.py`（一账号一 Chrome profile）、`template.py`、`preflight.py`（运行前判定）。HTTP 表面在 `api/sessions.py`。 |

## 根模块与拆分约束
- `create_app()` 不是无痛改造：`tests/conftest.py` 直接 `import app` 并伸手进模块单例（`app.execution_state`、
  `app._dataset_cache`、`module.app.test_client()`）。任何拆分必须先把共享状态移到 `runtime/state.py` 与
  `runtime/stores.py`，否则隔离机制会静默失效（`data/`、`logs/` 被写脏）。
- `app.py` 的模块全局同时是测试的 monkeypatch 缝。规则：**R1**（`app` 保留别名）会让补丁按调用方分裂；
  **R2（采用）** 每个写者只绑新属主，`app` 不再转出别名，调用方统一 `from runtime.stores import get_run_store`。
  搬走一个名字就必须重指补丁目标，且不得在搬走的函数里留下读旧全局的语句。
- **PEP-562 读缝**（`app.__getattr__`）：`_RUN_STORE`/`_DATASET_STORE`/`_HOUSEKEEPER` → `runtime.stores`；
  `_dataset_cache`/`add_log`/`execution_state` → `runtime.state`；`get_crawler` → `crawlers`；
  `get_run_store` → `runtime.stores`。经此读是诚实的，**写或 patch 一律落在属主上**。
- `engine/run/` 全程模块级：`claim.begin_run` 认领并起 `worker._run_worker`，其余助手以参数接住认领时的名字；手动、
  重跑、定时、队列排水都只问 `engine.run.begin_run` 这一个地址（`tests/unit/gates/test_run_worker_module_scope.py` 钉住）。

## 前端布局
零构建，全部是固定顺序的平铺 `<script>`。可调用面是标记：`index.html` 的 `onclick`/`oninput` 属性直接点名全局，
所以拆分只搬代码、不改全局名。
| 文件 | 职责 |
|---|---|
| `canvas.js` | `canvas` 对象（图模型、节点 CRUD、选择、连线、绘制、序列化）；**一个全局由多文件 `Object.assign`**：`canvas-view.js`（相机）、`canvas-snapshot.js`（`getState`/`restoreState`/撤销）、`canvas-visuals.js`、`canvas-auto-layout.js`。 |
| `workflow.js` | 工作流控制器（文件生命周期、运行前闸门、`execute`/`stop`、控制台重连）与跨面板工具；停靠面板的列表与单槽规则在 `panel-host.js`（boot map 的 classic 投影），各面板在 `panels/*.js`，排布在 `workflow-layout.js`。 |
| `app.js` | 入口：`X-Lang` fetch 补丁、`I18n`/`_mergeCatalogues`、`RunState`、`Settings`、主题、`CloudMode`、`boot()`；切片为 `llm-settings.js`/`app-settings.js`/`floating-panels.js`。 |
| `ai-bridge.js` + `ai_ui/` | 右侧智能体工作台是 assistant-ui 岛：`ai_ui/`（Vite + React + TS）构建到 `backend/static/ai2/`，首页经 `/assistant/island.js|css` 挂进 `#ai-root`，`/ai2` 为预览页；`ai-bridge.js` 只提供 `window.__cixiHost`（画布/对话框/图表查看器）与顶栏开关，外部入口统一走 `window.CixiAiPanel` 命令。旧的 `js/ai/*.js` 已删除。**P13 规划中**：服务端面板宿主已落地（`panel_host/` + `/api/panels`）；AI 工作区 10 个面与经典页底部 11 个面的前端外壳待 P13.2/P13.3 迁移，见 [ADR-010](architecture/ADR-010-panels-as-plugins.md) 与 [panels-plan](architecture/panels-plan.md)。 |
| `zenviz-page.js` | Chart Studio 页应用，刻意不拆；`zenviz.html` 只是标记，页面另加载 `zenviz-bridge.js`。 |
| 其他 | `reusable.js`、`schedules.js`（不算时间）、`node-types.js`、`custom-select.js`/`menu.js`/`stats.js`、`panels/*.js`。 |
| CSS | 按域一张表：`base`/`menu`/`canvas`/`panels`/`controls`/`console`/`reusable`/`workspace`/`dialog`/`overlays`，另有 `zenviz.css`。 |
| 静态资源 | 底图在 `backend/static/geo/{china,world}.json`；`backend/static/vendor/` 只有 echarts 家族与字体。 |

- `tests/frontend/harness_*.mjs` 把**真实**文件装进 node `vm`，由 `tests/unit/frontend/test_frontend_*` 驱动；
  分片必须在 `tests/frontend/splits.json` 登记，伴随模块闭包是传递的。

## 测试分层
`pytest.ini` 默认只跑快速层并带 `--disable-socket`。每层证明什么见 [development.md](development.md)。
- `unit`：纯逻辑 + 前端 JS 真加载 + 三向对齐门。
- `api`：临时隔离的 `test_client`，外部调用全 mock。
- `integration`：真 Chrome（及 `live_ollama` 的真 Ollama），UI 层不写服务器。
- `live_quick` / `live_site`：真站采集，按 `live_cn`/`live_os` 网络分组；只在有人看管时跑。
- 前端需要 `node`；缺依赖时默认 **skip**，`CRAWLER_REQUIRE_NODE=1`/`CRAWLER_REQUIRE_BROWSER=1`/`CRAWLER_REQUIRE_OLLAMA=1`
  改为失败。
