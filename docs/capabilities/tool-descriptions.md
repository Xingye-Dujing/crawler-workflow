# AI 工具描述规范与目录

> 工具是模型能做的**动词**，也是它的全部权限面。本页是 `backend/ai/tools/` 各模块的人工页；
> 机器可读的唯一真源是各贡献模块末尾的 `TOOLS` 元组，`ai.tools.TOOLS` 只是它们的合并字典
> （`policy.py`/`shared.py` 不贡献 `TOOLS`；框架通用工具与控制工具见 `ai_host.adapter.FRAMEWORK_TOOLS`）。
> 门禁 `tests/unit/gates/test_tool_descriptions.py` 拒绝：名字里没有域前缀、描述短于 40 字、
> 参数超过 8 个、任何叫 `code`/`script`/`command` 的自由文本参数、权限不在已知动词里、本页漏列或多列。

## 命名

`<域>_<名词>[_<限定>]`，例如 `dataset` / `run` / `workflow` / `export` / `model` / `code` / `skill` / `ai` /
`capability` / `catbus` / `chart` / `analysis` / `process` / `apply` / `request` / `rerun` / `workspace` / `python`。

- 名字要让小模型**按名字选得出来**：`dataset_query` 比 `query` 好，`query` 会与分析算子词汇撞车。
- 同一域的动作按同一顺序出现（读 → 写 → 删除），因为技能白名单和提示词里也按这个顺序读。
- 控制工具（`ask_user_question` / `update_plan` / `present_artifact` / `request_approval` /
  `recipe_start` / `recipe_skip`）由框架拦截，不在本目录里，也不在本包的 `TOOLS` 里。

## 三条硬规则

1. **参数 ≤ 8 个，且没有一个是可执行文本。** 需要代码就写 Python 脚本走 `ai_allow_python` 的脚本面，
   不要给只读工具加 `code` 参数——那会把读工具变成执行面。
2. **读写分离。** 读工具返回有界 JSON；写工具只生成**产物**（用户应用）或受审批的确切调用。
   `dataset_query` 是这条的样板：它是一张封闭的算子表，不是“跑一段 pandas”。
3. **描述里必须有“什么时候不该用”。** 例：`dataset_peek` 说“够了就停”，`workflow_stop` 说
   “没在跑也安全”，`rerun_node` 说“不会把画布加载回来”。缺这句话，模型会一路读到整张表。

## 目录（按模块）

### `catalog.py` — 这个构建会什么

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `ai_coverage` | read:project | 能力→AI 入口矩阵；缺格是产品缺口，不是提示词问题——不要用它猜某一个节点怎么用 |
| `docs_search` | read:project | 本仓库文档的关键词检索（最多 8 段、每段有界）；知道能力 id 时用 `capability_load`，不要把整页读进来 |
| `capability_catalog` | read:project | 一级能力文档目录（id、一句摘要、何时用/何时不用）；不要拿它当正文 |
| `capability_load` | read:project | 二级能力正文（步骤、例子、模板、重新渲染的参数表）；不确定一个能力时才读，别把全部能力都读进来 |
| `catbus_status` | read:project | 第二采集后端的工具链探测；只读，**绝不安装** |
| `chart_catalog` | read:project | 图表注册表与各图所需列 |
| `analysis_catalog` | read:project | 分析算子清单与列契约 |
| `process_catalog` | read:project | 处理节点各 operation 的可选开关（含 `significance/sig_method=chisquare`）；与运行门禁读同一张表 |

### `datasets.py` — 有界地读数据

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `list_datasets` | read:project | 本账号数据集列表；只用来找 id，**不要用它回答行数/均值**（那是 `dataset_query`） |
| `dataset_profile` | read:project | 列、类型、缺失、样本；永不返回整表 |
| `dataset_peek` | read:project | **先看这个**：5 行、120 字截断；足够就停 |
| `dataset_page` | read:project | 需要某一页时才用；行预算来自账号设置与本次授权 |
| `dataset_sample` | read:project | 与 page 同形，默认更小；列与 offset 都尊重 |
| `request_dataset_access` | ask（永远要审批） | 为本次会话申请行预算；它只登记授权，不会自己放大预算 |
| `dataset_query` | read:project | 精确的量化问题（count/mean/groupby/filter…）；**别用 peek 的 5 行估一个数**，也别为了算数把整表拉下来 |

### `runs.py` — 一次运行

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `list_runs` | read:project | 最近的运行记录；找 run id 用，**不要用它解释失败或重跑**（`app_errors`/`run_status`/`rerun_node`） |
| `run_status` | read:project | 一次运行 + 每节点状态；诊断前先读它 |
| `run_console` | read:project | 持久控制台的尾部 |
| `app_errors` | read:project | 后端日志尾部 + 最近失败/部分运行；先看它，再提修改 |
| `apply_node_result` | write:project | 确认用户编辑过的节点结果，供 `rerun_node` 重放 |
| `apply_codebook` | write:project | 保存用户编辑过的码本为新版本，再重跑编码节点 |
| `rerun_node` | write:project | 从**保存的文件**重跑失败子树；不会把画布加载回来，画布变了按名拒绝 |

### `canvas.py` — 画布的单点修改

改一个节点、加一条线，不要去重写整份文件。这些动词只改它命名的那一处，保存前过
`workflow_draft.problems`（类型、params 形状、连线端点），**不做**运行期完整性校验——画布允许有还没填参数的节点。
它们写的是**已保存文件**，不是浏览器里的未保存草稿；`reload_required` 说页面是否需要重新打开，
`warning=canvasDirty` 说页面里还有未保存改动。

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `canvas_add_node` | write:project | 加一个节点，返回新 id；种子参数来自节点类型。类型不确定先 `workflow_schema`；不是用来替代整图生成的 |
| `canvas_update_node` | write:project | 改一个节点的标题/参数（合并，不替换）/坐标；**类型不可改**，要换类型就加新节点再连线 |
| `canvas_remove_node` | write:project | 删一个节点并连带删掉所有碰到它的线；最后一个节点拒绝删除 |
| `canvas_connect` | write:project | 连一条线；重复连线返回 `created=false`，不自环。不要用它猜端口，本产品的连线只有 from/to |
| `canvas_disconnect` | write:project | 删一条线；线本来就不存在时返回 0，不报错 |

### `workflows.py` — 保存的工作流与导出

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `workflow_schema` | read:project | 全部合法词汇（节点类型、种子参数、文件形状、规则）；写草稿前读 |
| `workflow_list` | read:project | 本账号保存的工作流 |
| `workflow_current` | read:project | 用户此刻打开的画布：文件名、运行名、`state`（`new` 空画布 / `unsaved` 未保存草稿 / `opened` 已打开 / `edited` 已打开且改过）、选中节点、全部节点与连线；用户说“当前/我打开的这个”先调它，**每次问当前状态都要重新调**（上一轮的结果只描述当时）；`other_canvases` 是其它仍开着的窗口/标签页的画布，要告诉用户而不是当成只有这一份；**不要拿它校验或改节点**（`workflow_validate` / `canvas_*`） |
| `workflow_node` | read:project | 一个节点的全部内容：params、上下游、该类型的参数表，以及最近一次运行的状态/行数/5 行样本 |
| `workflow_read` | read:project | 读一个文件全文；编辑前读 |
| `workflow_create` | write:project | 校验后新建一个文件；同名拒绝（不覆盖），画布不自动切换 |
| `workflow_update` | write:project | 校验后**同名**替换；名字不存在就不写 |
| `workflow_rename` | write:project | 改名；重名拒绝，永不覆盖 |
| `workflow_delete` | write:project | 删除一个工作流并写审计行 |
| `workflow_export` | write:project | 打项目包（工作流 + 它读的数据集/可复用模板）到导出目录 |
| `workflow_run` | write:project | 走与定时任务同一个启动路径；忙时排队而不是拒绝 |
| `workflow_stop` | write:project | 停止本账号的活动运行；没在跑也安全（返回 `idle`） |

### 运行前的同一道门（workflow_check.py）

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `workflow_validate` | read:project | 校验：节点类型、params 形状、连线与引擎的 Run 门。**不传 `workflow` 就校验用户当前打开的画布**（已保存文件或未保存草稿，与 Run 按钮同一份数据）；`workflow_current` 的节点列表不含 params，不能拿来重建草稿 |

### `exports.py` — 导出文件架

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `export_list` | read:project | 按运行/手动文件夹分组的导出文件树；每组有文件夹 id、文件名与打开查看器用的句柄 |
| `export_delete` | write:project | 删一个导出文件（可按组限定）并写审计行 |

### `documents.py` — 一个导出文件的内容

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `document_meta` | read:project | 句柄对应的文件名、类型、MIME 与大小；**读正文前先看**，不要拿路径去读文件 |
| `document_read` | read:project | 有界正文：CSV/MD/TXT/JSON 原文，PDF 按页（回答带 `next_page`/`truncated`）；整表属于数据集工具 |

### `knowledge.py` — 用户自己的知识库

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `knowledge_list` | read:knowledge | 集合与最近条目（不含正文）；用来发现 id |
| `knowledge_search` | read:knowledge | FTS5 全文检索，每条命中带片段；**写之前先搜**，避免重复条目 |
| `knowledge_read` | read:knowledge | 一条条目的全文、关联与附件 |
| `knowledge_write` | write:knowledge | 保存一条笔记/摘录/批注（带 `entry_id` 即更新）；一条一事，保留来源 |
| `knowledge_import` | write:knowledge | 按文档句柄把一个产物导入：文本原样、PDF 分页、CSV 只存表头摘要；回答说明是否截断 |
| `knowledge_delete` | write:knowledge | 永久删除一条条目；只在用户点名要删时用（外部宿主需审批） |

### `todos.py` — 用户自己的待办

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `todo_list` | read:todos | 用户的待办（可按清单/状态）；**不是**本轮 Plan |
| `todo_add` | write:todos | 加一条；只在用户要求记录或自己把 Plan 步骤转过来时 |
| `todo_update` | write:todos | 改标题/备注/清单/到期/优先级/标签；从不重排 |
| `todo_complete` | write:todos | 标记完成或重开；完成是用户的决定 |
| `todo_delete` | write:todos | 永久删除一条；只在用户点名要删时用（外部宿主需审批） |

### `git.py` — 用户项目的 git 仓库

每个写操作都是“先 `git_plan` 显示确切 argv，确认后执行同一组 argv”；没有 shell，没有 force/clean/reset。

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `git_status` | read:project | 分支、领先/落后、改动文件、分支列表、最近提交；**先说状态再说结论** |
| `git_diff` | read:project | 一个文件（或整棵树）的 diff，可看暂存区；不要用它代替 `git_status` |
| `git_log` | read:project | 最近提交的短哈希与标题 |
| `git_branches` | read:project | 本地分支与当前分支 |
| `git_plan` | read:project | 一个写动作将执行的 argv，不执行；用户确认的就是这一行 |
| `git_stage` | write:project | 暂存指定文件（仓库相对路径，越界按名拒绝） |
| `git_unstage` | write:project | 取消暂存指定文件 |
| `git_commit` | write:project | 提交已暂存内容；按仓库惯例写提交信息，不因“步骤结束”就提交 |
| `git_stash` | write:project | 把工作区改动收进 stash |
| `git_pull` | write:project | 只做快进拉取；合并/变基被拒绝而不是自动执行 |
| `git_checkout` | write:project | 切换到已有分支；工作区脏时由 git 自己拒绝 |
| `git_branch_create` | write:project | 新建分支，不切换 |
| `git_init` | write:project | 项目目录还不是仓库时初始化 |
| `git_push` | write:project | 推送到上游；会发布内容，必须先征得同意（外部宿主需审批） |
| `git_discard` | write:project | 丢弃**点名文件**的未提交改动；不可恢复，绝不做清理式批量（外部宿主需审批） |
| `git_amend` | write:project | 改写上次提交的信息；改写历史，需先征得同意（外部宿主需审批） |

### `models.py` — 本机模型

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `models_catalog` | read:project | 注册模型、量测质量、本机能不能跑；**选模型前读**，不要拿它跑推理（`model_infer`） |
| `model_infer` | exec:model | 一次最多 200 行的小任务；整表属于工作流节点 |
| `model_rerank` | exec:model | 最多 50 个候选的重排；不要对整表用 |

### `web.py` — 公网（离开本机）

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `web_search` | read:web | 一次一个问题的网页检索（≤10 条标题/链接/摘要）；**不要**用它读用户自己的数据，`dataset_peek` 更准更便宜 |
| `fetch_url` | read:web | 读一条检索命中的原文（前 20000 字，截断会说明）；不要拿它当浏览器翻页 |

两者都走 DeepSeek 的独立检索/抓取 API，用的是本轮浏览器带来的密钥；密钥不接受这组 API 时按名拒绝，
不要改用别的 provider 猜。

### `browser.py` — 真机 Chrome（仅本机/桌面，离开本机）

这台机器上真实运行的 Chrome，不需要任何 Key。它是 `web_search` 的兜底，也是唯一能看到“人看到的页面”的入口：
登录墙后面的页面、需要点一下才出现的内容、以及要给人看的截图。

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `browser_search` | read:web | 用真机检索引擎问一个问题（≤10 条标题/链接/摘要），引擎失败会换下一个并把原因写进 `tried`；它**不读正文**，命中后要 `browser_open`；不是给用户自己的数据用的 |
| `browser_open` | read:web | 打开一个 http/https 页面并读它（标题、最终地址、可见文本、带编号的可点元素）；一次一页。能用 `fetch_url` 读的页面不要用它，它也**不会绕过登录墙** |
| `browser_act` | write:web | 一次交互：点编号元素、输入、回车、滚动、后退、等待。只有“读不够用”时才用（加载更多、Cookie 横幅、搜索框）；每次读取都会重新编号，不要拿旧编号点 |
| `browser_screenshot` | read:web | 对当前页面截图（视口/整页/某个编号元素），留成用户能打开的图片证据；文字已经回答了问题就不要截 |
| `scholar_search` | read:web | 在开放文献库（OpenAlex/Crossref/arXiv/PubMed；知网需点名且有已保存登录）检索，返回本产品自己的文献列；只给元数据、不下全文，缺摘要就是缺 |
| `scholar_collect` | write:web | 重跑同一次文献检索并存成一个数据集（可直接进文献节点）；写一个数据集、不删任何东西；给人看到用 `scholar_search` |
| `term_lookup` | read:web | 查一个专业术语的多源释义与出处（默认百度百科 + 中文维基）；`similarity` 只量措辞重叠、不是判定；本产品自己的词汇用 `capability_catalog` |
| `browser_collect` | write:web | 把一次检索的前 N 条（或你给的网址，≤8）逐页读成一个数据集（标题/链接/摘要/正文/来源/抓取时间/正文哈希/字数）；墙、空页、超时进 `failed`，绝不当成空行存下来；更大的语料交给画布采集节点 |
| `browser_sources` | read:web | 最近真正读过的页面（地址、标题、抓取时间、字数、正文 SHA-256），新到旧；用来引用或核对“我读过什么”，不是检索 |

行为边界是服务端的，不是提示词：只允许 http/https；本机、内网、云元数据地址按名拒绝（重定向后的地址同样判定）；
每域名有节流；密码框不读不写；验证码打开可见窗口由人处理。云端主机按名拒绝——它没有可驱动的 Chrome。

### `code.py` — 源码（仅本机/桌面）

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `code_search` | read:code | 有界源码搜索（20 条命中）；云端按名拒绝 |
| `code_read` | read:code | 一个源码文件（≤400 行）；只用于引用或补丁提案 |

### `workspace.py` — 本机的表与程序（仅本机，非 shell）

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `workspace_import` | write:project | 把本机一个表文件（CSV/TSV/TXT/Excel/JSON/文献导出）按上传面板同一套解析器导入为数据集；附件请走上传，不要用路径 |
| `run_cmd` | exec:command | 跑**一个**白名单程序（python/git/node/pytest/catbus/curl…），无 shell、无管道/重定向，返回退出码与有界输出；长任务用运行节点，读文件用文件工具 |

### `python.py` — 本账号的脚本库与工作文件（仅本机，非沙箱）

| 工具 | 权限 | 读什么 / 什么时候不该用 |
|---|---|---|
| `python_scripts` | read:python | 脚本库的元数据（id、名称、用途、列提示）；读正文用 `python_script`，别指望它列出代码 |
| `python_script` | read:python | 一个脚本的完整正文（>40k 字符会截断并说明）；改之前先读 |
| `python_save_script` | write:python | 存/改一个脚本（共享脚本库，需机器管理员；托管部署按名拒绝）；不是沙箱，说清代码碰什么 |
| `python_run` | exec:python | 在 ≤5000 行内联数据上跑**已存**脚本，返回形状与 5 行样本；整表交给画布 Python 节点 |
| `python_files` | read:python | Python 工作目录里的文件清单；不要把整个目录读进上下文 |
| `python_read` | read:python | 一个工作文件（默认 20,000 字节）；用在 `python_files` 给出的名字上 |
| `python_write` | write:python | 写一个工作文件（CSV/配置/中间结果）；机器级，托管部署按名拒绝 |

### `policy.py` — 三张名单

`CONTROL_TOOLS`（框架拦截、没有 handler 的控制工具）、`HOST_GENERIC_TOOLS`（由宿主通用提供、不算产品条目，
`ai/coverage.py` 因此不要求它们出现在技能里）、`UNIVERSAL_TOOLS`（产品自己的覆盖词汇：每轮都允许，
不等于每轮都公布）。改一个工具的可达性就是改这三张表之一，不是在新地方加一个 `if`。

内置助手的工具集不是第四张表：`surfaces/agent.py` 把全部产品工具与 `surface` 含 `internal` 的手写操作合并
（`project.status`/`project.policy`/`operation.audit`），所以外部宿主和内置助手不会各自长出一份能力表。

审批不在这三张表里：`capabilities_kernel.operations.Operation(approval=True)` 是唯一声明，
CLI/宿主/内置助手各自带同意（见 `docs/architecture/universal-access.md` §8）。
