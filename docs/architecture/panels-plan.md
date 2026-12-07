# 面板插件化与工作区重写：P13 实施计划

> 状态：**P13 已收口（2026-12-07）**，P13.0–P13.9 全部落地；之后的改动按本文契约与
> [ADR-010](ADR-010-panels-as-plugins.md) 进行。本文是执行计划，只有在“代码 + 测试 + 文档/技能 +
> 门禁 + 收口”全部通过后才勾选对应项。
>
> 一句话：**面板是插件，宿主只懂契约。** 服务端把“内置 + 已安装插件 + 账户布局 + 宿主能力”
> 合成一张 boot map；island（React 岛）与 classic（零构建经典页）两个宿主读同一份目录，
> 各自按 renderer 加载。面板的动作就是操作，启用即能力，停用即撤下。

## 1. 目标与非目标

### 目标

1. 抽出面板内核：`PanelManifest` 契约、注册/健康/启用门、boot map、profile/patch、插件账本。
2. 现有 **AI 工作区 10 个面** 与 **经典页底部 11 个面** 全部迁入同一契约（用户选择 B：
   同一批迁进同一套架构，不保留两套）。
3. 新增 5 个面板及配套工具/技能：**内容展示（viewer）**、**产物（artifacts）**、
   **TODO（todos）**、**知识库（knowledge）**、**Git（git）**。
4. 迁移完成即删除旧结构：Studio 硬编码 tab、App 布尔量、`DOCKED_PANELS` 手写名单、`ui` 贡献、
   引擎包里的插件账本，以及描述旧面板结构的文档段落。

### 非目标

- 不引入 Cordis / Node 插件运行时；不把 agent loop、provider 传输、会话日志插件化
  （ADR-006 的引擎边界不变）。
- 不把经典页 11 个面板改写成 React；**统一的是契约与框架**，渲染器可以是各宿主的原生实现。
- 不做云端多端同步、面板在线市场、云端代码面板。
- 不改 `F:/python_project/ai-agent-framework`。

## 2. 从 DeepSeek Harness 借的六条

| DSH 机制 | 采析绘落点 |
|---|---|
| 一切皆插件；注册是可逆副作用 | 统一贡献账本（`ExtensionRegistry` 的 owner/unregister）+ 面板/工具/技能/预览/命令 |
| Cordis 服务注入、按依赖激活 | 复用现有注册表；面板声明 `requires`（宿主能力）与 `permissions` |
| Profile + Bundle + patch 分层 | 面板 profile + 账户布局 + 项目 patch；`cixi panel dump` |
| 客户端半部 + `__DSH_BOOT__` + `/plugins/<id>/client.js` | `GET /api/panels` + 两宿主 + `import()` 懒块 + 本地代码面板路由 |
| 能力 seam：定义 / 提供 / 消费 | `Operation` 定义；`services/*` 实现；面板·工具·CLI·MCP 消费 |
| 插件管理器 + 命名失败态 | `plugins` 面板 + boot map 的 `health`；未知渲染器出“为什么不可用”卡片 |

不借的：Cordis 运行时、npm 包分发、第三方插件在云端以宿主权限执行。

## 3. 契约 v1

### 3.1 `PanelManifest`

声明文件：`backend/capabilities_kernel/panels/<id>/manifest.py`，只 import 标准库与内核。

| 字段 | 含义 | 校验 |
|---|---|---|
| `id` | 稳定 id，等于目录名 | `^[a-z][a-z0-9_]{2,31}$`，唯一 |
| `title_key` / `icon` | 标题 i18n key；图标名 | 中英齐全；icon ∈ 固定表 |
| `placements` | 每个宿主一条 `Placement(host, region, order, renderer, min_width)` | `(host, region)` 在宿主区域表内；`required` 只能出现在 `chat`/`settings` |
| `capabilities` | 宿主能力（`user_files`/`cmd_exec`/`python_exec`/`browser`/`ollama`） | ⊆ `ai.environment.capabilities()` |
| `permissions` | `read:knowledge` 等 | ⊆ 权限词表；是所引用操作权限的并集 |
| `resources` | 只读操作 id | 宿主门禁：已注册且 `readOnlyHint` |
| `actions` | 写操作 id | 宿主门禁：已注册且非只读；审批由操作声明 |
| `tools` / `skills` | 贡献的 AI 工具/技能 | 存在，且全局只被一个面板声明 |
| `context_key` | 注入系统提示的段落 | ≤2000 字符/面板 |
| `local_only` | 云端按名拒绝 | 与 `capabilities` 不矛盾 |
| `version` | 面板契约版本 | 当前 1 |

`problems()` 按字段命名**结构**缺陷：内置声明让测试红，插件安装返回 400；运行时只呈现 `health`，
绝不白屏。跨注册表的事实（操作是否存在、只读与否、工具/技能/预览是否注册、权限并集）由宿主门禁
`tests/unit/panels/test_cross_registry.py` 检查，并在调用时按名拒绝（`panel_host.dispatch`）：
清单在内核加载时，产品还没有注册它的操作。

### 3.2 两个宿主的区域

| host | region | 例子 |
|---|---|---|
| `island` | `main` / `side` / `settings` / `inline` | chat、sessions、settings、artifact 卡 |
| `classic` | `dock` / `floating` / `settings` | console、runs、cookies、设置页 |

同一个面板可以有两个 placement（`settings` 在两个宿主各一条）。`schema` 渲染器在两个宿主各实现
一份通用渲染（list / detail / actions / stats）；`client` 只允许 `island`，且仅本地/管理员。

### 3.3 boot map（唯一 wire）

```json
{
  "rev": "sha256:…",
  "api": 1,
  "profile": "workspace",
  "environment": {"kind": "local_web", "capabilities": {"cmd_exec": true}},
  "entries": [
    {
      "id": "knowledge",
      "owner": "builtin",
      "title_key": "panel.knowledge.title",
      "icon": "book",
      "enabled": true,
      "health": {"state": "active"},
      "placements": [
        {"host": "island", "region": "main", "order": 40,
         "renderer": {"kind": "builtin", "id": "knowledge"}, "min_width": 720}
      ],
      "capabilities": ["user_files"],
      "permissions": ["read:knowledge", "write:knowledge"],
      "resources": ["knowledge.search", "knowledge.read", "knowledge.collections"],
      "actions": ["knowledge.write", "knowledge.delete"],
      "client": null
    }
  ],
  "profiles": [{"id": "workspace", "label_key": "panel.profile.workspace"}]
}
```

- `GET /api/panels?host=island|classic`：同一份 map 的宿主视图；`rev` 覆盖整张表，配 `ETag`/304。
  `host=all` 是同一函数的 every-host 视图，由 `catalog.boot` 统一翻译（路由与 `panel.list` 共用一处）。
- 客户端严格解析：未知成员、缺字段、未知 renderer → 该面板 `failed:<reason>`，其余照常启动。
- 每次安装/启停/布局变更都换 `rev`，前端整表重取（面板 ≤30，无需增量补丁）。
- 变更流：安装/启停/卸载与 `profile`/`hidden`/`order` 变化发布 `panel.changed`，island 订阅
  `/api/panels/events` 后重取（保留当前面板）；只切 `active` 不发事件，否则每次点击都要重取。

### 3.4 权限词表

现有：`read:project/canvas/dataset/run/docs/code/web`、`net:http`、`provider:custom`、`code:execute`。

新增：`read:knowledge`、`write:knowledge`、`read:todos`、`write:todos`、`read:git`、`write:git`、
`read:workspace`、`write:workspace`、`read:artifacts`、`write:artifacts`、`spawn:process`。

门禁：每个权限至少被一条操作使用；每条操作的权限都在词表内；面板声明是引用操作权限的并集。

### 3.5 Profile 与 patch

```text
内置 profile（backend/panel_host/profiles.py）
  workspace  chat · knowledge · todos · viewer · artifacts · git · skills · python · plugins
  research   chat · knowledge · viewer · artifacts · skills
  focus      chat
  minimal    chat（+ 必需面板）
账户 patch   data/users/<uid>/panels.json  {profile, hidden[], order[], active, state{}}
项目 patch   <project>/.cixi/panels.json    {require[], order[]}（只能要求可见与排序）
CLI overlay  cixi panel ...（一次性，不落盘）
```

`cixi panel dump` 打印有效树与每个字段的来源层（`builtin`/`account`/`project`/`cli`）。

### 3.6 健康

`active | disabled | failed | missing`。`failed` 的原因：
`manifest`、`renderer_missing`、`client_missing`、`client_failed`（浏览器模块加载/执行抛错，
由 island 的错误边界就地渲染）、`requires:<cap>`、`cloud_refused`、`operation_missing`。
栏杆显示圆点，点开是“为什么 + 停用/重试”。

### 3.7 版本

`PANEL_API = 1`；插件清单继续用 `extensions.manifest.API_VERSION`。契约变更走 ADR + `doctor`
警告 + 一个弃用窗口，不做双读。

### 3.8 客户端半部的额外贡献

一个 `renderer: client` 的面板，其浏览器代码（`client` 指向的 ES 模块）除默认导出组件外，还可以命名导出：

```js
export default function Board(props) { … }
export const commands = [{ id: 'board.refresh', title: '刷新看板', run() { … } }]
export const previews = [{ kind: 'board_card', async apply(artifact, host, options) { … } }]
export const toolUIs = [{ name: 'board_lookup', render: LookupCard }]
```

- 注册是**有主**的：面板挂载时登记，卸载时只撤销它自己的行（`shell/contributions.ts` 的 owner 作用域）。
- 一个批次先整批校验再写入：重名会让这一批一行都不登记（调用方拿不到 disposer）。
- 重名按名拒绝；内置的命令/预览/工具卡优先，贡献只能新增名字，不能替换产品的。
- 清单与 boot map 都不再列这些名字：模块导出就是唯一声明，避免“清单说有一个命令、代码里没有”的死名。

## 4. 服务端

### 4.1 文件地图

```text
backend/
├─ capabilities_kernel/
│  ├─ panel.py                     # PanelManifest + Placement + problems()（stdlib only）
│  ├─ panels/<id>/manifest.py      # 24 份内置声明（见 §6）
│  ├─ registry.py                  # + 面板发现（目录名、重复、版本）
│  └─ generate.py / doctor.py      # + 面板行（矩阵、docs 索引、doctor）
├─ panel_host/                     # 宿主，只懂契约
│  ├─ catalog.py                   # boot map（内置+插件+布局+健康）；rev/ETag；按账户缓存
│  ├─ layout.py                    # profile / 账户 patch / 项目 patch
│  ├─ dispatch.py                  # resource/action → operations.run
│  ├─ access.py                    # 启用面板 → 工具/技能/上下文/操作
│  ├─ profiles.py                  # 内置组合
│  ├─ health.py                    # 命名失败态
│  └─ events.py                    # panel.changed（SSE，一个发布点）
├─ api/
│  ├─ panels.py                    # GET /api/panels、PATCH /layout、POST /<id>/call、
│  │                               # GET /<id>/client.js、GET /events
│  └─ documents.py                 # 查看器字节流：Range/ETag/MIME 白名单/沙箱头
├─ services/
│  ├─ plugins/                     # 搬：账本、安装、冲突、一次性迁移
│  ├─ knowledge/                   # FTS5、集合、引用、导入
│  ├─ todos/
│  ├─ git/                         # argv 构造、执行、锁、仓库发现
│  └─ documents/                   # 来源解析器 registry
├─ ai/
│  ├─ tools/{knowledge,todos,git,documents}.py   # artifacts 扩展现有 exports.py
│  ├─ previews/file.py             # present_artifact(kind="file")
│  ├─ skills.py                    # +5 技能
│  ├─ context.py / reference_text.py   # + knowledge 引用
│  └─ capability_docs.py           # 由 ai/knowledge.py 改名（P13.6 已完成）
└─ ai_host/harness/
   ├─ plugins.py                   # 只留 overlay 构建
   └─ tools.py                     # 按启用面板过滤 registry
```

### 4.2 插件账本搬家

- 新账本：`services/plugins/ledger.py`，账户级 `plugins.json`（原子写、容量上限、`account` 字段）。
  首次读取把旧 `prefs` 行（`ai_host/harness/plugins.py:34`）一次性迁入并删除旧行（一次性迁移，
  不是兼容层）。
- `services/plugins/install.py`：清单校验、冲突检查、`panel-pack` 安装、`unregister_owner`。
- `ai_host/harness/plugins.py` 保留 `skill_overlay` / `tool_overlay` / `provider_overlay`，从
  `services.plugins` 读账本；引擎 → 领域是允许的方向。

### 4.3 启用门（内核唯一钩子）

- `capabilities_kernel.operations.set_access_gate(fn)`：应用启动时由 `panel_host` 安装；
  `run()` 在审批前调用，返回拒绝文案或空串。停用面板后，`knowledge.*` 等按名拒绝
  （`panel.disabled`），CLI/MCP 同样生效。
- 工具/技能/上下文：`panel_host.access.withdrawal(account)` 一次读出停用面板撤下的
  `tools` / `skills` / `paragraphs`；`ai_host/harness/factory._graph` 按它过滤工具表与技能声明、
  把段落追加到系统提示，并把这组名字放进 graph 缓存键（停用/恢复都重建，不会复用还带着旧工具
  的图）。技能目录由 `skill_files.sync` 跟着声明增删：生成过、现已不再声明的 `SKILL.md`
  连同空目录删除，手写（无 `source_id`）目录不动。
- 未知技能/工具仍按名拒绝，停用面板拥有的操作按名拒绝（`panel.disabled`）。

### 4.4 经典宿主

- 新文件 `backend/static/js/panel-host.js`，在 `index.html` 中先于面板模块加载：
  - `PanelHost.register(id, {trigger, dom})`：每个页面自带渲染器的面板一行（11 个底部面板保留自己的
    DOM 与开关函数）；
  - `PanelHost.ready()`：`GET /api/panels?host=classic`，严格解析；失败只打印一条命名错误；
  - `PanelHost.open(id)` 保持“底部停靠一次只开一个”的规则；`closeDock()` 取代手写循环；
  - `PanelHost.dockIds()` 由目录生成；**状态栏按钮也由目录生成**：`classic/dock` 的 `schema` 面板
    （即没有页面代码的已安装数据面板）得到一个自己的按钮，页面自带按钮的面板不重复生成；
    停用/卸载时按钮隐藏或移除，且已打开的数据面板会被关掉（停用后它的操作也已被拒，留着
    只会显示旧数据）；重新启用时手写按钮重新显示，全页没有第二份面板名单；
  - 变更流 `GET /api/panels/events`：安装/启停/布局变化后经典页重取 boot map，新按钮即时出现；
  - 未注册渲染器、`requires` 不满足、云端拒绝 → 不渲染，`plugins` 面板说明原因。
- `workflow.js` 的 `DOCKED_PANELS` 与 `closeDockedPanels` 手写名单删除；底部停靠的 resize 句柄仍是
  页面代码（位置/尺寸 prefs 不变）。`classic` 宿主仍保留 `floating` 区域，但目前没有面板声明它。
- 11 个底部面板保留各自的 DOM 与渲染代码，只补注册与声明；面板本身不是“旧实现”，
  旧的是那张手写名单与散落的开合逻辑。
- `tests/frontend/harness_panels.mjs` 的 id 名单改由 Python 读取 registry 后传入；测试同时断言
  “停靠集合 == 目录中的 `dock` 条目”，第二个名单消失。

## 5. 前端

### 5.1 island 外壳

```text
ai_ui/src/
├─ shell/  boot.ts · catalog.ts · store.ts · PanelShell.tsx · PanelRail.tsx
│          PanelOutlet.tsx · SchemaPanel.tsx · PanelHealth.tsx · registry.ts
└─ panels/<id>/index.tsx        # 每个面板一个目录
```

- `import.meta.glob('./panels/*/index.tsx')` 生成“id → loader”，不需要第二份列表。
- 未知 renderer → 命名卡片；`chat` 是 `required`，切面板时保持挂载（`display:none` +
  `aria-hidden`），正在跑的回合不受影响；其余面板离开即卸载。
- `min_width` 大于当前 dock 宽度时自动全屏（记忆在 prefs），提供“回到对话”。
- 深链：`/ai2?panel=knowledge`；页面侧 `CixiAiPanel.openPanel(id, params)`，`openStudio` 删除。
- 命令面板、工具卡、产物卡：内置行留在各自的书写处（palette 动作、`host.ts` 的 apply 链、
  `App.tsx` 的 `BUILTIN_TOOL_UIS`），客户端半部导出的行进 `shell/contributions.ts` 的有主三表。

### 5.2 注册表

- `registry.ts`：只有 `panelRenderers`（`import.meta.glob` 的 id → loader）。
- `contributions.ts`：`commands`、`previews`、`toolUIs` 三张有主表，登记/撤销见 §3.8。
- `schema` 面板 v1 只支持 `list` / `detail` / `stats`（只读），不支持任意表单与代码；写动作需要
  client 半部或内置渲染器，因此数据包没有触发写入的路径。内核也拒绝这种声明：
  `PanelManifest.problems()` 不接受 schema 面板的 `actions`，`schema.operation` 必须是它的
  `resources` 之一（否则数据包能把“读”指到写操作上）。
- `client` 面板：`lazy(() => import(/* @vite-ignore */ entry.client))`，仅本地/管理员；
  云端 `/client.js` 404。

## 6. 迁移清单（24 份面板声明 = 20 个现有面 + 4 个全新面）

| 面 | panel id | host / region | 处理 |
|---|---|---|---|
| 对话 + 输入框 | `chat` | island / main | required，默认，回合中不卸载 |
| 会话侧栏 | `sessions` | island / side | 徽标 = 待答问题数 |
| 设置 | `settings` | island / settings + classic / dock | 两个 placement，各自渲染器 |
| Studio · 技能 | `skills` | island / main | 用户/内置/分叉/删除 |
| Studio · 记忆 | `memory` | island / main | 已并入 `knowledge` 的“记忆”页签（P13.6），独立面板删除 |
| Studio · Python | `python` | island / main | 脚本列表/编辑/运行/安装 |
| Studio · 插件 | `plugins` | island / main | 升级成插件管理器 |
| Studio · 产物 | `artifacts` | island / main | 与运行导出合并（P13.4） |
| 运行监控 | `monitors` | island / side | 轮询移进 store，常开 |
| 工作目录 | `workspace` | island / settings | 头部 chip 作为快捷入口 |
| 控制台 | `console` | classic / dock | 注册 + 声明 |
| 运行记录 | `runs` | classic / dock | 注册 + 声明 |
| 导出产物 | `exports` | classic / dock | 注册 + 声明（与 `artifacts` 共服务） |
| 数据集 | `datasets` | classic / dock | 注册 + 声明 |
| 画布文件 | `workflows` | classic / dock | 注册 + 声明 |
| 登录与 Cookie | `cookies` | classic / dock | 注册 + 声明 |
| 词表 | `lexicon` | classic / dock | 注册 + 声明 |
| 定时任务 | `schedules` | classic / dock | 注册 + 声明 |
| 进程 | `processes` | classic / dock | 注册 + 声明 |
| 文献计量 | `biblio` | classic / dock | 注册 + 声明 |

新增/升级（5）：`viewer`、`todos`、`knowledge`、`git`（4 个全新面，island / main），以及由 Studio 页签升级的 `artifacts`（已在上面 20 个面内）。

## 7. 五个新面板

> 统一约定：状态在 `services/<domain>`；面板只经 `POST /api/panels/<id>/call` 调操作；写操作
> 走 `operations.run` 的审计，破坏性操作 `approval=True`；两端 i18n；三平台测试。

### 7.1 内容展示 `viewer`（P13.4）

- **句柄**：`hmac(SECRET_KEY, source|id|account)` 的 base64url，每次响应现签，不落库；数据库只存
  `source + id`。篡改按名拒绝（`document.badHandle`）。
- **来源**：`exports`、`dataset`、`workspace`（仅工作目录根内）、`knowledge` 附件、会话附件；
  每个来源自己回答 `stat/read/allowlist`，解析后必须 `is_relative_to(root)`。
- **路由**：`GET /api/documents/<handle>`（Range 206、ETag/304、MIME 白名单、
  `X-Content-Type-Options: nosniff`）、`GET …/meta`。
- **渲染**：PDF 同源 `<iframe>`（原生阅读器；失败给下载），CSV 窗口化表格，MD 复用
  `markdown-text.tsx`，TXT `<pre>`，图片 `<img>`，JSON 折叠；HTML 不内联，只下载。
  **不打包 pdf.js**；文本抽取在服务端用已安装的 `pypdf==6.1.1`。
- **AI**：`document_meta`、`document_read`（文本 ≤256KB/次；PDF 按页抽取，页数/字符上限）；
  技能 `evidence_reader`。

### 7.2 产物 `artifacts`（P13.4）

- **合并三类**：运行产物（`run_files` + `export_group` + `node_assets` lineage）、提案产物
  （`ai.db` artifacts，今天的 Studio 页签）、知识附件（只读链接）。
- **操作**：`artifact.tree/stat/lineage`（只读）、`artifact.mount`、`export.delete`（审批）；
  列表/下载/预览全部走 `services.exports`，面板不重新扫描目录。
- **UI**：分组树 / 列表 / 详情（元数据 + 预览 + 打开、下载、在文件夹显示（仅本地）、挂载、
  删除、就此问 AI）。
- **AI**：`export_list`（已有）+ `artifact_lineage`；技能 `artifact_librarian`；
  新增 `present_artifact(kind="file")` 卡片，点开即在 `viewer` 打开。

### 7.3 TODO `todos`（P13.5）

- **与 Plan 分开**：Plan 是模型本轮任务的步骤（`update_plan` / `agent-plan.tsx` / `turn_events`）；
  TODO 是用户持久清单（`todos.db`）。AI 只在明确要求时新增，完成必须用户确认；卡片上的
  “→ 待办”由用户点击，写入 `origin='plan'`。
- **存储**：`services/todos/`（`paths.scope().data_dir/todos.db`）：
  `todo_lists`、`todos(id, list_id, title, notes_md, status, priority, due_date, tags, sort_order,
  origin, conversation_id, turn_id, created_at, updated_at, completed_at)`。
- **操作/工具**：`todo.lists/list/add/update/complete/delete`（删除审批）；
  `todo_list/add/update/complete`；技能 `todo_keeper`。
- **UI**：清单栏杆（今天/即将到期/全部）、快速添加、行内编辑、拖拽排序、到期过滤；不做看板。

### 7.4 知识库 `knowledge`（P13.6）

- **边界**：`ai/knowledge.py` 改名 `ai/capability_docs.py`（能力文档）；`ai_host/store/memory.py`
  的**记忆**在面板里作为第二个页签（读/删，存储不合并）；会话附件不复制。
- **存储**：`knowledge.db`（账户级 + `project` 标签）：`collections`、`entries`、`links`、
  `attachments`、`entries_fts`（FTS5）。启动探测 FTS5，不可用按名拒绝（`knowledge.ftsMissing`），
  不做 LIKE 降级。
- **操作/工具**：`knowledge.collections/search/read/write/import`、`knowledge.delete`（审批）；
  `knowledge_search/read/write/delete`；技能 `knowledge_curator`；`@knowledge:<id>` 引用
  （`reference_candidates` / `resolve_reference` 增加一种）。
- **导入**：PDF（pypdf，默认 200 页 / 200k 字符）、MD/TXT、CSV（表头 + 前 N 行摘要 + 行数）。
- **UI**：集合树 / 条目列表 / 编辑器 + 预览、标签、反向链接、来源跳转；从查看器/对话选区
  “存入知识库”；记忆页签。

### 7.5 Git `git`（P13.7）

- **仓库**：打开的项目根 → 会话工作目录 → 手动选择（仅本地）；绝不默认安装目录。
- **执行**：只接受 argv，`cwd=repo`，`GIT_TERMINAL_PROMPT=0`、`GIT_PAGER=cat`、
  `-c core.quotepath=false`；`procs.popen_kwargs()`；30s 超时；输出按字节读后 UTF-8 解码；
  每仓库一把锁。
- **不提供**：`clean -fdx`、`push --force`、`reset --hard`、任意 shell；`discard` 只接受显式路径。
- **操作/工具**：只读 `git.status/diff/log/branches`；写 `git.stage/unstage/commit/stash/pull
  --ff-only/checkout/branch_create/init`；审批 `git.push/discard/amend`；
  `git_status/diff/commit/push/pull/branch`；技能 `repo_steward`。
- **UI**：分支/领先落后、变更列表（勾选暂存）、diff、提交框、操作行 = 按钮 + 命令行 + 复制；
  非快进 pull 与脏工作区 checkout 按名拒绝。

## 8. 工具 / 技能 / 操作 / 事件

| 面板 | AI 工具 | 技能 | 只读操作 | 写操作（审批） |
|---|---|---|---|---|
| viewer | `document_meta`、`document_read` | `evidence_reader` | `document.meta/read` | — |
| artifacts | `export_list`、`artifact_lineage` | `artifact_librarian` | `artifact.tree/stat/lineage` | `artifact.mount`、`export.delete`（审批） |
| todos | `todo_list/add/update/complete` | `todo_keeper` | `todo.lists/list` | `todo.add/update/complete`、`todo.delete`（审批） |
| knowledge | `knowledge_search/read/write/delete` | `knowledge_curator` | `knowledge.collections/search/read` | `knowledge.write/import`、`knowledge.delete`（审批） |
| git | `git_status/diff/commit/push/pull/branch` | `repo_steward` | `git.status/diff/log/branches` | `git.stage/commit/stash/checkout/…`、`git.push/discard/amend`（审批） |

面板不声明事件订阅：实时性由 monitor 通道（`runtime.run_events` → `ai.monitors`）与
`panel.changed` 变更流承担，面板数据在打开时读取；将来需要面板级事件刷新时按新决策加回字段，
不再保留一个没有消费者的声明。

技能正文要点：先读后写、带来源、删除前确认、不 force/clean、TODO 完成需用户确认、
Viewer 只声称读过实际读过的页/行。

## 9. 安全与跨平台

- **能力即权限**：面板声明的权限是引用操作的并集；`operations.run` 是唯一门（审批 + 审计）。
- **审批**：`approval=True` 的操作在面板里必须经过确认卡（显示参数/命令）；与
  `request_approval` 同一语义。`SameSite=Lax` 阻止跨站 POST 携带会话；面板写路由只接受同源 JSON。
- **本地/云端**：`ai.environment.capabilities()` 唯一裁决；`git`、`workspace`、`python`、代码面板
  在云端按名拒绝并隐藏入口，JS 不持有第二份意见。
- **路径**：句柄 + 每来源根目录 allowlist + 解析后 `is_relative_to`；拒绝 `..`、绝对路径、
  符号链接逃逸。
- **代码面板**：仅本地/桌面、管理员、安装前明确警告“以本进程权限运行”；云端 404。
- **跨平台**：git 用 `shutil.which('git')` + `CIXI_GIT_BIN`；argv 不用 shell；输出按字节；
  路径用 `pathlib`；三平台 CI 跑临时仓库；PDF 夹具三平台一致。

## 10. 测试与门禁

| 层 | 用例 |
|---|---|
| 契约 | `problems()` 每个字段；重复 id；未知 renderer/operation/tool/skill；`schema` 与 `client` 互斥；权限并集 |
| 宿主 | boot map 形状/`rev`/ETag；账户隔离；profile/patch 优先级；损坏 `panels.json` 按名拒绝；停用撤下工具/技能/操作 |
| 路由 | `/call` 的未知面板/未知操作/非本面板操作/权限不足/审批/禁用；`client.js` 云端 404；文档句柄篡改/越界/Range |
| 领域 | FTS 搜索；TODO 顺序/到期/Plan 边界；Git argv/锁/非快进/凭据；知识导入截断 |
| 前端 | Vitest（新增）：boot 解析坏数据、catalog 合并、未知 renderer；node harness：`PanelHost` 名单、`embed` 新命令；Selenium：栏杆来自 boot map、切换面板、命名失败卡、关闭面板像素消失、回合中切面板不断流 |
| 门禁 | 面板 × 测试矩阵；工具/技能/预览/命令各只被一个面板声明；i18n 双语言；`doctor` 面板问题为 0；bundle 预算（单 chunk ≤400KB，总量 ≤2MB）；`test_ai2_build.py` 覆盖 `src/panels` |
| 收口 | 全量 fast + 设备层 + 三平台 CI + `/smoke-verify`；没有“跳过也算绿”的读数 |

## 11. 批次与退出条件

| 批次 | 内容 | 退出条件 |
|---|---|---|
| **P13.0 契约与红门** | 本 ADR/计划、manifest/boot map schema、权限词表、i18n 域、rewrite-plan 决策行；先写红门 | 门禁能对“缺声明/引用不存在操作”报红；产品行为零变化 |
| **P13.1 服务端内核** | `capabilities_kernel/panel.py` + 24 份声明；`panel_host/*`；`api/panels.py`；账本搬迁；启用门 | `GET /api/panels` 对新账户返回完整 map；`/call` 跑通一个只读操作；停用撤下工具；单测/接口绿；`doctor` 0 |
| **P13.2 island 外壳 + 9 面迁移** | `shell/*` + `panels/*`；删 Studio；`openPanel`；`panels_v1` 开关（owner + remove_by） | 岛从 boot map 启动；9 面可达；未知渲染器命名卡片；像素断言；回合中不断流；parity 绿后删旧 App |
| **P13.3 classic 宿主 + 10 面迁移** | `panel-host.js`；删 `DOCKED_PANELS`/手写关闭循环；11 个面板注册；浮窗读目录；harness 改目录驱动 | 停靠集合由目录生成；开合/高度规则不变；菜单同源；“两个名单”的测试断言通过 |
| **P13.4 viewer + artifacts** | 文档来源注册表、`api/documents.py`、`viewer`、`artifacts`、`kind=file` | PDF/CSV/TXT/MD 从产物与知识草稿打开；遍历/篡改/范围；设备层 PDF 夹具 |
| **P13.5 todos** | 存储、操作、工具、面板、Plan 桥、技能 | Plan/TODO 不共享存储；完成语义；拖拽持久；双语言 |
| **P13.6 knowledge** | FTS 存储、集合/引用、导入、面板、`@knowledge`、记忆页签合并 | 搜索/片段；PDF 导入截断；项目标签；删除审批 |
| **P13.7 git** | argv 服务、操作、工具、面板、技能 | 三平台临时仓库；无 shell；非快进拒绝；审批；凭据零泄漏 |
| **P13.8 生态** | `panel-pack`、`panels` 贡献、schema 两宿主、本地代码面板、`plugins` 面板、`cixi panel`、`panel.list`（全部已落地：`panel-pack`、`panels`、两个宿主的 schema 渲染器、client 面板及其 `commands/previews/toolUIs` 导出、插件管理器健康行、`cixi panel list/dump/set`、`panel.list/dump/set`） | 安装示例数据面板即出现/可停用/健康；卸载撤销注册；云端拒绝代码面板；CLI dump |
| **P13.9 收口** | 全量门禁、设备层、三平台、文档删除/改写、README、桌面载荷 | 关闭门禁全绿；无“需要改的文件” |

依赖：P13.1 → P13.2 / P13.3；P13.2 → P13.4–P13.7；P13.3 可与 P13.4+ 并行；P13.2/P13.3 → P13.8。

## 12. 过期即删

| 对象 | 删除时机 |
|---|---|
| `ai_ui/src/Studio.tsx` 及 tab 联合 | P13.2 |
| `App.tsx` 的面板布尔量与条件渲染 | P13.2 |
| `App.tsx` 的 `defineToolkit` 字面量、`ToolUIs` 的 kind 链 | P13.2（改为注册表） |
| `CixiAiPanel.openStudio` 与调用点 | P13.2 |
| `workflow.js` 的 `DOCKED_PANELS`、手写 `closeDockedPanels` | P13.3 |
| `harness_panels.mjs` 的 id 名单 | P13.3 |
| `extensions/manifest.py` 的 `ui` 贡献 | P13.1（按名拒绝旧声明） |
| `extensions/registry.py` 的空表（只留使用中的 kind） | P13.1 |
| `ai_host/harness/plugins.py` 的账本半边 | P13.1 |
| `ai/knowledge.py`（改名 `capability_docs.py`） | 已删除（P13.6） |
| `docs/ai_workspace.md`、`docs/frontend_modules.md`、`docs/ARCHITECTURE.md`、ADR-007 中描述旧面板结构的段落 | 对应批次改写，不留“旧架构说明” |
| `panels_v1` 开关 + 旧 App | parity 绿后 |

## 13. 风险与非目标

| 风险 | 对策 |
|---|---|
| 契约会变 | 版本化 + 弃用窗口 + `doctor` 报旧声明；不双读 |
| 第三方代码面板 = 全权限 | 默认只做数据面板；代码面板本地/管理员 + 警告；云端拒绝 |
| Git 破坏性/凭据 | 只做允许动词；无 shell/force/clean/reset；审批 + 显式路径 + 摘要审计 |
| 原生 PDF 阅读器差异 | iframe + 下载兜底；抽取在服务端 |
| 面板多了变慢 | ≤30 条；懒加载；单 chunk 预算；停用即卸载 |
| “一切皆插件”过度 | 引擎/循环/provider 传输不插件化；只补界面贡献与账本 |
| 迁移期双前端 | `panels_v1` 开关带 owner/remove_by，parity 绿即删 |

非目标：Cordis/Node 运行时、云端同步、在线市场、把经典 11 面板改写成 React、改
`ai-agent-framework`。

## 14. 已确认决策

| # | 决策 | 选择 |
|---|---|---|
| 1 | 面板范围 | 所有面板（AI 10 + 经典 11 + 新 5）统一到同一份契约；经典 11 个同一批迁移（用户选 B） |
| 2 | 知识库作用域 | 账户级 + 项目标签；需要时导出 Markdown 进项目 |
| 3 | 停用语义 | 撤下工具/技能/操作/上下文；数据保留 |
| 4 | 第三方面板 | 数据型 `schema` 面板 + 本地管理员 `client` 面板；云端拒绝代码 |
| 5 | PDF | 原生 iframe + `pypdf` 抽取；不打包 pdf.js |
| 6 | Git 默认仓库 | 项目根 → 工作目录 → 手动选择 |
| 7 | 架构新鲜度 | 旧面板结构与旧文档随批次删除，不保留双份 |
