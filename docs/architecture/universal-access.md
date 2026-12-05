# 通用 AI 接入与无头核心

本文是 [ADR-009](ADR-009-operation-first-universal-access.md) 的设计展开：采析绘如何同时被人和任意
Agent 使用。目标不是“再做一个 Agent”，而是让采析绘的学术能力**一次声明、处处可调**：

- 内置 Agent（LangGraph + Deep Agents）用它；
- ChatGPT 网页 / Codex / WorkBuddy / Kimi / DeepSeek Harness / Claude 通过 **MCP** 或 **CLI** 用它；
- 人通过**可视化画布**用它；
- 脚本与企业系统通过 **OpenAPI** 用它。

## 1. 目标与非目标

**目标**

1. 一个无头核心（headless core），不依赖 Flask、不依赖某个 Agent 宿主。
2. 一份能力声明，投影为 MCP tools、CLI 命令、OpenAPI 路径、SDK 类型与技能文档。
3. 项目目录是可读、可 diff、可被外部 Agent 直接编辑的；画布与 CLI 改同一份文件。
4. 外部 Agent 不需要安装采析绘的前端，也不需要理解内部 57 个工具；它只需要看到按任务分组的
   约 25 个操作。
5. 本地优先：无云服务器也能完成全部工作；ChatGPT 网页通过用户自己的隧道连接本机。

**非目标**

- 云主机、多端同步、云浏览器、SSH GPU 编排（ADR-008 明确排除）。
- 自研 Agent 引擎或聊天 UI（ADR-006/007）。
- 为每个宿主维护一份单独的插件代码；宿主差异只存在于生成的 bundle 与连接配置。
- 把所有内部实现细节暴露给外部；暴露面是“操作”，不是模块。

## 2. 宿主矩阵（2026-12 事实）

| 宿主 | 原生接入 | 传输 | 认证 | 安装方式 | 本机可用 |
|---|---|---|---|---|---|
| **ChatGPT 网页** | 远程 MCP（Plugins → Add custom MCP server） | Streamable HTTP / SSE | OAuth / 无 / 混合；支持 Secure MCP Tunnel | 公网 HTTPS `/mcp` 或 OpenAI 隧道 | 需隧道 |
| **Codex / ChatGPT 桌面** | MCP + `AGENTS.md` + Skills | stdio / Streamable HTTP | Bearer / OAuth | `codex mcp add` 或 `config.toml`；`.agents/skills` | 是 |
| **WorkBuddy** | Connector：MCP + Skill，或 CLI + Skill | stdio / SSE / Streamable HTTP | OAuth（服务端）或用户自填 token | `connector-meta.json` + `mcp.json` / `cli.json` + `skills/` | 是 |
| **Kimi Code / Kimi Work** | 插件：MCP + Skills + Agents | stdio / HTTP / SSE | MCP 自身认证 | `kimi.plugin.json` + `skills/`；`/plugins install` | 是 |
| **DeepSeek Harness (DSH)** | MCP 客户端插件 | stdio / Streamable HTTP | Header / 环境变量 | `cordis.patch.yml` 一行 `@deepseek-ai/dsh-mcp-client` | 是 |
| **Claude / Claude Code** | MCP + Skills | stdio / HTTP | OAuth / 无 | `.mcp.json` / `claude mcp add`；`SKILL.md` | 是 |
| **采析绘桌面版** | 内置 Agent + assistant-ui 岛 | 进程内 / HTTP + SSE | 本机 | 自带 | 是 |

关键结论：

- **MCP 是共同面**。除 ChatGPT 网页要求远程 MCP 外，其余宿主都支持本机 stdio；WorkBuddy/Kimi 还支持
  把 CLI 包成连接器。
- **ChatGPT 网页不能直连 localhost**。官方路径是 Secure MCP Tunnel（或用户自己的 HTTPS 隧道）；这是
  部署前置，不是采析绘的云依赖。
- **Skills 是共同的教学层**。所有宿主都认 `SKILL.md`（Codex/Kimi/WorkBuddy/Claude）；ChatGPT 通过
  plugin 的 skills 使用同一份内容。

### 现状与差距（2026-12）

已有的 `backend/services/mcp.py` + `tools/mcp_server.py` 已经是一个可用的 MCP 服务：协议
`2025-06-18`，stdio 与 `POST /api/mcp`（含 `Mcp-Session-Id`、Bearer token、`Accept: text/event-stream`
的一帧 SSE），工具面直接取 `ai.tools.TOOLS`（约 45 个，除控制工具）。

差距：

| 项 | 现状 | 目标 |
|---|---|---|
| 协议 | 2026-07-28（回显客户端版本） | 保持；补 elicitation/审批 |
| 传输 | stdio + POST；GET 405 | 补 Streamable HTTP 的 GET/DELETE 与可恢复流 |
| 工具面 | 操作投影：57 个领域工具 + 13 个手写操作（project/operation/dataset preview/run log） | 按任务收敛到约 25 个；内部执行器不变 |
| 描述 | 工具原描述 + `readOnlyHint`/`destructiveHint`/`idempotentHint`/`openWorldHint` | 补“何时不用”、示例与拒绝码 |
| 资源/提示 | 无 | `cixi://` resources；每个技能一个 prompt |
| 宿主包 | `tools/gen_host_bundles.py` 生成五种 | 真实宿主安装跑通 |
| CLI | `python tools/cixi.py`（操作生成） | 打包后的 `cixi` 可执行 |
| 项目状态 | 数据库 + 画布 | `.cixi/` 文件 + revision，画布是编辑器 |
| 审批 | 7 个花钱/销毁操作带 `approval`：CLI `--yes`、宿主拿本机授权码、`request_approval`；（`project.json` 的 `agents.allowed_groups` 限定外部宿主的操作组） | 项目边界的面板入口已可用（文件面板“Agent 边界…”） |
| 审计 | `<账号>/audit.jsonl` + `operation.audit` 查询（脱敏、裁剪） | 保留期设置与导出 |


## 3. 总体架构

```text
  人                     外部 Agent                        企业/脚本
  │                      │                                 │
  ▼                      ▼                                 ▼
┌──────────────┐   ┌──────────────────────┐   ┌──────────────────┐
│ 桌面版/画布   │   │ ChatGPT / Codex /    │   │ OpenAPI 客户端   │
│ assistant-ui │   │ WorkBuddy / Kimi /   │   │ (GPT Actions、   │
│ 岛 + SSE     │   │ DSH / Claude         │   │  内部系统)        │
└──────┬───────┘   └──────────┬───────────┘   └────────┬─────────┘
       │ /api/ai/ws + HTTP     │ MCP (stdio/HTTP)        │ HTTPS
       ▼                       ▼                         ▼
┌──────────────────────────────────────────────────────────────────┐
│                        surfaces/（薄适配层）                      │
│  mcp_server     cli        openapi      agui      bundles         │
└──────────────────────────────┬───────────────────────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│                     operations/（能力即操作）                      │
│  清单：id/kind/schema/permissions/annotations/examples/errors     │
│  投影：MCP tools、CLI commands、OpenAPI、SDK types、技能文档        │
└──────────────────────────────┬───────────────────────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│  services/：projects、datasets、workflows、runs、analysis、       │
│  charts、biblio、paper、crawlers、python、ai                     │
└──────────────────────────────┬───────────────────────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│  storage/：项目文件 + SQLite 索引/运行记录 + 内容寻址产物           │
└──────────────────────────────────────────────────────────────────┘
```

内置 Agent 不直接持有工具表：它从 `operations/` 取“内置面”的操作，与外部面共用服务层。这样外部
Agent 与内置 Agent 的能力不会分叉。

## 4. Operation Manifest（唯一声明）

一条操作只写一次，字段约束由内核校验。示例：

```python
Operation(
    id='dataset.preview',
    kind='dataset',
    title='Preview a dataset',
    description='Column names, row count and the first N rows. Use before any heavier read.',
    input_schema={
        'type': 'object',
        'properties': {
            'dataset_id': {'type': 'string'},
            'rows': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 5},
        },
        'required': ['dataset_id'],
    },
    output_schema={'type': 'object'},
    annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
    surface=('mcp', 'cli', 'openapi', 'internal'),
    permissions=('dataset:read',),
    errors=('dataset.unknown', 'dataset.empty'),
    examples=(...),
)
```

硬规则：

- `id` 稳定、命名空间化（`dataset.*`、`workflow.*`、`run.*`、`analysis.*`、`chart.*`、`biblio.*`、
  `paper.*`、`crawl.*`、`project.*`）；改名是破坏性变更。
- 每个操作声明 **只读/幂等/破坏性**；MCP 的 `annotations` 与 CLI 的 `--yes` 都从这里来。
- 所有错误是稳定码 + 可读句子；不把 traceback 交给外部 Agent。
- 写入类操作必须有 `--dry-run`（CLI）与 `dry_run`（MCP/HTTP）路径，返回将写什么。
- 分页/上限是 schema 的一部分，不靠文档约定。
- 清单只依赖标准库与内核，不 import pandas/Selenium/Flask。

投影规则：

| 投影 | 生成物 | 说明 |
|---|---|---|
| MCP | `tools/list` 的 tool 定义、`annotations`、`outputSchema` | 外部 Agent 的第一入口 |
| CLI | `cixi <group> <verb> --json` | 本地/脚本/WorkBuddy CLI 连接器 |
| OpenAPI | 3.1 路径与 schema | GPT Actions、企业系统 |
| SDK | Python 类型 + TypeScript 类型 | 前端/插件 |
| Skills | 每个任务域的 `SKILL.md` | 教学层，不复制参数表 |

## 5. MCP 面

**服务名**：`cixi`（工具名 `cixi_*`；宿主会自动加命名空间，例如 DSH 的 `mcp__cixi__dataset_preview`）。

**传输**：`cixi mcp serve --stdio`（本地）与 `cixi mcp serve --http 127.0.0.1:8765`（Streamable HTTP，
给隧道/远程宿主）。默认只监听 loopback；远程必须显式 `--allow-remote` + token。

**服务器 instructions**（前 512 字符自包含，Codex 会作为全局指导）：

> 采析绘是本机的学术研究工作台。先 `dataset_preview` 再读更多；运行会持久化并可续跑；写入优先通过
> 产物/工作流文件，危险操作会请求确认。不要把整张采集表塞进上下文。

**工具分组（约 25 个，不是内部 45 个的镜像）**：

| 组 | 工具 |
|---|---|
| 项目 | `project_open`、`project_status`、`project_list` |
| 数据 | `dataset_import`、`dataset_list`、`dataset_preview`、`dataset_query`、`dataset_export` |
| 工作流 | `workflow_list`、`workflow_read`、`workflow_validate`、`workflow_run`、`workflow_update` |
| 运行 | `run_status`、`run_log`、`run_stop`、`run_resume`、`run_rerun_node` |
| 分析 | `analysis_run`、`analysis_steps` |
| 图表 | `chart_types`、`chart_render` |
| 文献 | `biblio_import`、`biblio_build` |
| 成稿 | `paper_build`、`report_render` |
| 采集 | `crawl_capabilities`、`crawl_start`（需要会话，按名拒绝缺失） |
| Python | `python_scripts`、`python_run` |
| 产物 | `artifact_list`、`artifact_apply` |

规则：

- 只读工具默认自动允许；`crawl_start`、`workflow_run`、`run_stop`、`artifact_apply`、`paper_build`
  等写入/花费类工具带 `destructiveHint`，由宿主审批。
- 会话（Cookie/登录）不能由远程调用凭直觉获得：`crawl_start` 只接受本机已有的会话，缺失时按名拒绝
  并给出 `cixi crawl login <platform>` 的提示。
- 资源：`cixi://project`、`cixi://dataset/{id}`、`cixi://workflow/{name}`、`cixi://run/{id}`、
  `cixi://schema/{operation}`、`cixi://docs/{path}`；资源只读。
- Prompts：每个技能一个 prompt，供支持 prompts 的宿主使用（DSH 目前不支持 prompts，不影响 tools）。
- MCP App（ChatGPT 内嵌 UI，可选）：一个只读的“运行/产物”小组件；画布不做进聊天窗口。

## 6. CLI 面

```text
cixi init [dir]                        # 创建 .cixi/ 项目
cixi project status|list|open           # 项目
cixi dataset import <file> --name ...   # 导入
cixi dataset preview|query|export ...   # 读取/导出
cixi workflow list|read|validate|run|resume
cixi run status|logs|stop|rerun-node
cixi analysis run|steps
cixi chart types|render <spec>
cixi biblio import|build
cixi paper build <project> --template journal
cixi crawl capabilities|start|login
cixi python run <script>|scripts
cixi mcp serve [--stdio|--http ADDR]
cixi serve [--port]                     # 本地 HTTP/SSE
cixi bridge tunnel                      # ChatGPT 网页的本机桥接说明/检查
cixi skills export --host codex|kimi|workbuddy|claude|chatgpt
cixi doctor
```

统一约定：

- 所有命令 `--json` 输出机器可读结果；`--project` 指定根；`--yes` 是本机主人对“花钱/销毁”操作的确认；
  写入类 `--dry-run`。宿主没有 `--yes`，只能拿本机授权：`cixi approval grant <digest>`（见 §8）。
- 退出码：`0` 成功、`2` 参数错误、`3` 拒绝（权限/会话/校验/待授权）、`4` 运行失败、`5` 环境缺失。
- 命令是操作的投影，不另写业务逻辑；`cixi` 可以被 WorkBuddy 的 `cli.json` 直接包成连接器。
- `cixi approval list` 看还没用掉的授权；授权单次、10 分钟有效。
- 长任务默认后台运行并返回 `run_id`；`--wait` 才阻塞。

## 7. 项目目录与画布

```text
my-paper/
├── .cixi/
│   ├── project.json         # 名称、默认模型、权限、导出目录
│   ├── workflows/           # 画布文件（JSON，带 revision）
│   ├── datasets/            # 数据集库 datasets.db（导入的表；任务按内容哈希去重）
│   ├── runs/                # 运行台账 runs.db（行、日志、续跑索引都在里面）
│   ├── exports/             # 图表、报告、LaTeX、PDF、分组
│   ├── agent/               # 预留：会话按项目打标但不落盘（见下），产物/记忆仍在账号
│   └── cache/               # 可删缓存（模型/网页/渲染）
├── notes/                   # 人写的笔记，Agent 可读
└── paper/                   # LaTeX 源与图
```

- **workflow JSON 是唯一画布状态**：节点、连线、参数、`revision`。画布保存时 `If-Match: revision`，
  CLI/MCP 修改时同样递增；冲突按名拒绝（`workflow.revision_conflict`），不静默覆盖。
- 画布是文件的编辑器/查看器，不是数据库的另一个副本；打开文件、保存文件、运行都走同一服务层。
- **打开项目后，随项目走的是四样东西**：`workflows/`、运行台账 `runs/runs.db`、数据集库
  `datasets/datasets.db`、产物 `exports/`。运行记录、数据集、图表/报告都写进项目目录，关闭项目后回到
  账号目录；因此运行中或排队时拒绝切换（`project.busy`），不会把台账从正在写入的 worker 脚下移走。
- **AI 会话按项目分，但不落进项目目录**（决策 16）：`ai.db` 仍在账号，新增会话记下当时的项目根，面板
  与会话列表只显示当前项目的会话，关闭项目回到账号级会话；在另一个项目里继续一条会话按名拒绝
  （`conversation.otherProject`）。理由：项目目录可能被压缩、发给合作者或交给外部 Agent，聊天记录是
  个人数据，不应随工作产物一起流出去。
- **数据集按项目隔离，不做回退**：打开项目后列表/导入都属于该项目，账号库里已有的数据集在项目内按
  “找不到”拒绝（不静默回退），关闭项目就回来。项目 `datasets/` 里的表按内容哈希去重，跨项目复制同一份
  表得到同一个 id，但读取只认当前库。
- cookies、账号档案、AI 会话与计划任务属于人，不随项目走。
- 外部 Agent 可以直接读写 `notes/`、`paper/` 与 `.cixi/workflows/`；采析绘的操作保证 schema 与
  revision，不阻止外部编辑。

## 8. 权限、审批与审计

- **调用方身份**：`cli`（本机用户）、`mcp`（stdio 或 HTTP 宿主）、`internal`（内置助手）。审计行记录
  调用方、账号、操作与参数摘要。
- **能力范围**：项目级 `project.json` 的 `agents.allowed_groups` 声明**外部宿主**可用的操作组（如 `dataset`、
  `run`）；不在名单里的操作按名拒绝（`project.forbidden`），有边界的项目不能由宿主切换或改写边界
  （`project.open/init/close/policy_write` 仍是主人的动作），本机 `cixi` 与面板不受限。读写边界用
  `cixi project policy` / `cixi project policy_write`（未知组按名拒绝，`project.groupUnknown`，消息里列出
  本构建的全部组）。目录边界目前是结构性的：所有写操作都落在 `paths.active()` 决定的项目
  `workflows/`、`exports/` 里，没有接受任意路径的写操作。
- **审批**：花钱或销毁数据的操作在声明上带 `approval = True`（运行、重跑节点、删除、套用结果/编码、
  取整表数据）。同意必须来自**人**，三条通道各自成立：
  - CLI：`cixi … --yes`，就是本机主人自己的确认；
  - 内置助手：`request_approval` 卡片（交互中断，答案以工具结果回来）；它的工具集是
    `surfaces/agent.py`（全部产品 `ToolSpec` + `surface` 含 `internal` 的手写操作），**不经过**操作层
    审批门——内置调用本来就在人这一侧，模型判断要确认时显式要卡片；
  - 外部宿主：第一次调用返回 `approval.required`，消息里带 `cixi approval grant <digest>`。摘要是
    “操作 + 这组参数”的哈希，主人在本机执行该命令后，原样重试一次即通过；授权**单次、10 分钟有效、
    只对那次调用**，不能被重放到别的操作或别的数据上。宿主只讲 MCP，因此它没有铸造授权的通道。
- **审计**：每次写操作写一行到 `<账号>/audit.jsonl`（时间、调用方、账号、操作、参数摘要、结果码、
  run_id、dry_run），同一行也照旧进 `ai.auditLog` 的 `logs/app.log`。摘要脱敏 key/token/password 并截断；
  查询用 `operation.audit`（最新在前，可按操作/调用方过滤）。账本按大小裁剪，不无限增长。
- **密钥**：模型 Key 只在调用期持有；MCP/CLI 从环境或本机配置读取，不写项目文件。
- **会话**：浏览器登录会话按平台/账号存在应用数据目录；远程调用只能使用已有会话，不能新建登录。

## 9. 本地桥接（ChatGPT 网页）

ChatGPT 网页只接受公网 HTTPS MCP。我们不运营云，提供两条路：

1. **OpenAI Secure MCP Tunnel**（推荐）：用户在本机运行隧道客户端，把
   `cixi mcp serve --http 127.0.0.1:8765` 关联到自己的 ChatGPT 工作区；不暴露公网端口。
2. **用户自有隧道**（Cloudflare Tunnel / ngrok / frp）：`cixi mcp serve --http 127.0.0.1:8765 --token …`
   + 隧道；必须 HTTPS、token/OAuth、最小权限。

`cixi bridge tunnel` 检查：MCP initialize、`tools/list`、token、TLS、审批路径，并打印可直接粘贴到
ChatGPT Plugins 的 URL 与认证说明。它不代替用户开隧道，也不上传任何数据。

## 10. 技能导出（一份源，五种宿主）

`skills/<domain>/SKILL.md` 是唯一源；`cixi skills export --host …` 生成：

| 宿主 | 目标目录/文件 |
|---|---|
| Codex | `.agents/skills/<name>/SKILL.md`（仓库级）或 `~/.agents/skills/` |
| Kimi | `.kimi-code/skills/` + `kimi.plugin.json` 的 `skills/` |
| WorkBuddy | Connector 包 `skills/<name>/SKILL.md` + `connector-meta.json` |
| Claude | `.claude/skills/` 或 `~/.claude/skills/` |
| ChatGPT | plugin 包的 skills（与 MCP 同一 plugin） |

技能只写：何时用/不用、输入输出、调用哪个 CLI/MCP 操作、失败怎么读、验收。参数表由清单生成，
技能不复制，避免漂移。

## 11. 实施顺序（可重写，不背旧包袱）

| 阶段 | 内容 | 验收 |
|---|---|---|
| P0 契约 | `Operation` 数据类、注册表、投影器骨架；把 5 个只读操作（capability/dataset/workflow/run）接上（**进度：注册表 + 70 个操作 + `cixi` CLI + MCP 投影已落地**） | 同一操作在 CLI 与 MCP 的名称/参数/错误一致 || P1 CLI + MCP | `cixi` 命令树、stdio MCP、`--json`、错误码；WorkBuddy/Codex 本地连接跑通（**进度：stdio MCP 已改为操作投影，宿主包生成器已落地；真实宿主安装待做**） | Codex 与 WorkBuddy 各完成一次“导入→预览” |
| P2 项目目录 | `.cixi/` 布局、revision、运行/产物记录；画布改为读写文件（**进度：`.cixi/` + project 操作 + revision + 画布/运行/数据集/产物绑定已落地；AI 会话按项目过滤但留在账号（决策 16）**） | CLI 改工作流后画布能打开，冲突按名拒绝 |
| P3 能力覆盖 | 节点/算子/图表/文献/成稿全部操作化；生成 OpenAPI、SDK 类型、技能 | 能力矩阵无空格；OpenAPI 通过校验（**已完成**：节点/算子/图表/平台走目录+执行动词，文献 `biblio.sources`/`biblio.build`（导入复用 `workspace.import`），成稿 `paper.build`/`report.render`；`surfaces/spec.py` 渲染 OpenAPI 3.1、Python/TypeScript 类型、每组技能与 `docs/operations/coverage.md`，`api/operations.py` 提供目录/文档/逐操作调用；freshness 与“无空格”由 `tests/unit/operations/test_operation_projection.py` 守住） |
| P4 写入与审批 | run/crawl/artifact/paper 写操作、dry-run、审批、审计（**进度：审批三条通道 + 审计账本/查询 + 项目边界（`agents.allowed_groups`）+ 项目写 dry-run 已落地**） | 未审批的写调用按名拒绝；审计行可查 |
| P5 宿主 bundle | Codex/Kimi/WorkBuddy/Claude 安装包与技能导出；ChatGPT 隧道文档 | 四个宿主各完成一次真实任务 |
| P6 前端切换 | assistant-ui Elements 源码 + 自有 SSE（不引入 AG-UI）；构建物由 `/assistant/island.js|css` 挂进首页（**已完成：旧 `js/ai/*.js` 已删除，`/ai2` 保留为预览**） | 功能/视觉 parity；旧 AI 模块删除 |
| P7 插件生态 | 能力包（manifest + 可选 entrypoint）、远程 MCP 提供者、注册表 | 第三方包可安装/禁用/卸载，不越权（**已完成**：五种 kind 都可安装/启用/卸载——技能、HTTP 工具、远程 MCP、OpenAI 兼容 Provider、本地代码插件；账本按账号，贡献进本轮 overlay，无进程级共用表；工具包限主机/只写环境变量名/响应截断；代码插件只允许本机/管理员，云端按名拒绝） |

## 12. 风险与对策

- **宿主格式漂移**：MCP 是稳定层；bundle 生成器是薄层。每次宿主升级只改生成器与文档，不改服务。
- **工具太多导致选择错误**：外部面按任务分组（约 25 个），内部工具不直接暴露；描述写“何时用/不用”。
- **写操作误伤**：annotations + dry-run + 审批 + 审计 + 项目边界；默认只读。
- **ChatGPT 网页不可达**：明确要求隧道；`cixi bridge tunnel` 自检；不假装本机可被公网调用。
- **画布与 CLI 并发**：revision 乐观锁；冲突拒绝而不是覆盖。
- **重写范围过大**：按操作切片迁移，旧 Flask 路由保留为薄壳直到对应操作通过；每一步都有 CLI/MCP
  的黑盒验收，不以“代码看起来迁移了”为完成。

## 13. 会删除/改写的旧路径

- ~~`api/ai_workspace.py` 里的工具表与能力清单副本~~ → 已是操作注册表的投影。
- ~~内置 Agent 的 `ai/tools/*` 重复描述~~ → 同一份 `ToolSpec` 声明，助手工具面在 `surfaces/agent.py`；
  工具模块保留执行器。
- ~~画布保存的数据库中心路径~~ → 项目文件 + revision。
- ~~`docs/ai_workspace.md` 的“45 个内部工具”叙述~~ → 已是“每个已注册工具每轮全量下发”。
- 任何“只为一个宿主存在”的连接代码 → 生成器 + 连接配置。
