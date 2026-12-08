# AI 工作区

AI 工作区是右侧常驻的智能体面板：读项目事实、调用工具、流式回答，并把写入做成用户可应用的产物。
同一套工作区在桌面版、本地网页版和云端网页版上功能一致；差异只在宿主能触达的资源（见 §7）。

## 1. 分层与请求流

```text
ai_ui/                          assistant-ui Elements 面板源码（Vite + React + TS，构建期）
backend/static/ai2/             构建产物；/ai2 预览页，首页经 /assistant/island.js|css 挂进 #ai-root
backend/static/js/ai-bridge.js  页面交给岛的宿主桥（__cixiHost）与顶栏 AI 工作区开关
backend/api/ai_workspace.py     HTTP/SSE 表面，唯一前缀 /api/ai/ws
backend/api/ai_folders.py       同一蓝图上的工作文件夹路由（状态、选择器、绑定）
backend/api/ai_library.py       同一蓝图上的 Python 扩展路由
backend/ai/                     领域层：providers、agents、tools、skills、validators/previews、
                                monitors、reference_text、workflow_draft、python 桥
backend/ai_host/harness/        唯一 Agent 引擎适配层（LangGraph 1.2 + Deep Agents 0.7）
backend/ai_host/store/          内联 MIT 存储，沿用 <account>/ai_workspace/ai.db（会话按项目打标，不随项目文件走）
backend/surfaces/               操作投影：cli.py、product.py/project.py/tool_operations.py、
                                agent.py（内置助手工具面）
backend/capabilities_kernel/    能力清单与 Operation 注册表（ADR-009）
```

`ai_ui/` 的运行时是 `useExternalStoreRuntime`：面板自己持有“一轮一个气泡”的消息与事件归并，assistant-ui
只负责渲染。构建命令 `cd ai_ui && npm ci && npm run build`（产物进 `backend/static/ai2/`，Node 只在构建期存在）；
首页经 `#ai-root` 挂载同一份产物，`/ai2/` 保留为预览页（`?chrome=dock` 预览停靠外壳；`/ai2` 会 308
到带斜杠的地址，否则相对资源会解析到 `/assets/`）。

**下拉控件只有一套外观**：岛内所有下拉由 `ai_ui/src/components/OmmSelect.tsx` 渲染成 OMM-ZEN 的
`.cselect` 结构（共享 `css/controls.css`，菜单 portal 到 `<body>`）；`custom-select.js` 的扫描跳过
`.cixi-ai-root`，不再包住 React 持有的原生节点。预览页因此也要加载 `controls.css`。

**每个会话的输入草稿各自保留**：composer 属于 assistant-ui 的 thread runtime，而切会话时该 runtime 会被
销毁，输入内容随之消失。`ComposerDrafts.tsx` 按会话 id 保存文本（空白新会话用 `NEW_CHAT_ID`），等
`threads.mainThreadId` 真正切到目标会话后才回填；`@` 引用与选区引用（quote）存在
`useAiSession.draftContexts`，随会话切换存/取。发送会消耗这两份草稿；发送被拒时 composer 被回填，
桥接再把文本存回，所以拒发不会吃掉草稿。

**切换面板不丢草稿**：外壳（`shell/PanelShell.tsx`）把访问过的面板都保持挂载、只隐藏非当前面板
（与对话相同的规则），所以知识库/Studio 编辑器里未保存的草稿留在组件自身状态里；不做
`sessionStorage` 回放，旧草稿不可能被恢复进另一个条目。非当前面板不注册客户端贡献、也不轮询
服务器（只渲染）；每个面板的打开参数按 id 记住（`store.panelParams`），点侧栏回来仍是原来那份。
禁用或卸载的插件面板会连同其草稿一起从挂载列表移除。

**子路径部署**：首页用 `__CRAWLER_BASE__` 把 `/assistant/island.js`、`/assistant/island.css` 挂到
页面自己的前缀（`/crawler` 反代下即 `/crawler/assistant/...`）；`island.js` 的 shim 用相对路径
`../ai2/<entry>`，构建产物的 Vite base 是相对路径，所以 `/ai2/` 与 `/crawler/ai2/` 都能加载。凡是由浏览器
自己跟随的 URL（导出页、截图 `<img>`、查看器 `<iframe>`、面板 EventSource）都经 `productUrl()` 补页面前缀；
`/api/...` 的 `fetch` 仍由 `app.js` 的包装统一补前缀，不能再补第二次；`/ai2/` 预览页没有 `app.js`，
所以只有它（存在 `#root` 时）在 `main.tsx` 里装同一个前缀包装，并从 `/api/config` 取 CSRF token、补
`X-CSRF-Token` 与 `X-Lang`，产品页不会重复。
旧的 `js/ai/*.js` 与 `css/ai.css` 已删除（ADR-007 修订）。

一轮的路径：`POST /chat` → `ChatRequest` → `HarnessWorkspace.ask` → `HarnessService.turn` →
`HarnessRunner` 把 LangGraph 的 `messages`/`updates` 投影成面板事件：
`text`、`thinking`、`tool_draft`、`tool_start`、`tool_result`、`question`、`plan`、`artifact`、`paused`、
`done`、`error`。`tool_draft` 只报“模型正在写哪个工具调用”（以及 `present_artifact` 可读出的 kind），
不带参数正文；面板据此把“正在生成提问卡片 / 工作流草稿”这类当前工作显示出来，而不是只显示笼统的“回答中”。
一轮可能包含多次模型调用与工具调用；每条 assistant 行独立持久化，按 `turn_id` 分组。
`ask_user_question` 暂停该轮，答案作为同一次工具调用的结果恢复；崩溃留下 `interrupted`。

域层不 import 引擎，只有 `ai_host/` 可以（`tests/unit/gates/test_agent_engine_boundary.py`）。

## 2. 供应商与密钥

`backend/ai/providers/registry.py` 是唯一目录；行分析器 `analyzers/llm_client.py` 也读它。

| id | 协议 | 说明 |
|---|---|---|
| `deepseek` | 原生 Chat Completions | `deepseek-flash`（V4.1 Flash 1017，1M 上下文）带 thinking、文件、安全、视觉、标题；`deepseek-v4-pro` 是纯文本 |
| `opencode_go` | OpenAI Chat Completions | 免费池随网关变化：每次打开面板都从公开的 `/inference/go/v1/models` 读取并采纳（上下文、工具、思考、视觉一起更新），代码里的清单只是离线回退；只列能用 Chat Completions 调用的模型 |
| `opencode_zen` | OpenAI Chat Completions | Console（Zen）目录：`/zen/v1/models` 每次实时读取，含 `-free` 免费档（官方说明免费档可能需要 OpenCode 客户端，拒绝时原样报出）；用 Console 自己的 Key，与 Go 订阅不同；只列 Chat Completions 模型 |
| `openrouter` | OpenAI Chat Completions | 视模型而定 |
| `ollama` | 本机 `/api/chat` | 工具与思考以 `/api/show` 的逐模型能力为准；云端按名拒绝 |

模型清单是供应商自己的事实：列表由供应商端点实时返回，不在代码里硬编码。Key 只存浏览器
`localStorage`，随请求体发送（拉模型列表走 `X-Provider-Key` 请求头，绝不进 URL），服务端仅在本次调用
持有；`ai.db` 与日志绝不写入 Key。供应商不支持的能力按名字拒绝，不静默降级。缺少 Key 的付费供应商
在 SSE 打开前就按名拒绝（`ai.keyMissing`），不会等到响应生成器里才抛出 500。

## 3. 技能

内置 18 个（`backend/ai/skills.py`）：`project`、`crawl`、`catbus`、`diagnose`、`monitor`、
`python`、`conductor`、`models`、`model_tuning`、`qualitative_coding`、`quantitative_coding`、
`analysis`、`workflow`、`charts`、`report`、`research`、`skill_author`、`developer`。

- **声明一次**：`ai/skills.py` 是唯一声明，`ai_host/harness/skills.py` 渲染成 `SKILL.md`（字节不变则不重写）。
- **显式选择钉进本轮**：面板选中的技能正文由 `HarnessWorkspace._pinned_skills` 放进**这一轮**的用户消息；
  未知 id 按名拒绝（`skill.unknown`），不会静默丢掉。
- **自动** 是“让模型从技能索引里选”，没有关键词路由、没有 BM25、没有每轮工具预算；每个已注册工具
  每轮全量下发。
- **能力技能**：每个节点/算子/图表/平台在自己的清单里声明 L1/L2；`capability_catalog` 检索、
  `capability_load` 读全文与模板。生成物由 `tools/gen_capabilities.py --check` 钉住。
- `catbus` 是本地技能（云端按名拒绝）：先问“建画布节点（第二后端选 catbus）”还是“直接调 catbus
  指令”，再用 `catbus_status` 探测适配器与 CLI，缺哪样点名哪样。

## 4. 上下文、引用与工具

- **项目事实**：`HarnessPolicy.system_prompt` 把安全级别与项目事实拼进系统提示，按
  `ai_context_scope`（off/summary/full）与 `ai_max_context_chars` 截断；设置里调。
- **`@` 引用**：面板发 `{kind, id}`；`HarnessWorkspace._reference_block` 通过
  `CaiXiHuiHost.resolve_reference` 展开为有界文本，整轮上限 `ai.reference_text.TURN_CHARS`（12,000 字符），
  超出或不可读都写明，不静默丢弃。引用文本写进本轮 user 行，刷新后可重放。
- **工具上下文**：每轮绑定 `account`/`provider`/`model`/`api_key` 与面板的 `dataset_id`/`run_id`；
  工具用它作为缺省参数（`HarnessRunner(tool_context=…)`）。
- **最小证据**：`dataset_peek`（列 + 5 行）先于 `dataset_page`（≤50 行）；`python_run` 返回样本；
  `dataset_query` 是精确聚合的白名单面，缺列/未知算子按名拒绝。
- **工具结果**：默认不截断（`ai_max_tool_result_chars=0`）；正数才截断并注明。
- **审批**：`request_approval` 是控制工具，暂停经 LangGraph `interrupt`，卡片只给“允许一次 / 拒绝”，
  答案作为同一次调用的结果返回；引擎不记忆授权，每次重新问。审批卡的 `detail` 显示目标/参数。
- **产物**：工作流、分析计划、图表规格、报告、技能草稿、插件清单、监控都由 `present_artifact`
  提议，用户点“应用”才落库；工作流草案先过结构检查与 `WorkflowEngine.validate()`。刷新后，产物卡按
  提议的 payload 与 `/artifacts` 行匹配，仍带持久 id 与应用按钮；记忆可直接应用，工作流/图表仍由画布
  自己的写入路径落库。
- **记忆**：`memories` 表由知识库面板的“记忆”页签维护；助手只能 `present_artifact(kind="memory")` 提议。
  2000 字或 200 条按名拒绝，不截断、不淘汰。
- **配方**：`recipe_runs`/`recipe_evidence` 记录步骤与证据；配方只记录进度，不裁剪工具表。
- **真机浏览器**：`browser_search` / `browser_open` / `browser_act` / `browser_screenshot` 走
  `services/browser/`，用 `crawlers.core.browser.launch` 在同一台 Chrome 上开一个**一次性 profile**
  （不抢采集的 profile 锁）。一个账号一台浏览器，按账号串行（`Session.lock`），空闲 `ai_browser_idle_seconds`
  后在下次取得时回收。站点事实（结果页结构）一站点一个文件在 `services/browser/sites/`；共享层不认识任何站点。
  地址先过 `guard.checked`（只 http/https；本机/内网/云元数据地址按名拒绝，重定向后的地址同样判定），
  每域名 `pacing` 节流；登录墙/风控是**返回的判定**而不是“0 条结果”。截图存
  `data/users/<id>/ai_browser/shots/`，由 `GET /api/ai/ws/browser/shots/<id>` 按账号提供，只保留最新
  `ai_browser_shots` 张。有已保存的平台登录时按**默认账号**的那份 Cookie 匿名种入（`session_cookies.plant`），
  永不回写 jar；命名账号不猜。
- **文献与术语**：`scholar_search` / `scholar_collect` 走 `services/browser/scholar/`，一个源一个文件
  （OpenAlex / Crossref / arXiv / PubMed 走公开接口，知网复用已实测的采集器，需要默认账号的知网登录）。
  记录归一成 `services.biblio.importer.BASE_COLUMNS`，所以检索结果与上传的 RefWorks 是同一张表，直接进文献节点；
  `scholar_collect` 是唯一会写数据的那个，写一个数据集（来源记 `browser`），不删任何东西。`term_lookup`
  走 `services/browser/terms/`：百度百科（读页面自己的 description meta，2026-12-06 实测）与中文维基 API
  两源并列，`similarity` 只报字符二元组的措辞重叠，不是“哪个对”的结论。
- **有界采集与证据**：`browser_collect` 把一次检索的前 N 条（或给定网址，≤8）逐页读成一个数据集
  （标题/链接/摘要/正文/来源/抓取时间/正文哈希/字数）；墙、空页、超时进 `failed`，**绝不当成空行存下来**。
  每次 `browser_open`/采集读过的页面由 `services/browser/ledger.py` 记一行（地址、标题、判定、字数、
  正文 SHA-256、UTC 时间）到 `ai_browser/sources.jsonl`，文件超过 2 MB 时只留最新 1000 行；
  `browser_sources` 读它。检索结果页不是出处，不入账。
- **停止与插话**：`stop` 让 runner 在下一个流式块返回 `paused`；`steer` 把指引写进
  `turn_commands`，由 `GuidanceMiddleware` 在下一次模型调用前应用。

## 5. 回合持久化与重连

- `turn_events` 是一轮的单调事件日志；`GET /turns/<id>/events?after=` 按 `seq` 续传，不缺不重。
- 每条把一轮交给浏览器的路由（`/chat`、`/turns/<id>/events`、`/retry`、`/answer`）都在宿主边缘换成
  面板的事件名（`id`/`name`/`arguments`）；续传与实时发送同名，刷新中的一轮才能把 `artifact` 落回它的
  `present_artifact` 工具块。
- 每条 assistant 行有 `status`（`streaming`/`done`/`interrupted`）；崩溃或读端消失后显示
  “这次回答没写完就中断了”。
- 待答调用存 `pending_calls`；刷新后卡片仍可回答，答案只被认领一次。**认领与续跑是两步**：认领先删行，
  续跑若失败（checkpoint 里没有那个中断，或一张卡带着多个待批动作），行和回合状态都要放回，否则一轮停在
  `awaiting_user` 而卡片已经消失，读端再没有可点的东西。
- 会话行上的 `provider`/`model` 是**最后一轮的大脑**：每次开轮都写回，`/answer`、`/retry` 与重开对话读同一行。
  面板的 `/answer`/`/retry` 也按这一行取 Key（不是输入框当前选中的供应商），暂停中切换选择器不会把另一个
  供应商的 Key 发给真正续跑的模型。
- 同一会话的第二个回合目前直接开始新一轮；`turn_inbox` 的存储/读取方法已存在但未接线（见 handoff 的已知接缝）。
- 会话 id 只用于定位，不构成授权：`/conversations/<id>` 的导出、删除、usage、停止、插话、重试都先按当前
  账号取 `get_conversation`，取不到就是 404；`_ACTIVE` 的条目带账号，`stop_scope` 也带 owner。子表
  （messages/turn_events/turn_commands）没有 account 列，所以 `delete_conversation` 只有在 account-scoped
  的 conversation 行真的删掉时才删它们。

## 6. 运行监控

`present_artifact(kind="monitor")` 提议条件，用户选“自动分析”或“只通知”；侧栏可手动填同一份规则。
`GET /monitors/catalog` 从 `ai.monitors` 的 `EVENTS`/`STATUSES`/`OUTCOMES` 给出可选名字，前端不持第二份表。
`runtime.run_events` 发布 `run.started`/`node.finished`/`run.finished`；匹配后写一条持久投递，达到
`max_triggers` 自动结束。事件只含 id、状态、计数，不含爬取正文；浏览器轮询投递，自动分析用浏览器里的
Key 发起一轮对话，服务端从不自行花钱。投递的 ack **只在消息真正发出之后**写（不是入队时）：面板在忙时先入队，
而入队只活在这一页，关掉页面就没了——ack 早了等于把一条没人问过的通知划掉。

## 7. 桌面版、网页版与云端

| 能力 | 桌面版 | 本地网页版 | 云端网页版 |
|---|---|---|---|
| 会话、技能、声明式插件、文件上传、监控 | ✅ | ✅ | ✅ |
| DeepSeek / OpenCode Go / OpenRouter | ✅ | ✅ | ✅ |
| 本机 Ollama、用户本机文件 | ✅ | ✅ | ❌ 按名字拒绝 |
| 工作文件夹（读/写/导入数据集）、白名单命令 | ✅ | ✅ | ❌ 按名字拒绝 |
| Python 库 / 执行 / 节点（需 `ai_allow_python`） | ✅ | ✅ | ❌ 按名字拒绝 |
| 读仓库源码（`developer`） | 只读 `source/` 快照（若构建携带） | ✅（需 `ai_allow_code_context`） | ❌ 按名字拒绝 |
| 本地代码插件 | ✅ | ✅ | ❌ 按名字拒绝 |

判决只来自 `backend/ai/environment.py`：`Config.CLOUD_MODE` + `machine.is_frozen()`；前端不猜。
桌面构建通过 `desktop/frozen_modules.source_snapshot_datas` 携带只读源码。

## 8. 工作文件夹、命令与 Python

- `ai_host/harness/files.py` 的 `WorkspaceView` 把一个会话的工作文件夹记在会话行（`workspace_dir`），
  没绑定时回落到账号偏好 `workspace.root`；路径解析后必须留在根内，`..`/绝对路径/越界符号链接按名拒绝。
  `ai/workspace.py` 只管本机磁盘/挂载点浏览、系统文件夹对话框与表文件导入。
  `/workspace/browse` 列出本机磁盘/挂载点，`/workspace/pick` 调系统文件夹对话框；云端不提供。
- 会话侧栏按工作文件夹分组：会话行只公开 `workspace_label`/`workspace_group` 与 `workspace_kind`
  （`folder`/`group`/`auto`/空），绝对路径 `workspace_dir` 永远不出服务端；会话自己的沙箱目录（`auto`）
  统一进“未分组”，折叠状态按账号记在浏览器偏好里，搜索同时匹配标题与文件夹名。
  工作文件夹面板在有当前会话时读写**该会话**的绑定，没有会话时才改账号默认根；行菜单的
  “移动到工作文件夹…”走同一个对话框与 `POST /conversations/<id>/workspace`，接口回带更新后的会话行。
- 文件夹上的三个动作都不需要浏览器知道路径：组头的“+”（`POST /conversations` 带 `workspace_from=<组内任一会话>`，
  服务端复制绑定）、把会话拖到另一个组头（同一端点改为 `from_conversation=<锚点会话>`）、组头徽标显示该组里
  待你回答的卡片数。归档列表用同一套分组。来源 id 不是本账号的按 404 拒绝，路径始终留在服务端。
- `workspace_import` 走上传面板同一套解析器；`run_cmd` 不是 shell，只接受白名单可执行文件、无管道/重定向、
  超时与输出上限。
- Python 脚本库 `services/python_scripts.py` 同时服务 AI 与画布；执行契约是
  `CIXI_INPUT`/`CIXI_OUTPUT`（JSON Lines）+ `CIXI_ARGS`，不是沙箱。解释器顺序：
  `CIXI_PYTHON_BIN`/`AI_PYTHON_BIN` → `ai_python_path` → `.venv` → `sys.executable` → PATH。
- 插件：声明式包是数据，安装/启用/卸载只写当前账号 `ai.db` 的插件记录，并按账号生效：
  - `skill-pack` → 本轮技能表；
  - `tool-pack` → 本轮工具表（`builtin=False`），每个工具声明 `url`/`allowed_hosts`/`method`/`parameters`；
    调用只允许声明的主机、不跟随重定向、密钥只能写 `env:NAME`（值从不入库）、响应截断并标注；
  - `mcp-server` → 安装时做一次 `initialize` + `tools/list`，工具名与 schema 记在安装行；每轮按记录绑定，
    调用时重新握手并 `tools/call`（当前只支持 http 传输）；
  - `provider-pack` → OpenAI 兼容端点与模型清单，按账号解析（选择器列出、聊天门按 id 取用，密钥照常在面板填）；
  - `kind:"code"` → 账号 `ai_plugins/` 下的本地 Python 文件（`register(registry)` 可加工具/供应商/技能），
    在本进程执行、不是沙箱：只允许本机/管理员安装，云端按名拒绝；文件按 mtime/大小缓存，出错时该包跳过并
    在控制台说明。

## 9. HTTP 端点（唯一前缀 `/api/ai/ws`）

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/chat` | SSE 一轮（`?stream=0` 为 JSON） |
| GET | `/turns/<id>` · `/events` · `/steps` · `/trace` | 回合记录、续传事件、步骤、轨迹 |
| POST | `/answer` · `/stop` · `/steer` · `/retry` · `/command` | 恢复问题、停止、插话、重试、宿主命令 |
| GET | `/pending` · `/inbox` | 待答问题 / 邮箱 |
| GET/POST | `/conversations` | 列表（`?q=`、`?archived=1`、`limit/offset`）/ 新建 |
| GET/PATCH/DELETE | `/conversations/<id>` | 详情（含 `turns`/`active_turn`）、改名/置顶/归档、模型/技能、删除 |
| POST | `/conversations/<id>/workspace` · `/context` · `/export` | 绑定工作目录 / 上下文预览 / 导出（HTML 是 OMM-ZEN 排版的静态页：Markdown 正文 + `ui_block` 表格与卡片） |
| GET | `/bootstrap` · `/health` | 面板首屏 / 健康检查 |
| GET | `/providers` · `/providers/<id>/models` · `/balance` | 目录、模型列表、余额 |
| GET | `/runtimes` · `/runtimes/<id>/models` | 外部 Agent 目录（含未安装原因）/ 它自己的模型列表 |
| POST | `/providers/<id>/test` | 一次最小流式往返 |
| GET/POST | `/memories` · `/artifacts` · `/files` · `/skills` · `/plugins` · `/monitors` | 各自的列表/新增 |
| POST | `/artifacts/preview` · `/artifacts/<id>/apply` · `/chart/preview` · `/workflow/validate` | 预览与应用 |
| POST | `/rerun` | 从已保存文件重跑失败节点及其下游 |
| GET | `/references` | `@` 引用候选（`references` 键） |
| GET | `/workspace` · `/workspace/browse` | 工作文件夹状态（可带 `?conversation_id=`）/ 目录选择器（同样可带，从该会话的文件夹开始） |
| POST | `/workspace/pick` · `/settings` | 系统文件夹对话框 / 设置写回 |
| GET/POST | `/recipes` · `/recipes/start` · `/recipes/skip` | 配方 |
| GET | `/monitors/catalog` · `/monitors/events` | 事件词汇 / 待投递 |
| GET/POST | `/python/status` · `/python/scripts` · `/python/run` | 解释器、脚本库、跑样本 |

## 10. 测试

- `tests/unit/ai/test_harness_*.py`：引擎适配、投影、策略、插件、配方、monitor、workspace、parity。
- `tests/unit/ai/` 其余：目录、序列化、脱敏、技能、运行时矩阵、产物校验/预览、数据集授权、Python、轨迹。
- `tests/api/test_ai_workspace_surface.py`、`tests/api/test_harness_switch.py`：真实 app 的 HTTP 表面。
- `tests/api/test_ai2_preview.py`：`/ai2` 产物、首页挂载点与 `/assistant/island.js|css` 可服务。
- `tests/integration/test_ai_workspace_live.py`：已随旧面板删除；真实回答/停止的覆盖走 `live_ollama` 套件。
- `tests/unit/frontend/test_frontend_ai_js.py` + `harness_ai_workspace.mjs`：真实解码器/渲染器、chip、禁用原因。
- `tests/unit/gates/test_agent_engine_boundary.py`：只有 `ai_host/` 可 import 引擎。

## 11. 外部 Agent（CodeBuddy / OpenCode）

一轮可以不由本产品的模型执行，而交给用户已经登录的 CLI：`opencode acp` 或 `codebuddy --acp`
（ACP v1，nd-JSON over stdio）。**模型、工具循环和额度是它的；会话、事件流、工具卡与产物仍是我们的。**
它仍是一条正常的 LangGraph 回合（一个节点），所以停止、重试、分支、事件续传都不变。

- **声明在 `backend/ai/agents/`**：`spec.py` + `registry.py` + 一条 `opencode.py`/`codebuddy.py`；
  站点事实（命令、参数、每档权限的启动开关）只在这两个文件里。`ai/agents/` 不 import 引擎。
- **权限在发送前选**：`read`/`project`/`full`。**不暂停等人点**——外部 prompt 进行中不能跨重启续答，
  暂停就等于这一轮死掉；需要逐次确认时它自己的权限模式（CodeBuddy 的 `--permission-mode`）与回合答复
  共同生效。`project` 只允许改项目目录内的文件，执行命令仍拒绝；`full` 才放开。
- **工具面按档给**：`session/new` 带本机 MCP（`http://127.0.0.1:<PORT>/api/mcp`，请求头 `X-Cixi-Turn`）。
  这三档就是权限：`read` 只列只读操作；`project` 再加画布/工作流/数据集的 `write:project`（不含执行与删除）；
  `full` 全部放开，`approval` 的“花钱/销毁”操作在这一档视为你发送前已经同意。另有 `present_artifact`——
  产物仍由面板“应用”才落库。档位不在请求头里，而是本进程按 turn 记着（`ai/agents/consent.py`），
  外部 Agent 无法自己升级；回合结束即失效。
- **会话**：ACP 的 session id 记在 `turns.runtime_session`；下一轮 `session/load` 复用（失败则新会话，
  并把最近对话作为前缀文本）。它自己的 transcript 不是本产品历史的权威。
- **拒绝按名**：未安装（带 `CIXI_OPENCODE_BIN`/`CIXI_CODEBUDDY_BIN` 与安装提示）、未登录
  （`ai.runtimeAuth`，去它自己的终端登录一次）、云端（`ai.runtimeCloud`）、超时、协议错误。
  不读取、不复制任何凭证。
- **测试**：`tests/unit/ai/test_acp_client.py` 用脚本化子进程覆盖流式/权限/取消/认证；真机只验证
  “能跑通”，并且**只用免费模型**（`opencode/*-free`）。

## 12. 未实现

语音输入输出、OCR、后台常驻智能体、代码插件沙箱、每轮联网搜索开关。以上能力未声明，不在代码中假装存在。
