# 采析绘 MCP

> 本文描述**当前**的 MCP 实现。目标面与宿主矩阵见 [`universal-access.md`](architecture/universal-access.md)；
> 工具列表已由操作注册表投影（ADR-009），不再是 `ai.tools.TOOLS` 的直出。

采析绘把"助手能做的一切"通过 Model Context Protocol 暴露出去，所以任何一个支持 MCP 的客户端
（编辑器、ChatGPT 连接器、WorkBuddy、Kimi、另一个 agent）都能做到和内置助手一样多的事：读画布与节点、
单点改画布、读写工作流、查数据集与运行、跑分析、看错误并重跑失败子树。

## 表面（唯一真源）

工具列表来自 **操作注册表**（`backend/capabilities_kernel/operations.py`）：

- `surfaces/tool_operations.py` 把 `ai/tools/` 的领域工具（除六个控制工具）包成操作，id 按 `group.verb` 分组
  （`dataset_peek` → `dataset.peek`），MCP 名仍是 `dataset_peek`；
- `surfaces/product.py` 补上三个手写只读操作：`capability.list`、`dataset.preview`、`run.log`；
- 六个控制工具（`ask_user_question`/`update_plan`/`present_artifact`/`request_approval`/
  `recipe_start`/`recipe_skip`）不暴露：它们要暂停一回合等一个 UI 答案。

每个工具带 `inputSchema`、`outputSchema`、`annotations`（`readOnlyHint`/`destructiveHint`/
`idempotentHint`/`openWorldHint`）。只读操作可自动允许；写入/运行/采集会真正执行，宿主应要求确认。
支持预览的写操作（当前是 `project.workflow_write`）在 schema 里带 `dry_run`，CLI 对应 `--dry-run`：
它校验 revision 后返回将写入的目标，不落盘。每次非只读调用在 `ai.auditLog` 写一行（调用方、账号、
参数摘要、是否 dry-run；key/token/password 一律脱敏）。

这条边界是刻意的：**引擎可以换，动词不能跟着换**。MCP 只依赖领域注册表与操作清单，不依赖任何
Agent 引擎；新增一个工具或操作，MCP 同一次提交里就有它。

## HTTP 与文档投影

同一份操作清单还有第三个投影，给既不说 MCP 也不跑 CLI 的客户端（GPT Actions、企业脚本、隧道）：

| 入口 | 内容 |
|---|---|
| `GET /api/operations` | 操作目录（与 `cixi ops --json` 同一个 `public_catalog()`） |
| `GET /api/operations/openapi.json` | OpenAPI 3.1 文档，按注册表现场渲染 |
| `POST /api/operations/<group>/<verb>` | 调一个操作；成功 `{"ok":true,"result":…}`，拒绝 `{"ok":false,"error":{"code","message"}}` 并保留 400/403/404/409 |

参数 schema、annotations、审批门与错误码都来自同一条声明，所以三条通道不会各说一套。非浏览器客户端的
鉴权与 `/api/mcp` 共用 `CIXI_MCP_TOKEN`。生成物在 [`operations/`](operations/README.md)：OpenAPI 文档、
Python/TypeScript 类型，以及每个操作组一页技能；`python tools/gen_operations.py` 重新渲染，
`tests/unit/operations/test_operation_projection.py` 拒绝过期页面。

## 传输

同一个处理器（`backend/services/mcp.py`），三种接入：

| 传输 | 入口 | 适合 |
|---|---|---|
| stdio | `python tools/mcp_server.py`（仓库根目录运行） | 本机客户端（编辑器、Claude Desktop 等） |
| HTTP JSON | `POST /api/mcp`，单条 JSON-RPC 对象 | 简单 HTTP 客户端 |
| Streamable HTTP | 同一个 POST，`Accept: text/event-stream` | 标准 MCP 客户端（返回一帧 SSE） |

- `GET /api/mcp` 返回 `405` + `Allow: POST`：本服务不提供服务器主动推送流，规范允许客户端据此回退到 POST。
- `initialize` 会生成 `Mcp-Session-Id`，之后的请求回显；每个请求换一个新 id 会让客户端以为会话丢了。
- 协议版本默认 `2026-07-28`；`initialize` 回显客户端请求的版本，旧客户端仍能握手。
- 协议方法：`initialize`、`ping`、`tools/list`、`tools/call`。工具级失败以 `isError: true` 的结果返回
  （客户端能读到产品自己的句子），协议级失败才是 JSON-RPC error。

## 鉴权与暴露面

默认不校验，沿用"本机可信"的历史行为。要把它交给另一个进程/容器时，设置环境变量：

```bash
CIXI_MCP_TOKEN=<随机串>   # 设置后每个请求都要求 Authorization: Bearer <随机串>
```

未设置时行为完全不变；设置后缺头或错头返回 `401` + `WWW-Authenticate: Bearer`。

## 回合内的权限档与产物

外部 Agent 在某一轮里通过本机 HTTP MCP 调到的是同一份操作清单，但按**发送前选的权限档**裁剪：

- `read`：只列 `readOnlyHint` 的操作，其余按名拒绝（`ai.mcpScope`）。
- `project`：再加 `write:project` 且不需要审批的操作（画布、工作流、数据集）；`exec:*`、采集、删除仍拒绝。
- `full`：全部放开；声明了 `approval` 的操作视为已由这一档同意（发送那一刻就是同意），审计照常写。

档位来自本进程的 `ai/agents/consent.py`：回合开始时按 `X-Cixi-Turn` 记下，回合结束即失效；
外部 Agent 不能自己升级，也不能重放上一轮。`X-Cixi-Turn` 还让工具表末尾多一个 `present_artifact`，
把提议写进该回合的队列，面板再变成产物卡（仍然是“提议”，用户点“应用”才落库）。
stdio 传输没有回合：`CIXI_MCP_READONLY=1` 只开只读档，不设置则维持整张表（CLI/宿主的旧行为）。

## 从 Docker 里的客户端接入

容器里的 `127.0.0.1` 是容器自己，不是你的机器。两件事必须同时成立：

1. 采析绘监听在容器能到达的地址上（默认 `127.0.0.1` 只在宿主机回环，容器连不上）：
   `python backend/app.py --host 0.0.0.0`，并用防火墙限制来源，或只在本机使用。
2. 客户端地址写 `http://host.docker.internal:<端口>/api/mcp`（Docker Desktop 的宿主别名）。

同时设置 `CIXI_MCP_TOKEN`，否则等于把画布写权限开放给整个局域网。

## 宿主包

```bash
python tools/gen_host_bundles.py --out build/host-bundles
```

生成 Codex（`AGENTS.md` + `.agents/skills/caixihui` + `mcp.toml`）、WorkBuddy（`connector-meta.json` +
`mcp.json` + `skills/`）、Kimi（`kimi.plugin.json` + `skills/`）、Claude（`.mcp.json` + `skills/`）与
ChatGPT（Secure MCP Tunnel 说明）。技能目录里除总览 `caixihui/SKILL.md` 外，每个操作组还有一页
`cixi-<group>/SKILL.md`，由操作注册表渲染（与 [`operations/skills/`](operations/README.md) 同源），
参数表不手抄。包里的命令使用本机的 Python 与 `tools/mcp_server.py` 绝对路径，
所以输出目录不进 git；移动仓库后重新生成。ChatGPT 网页只接受公网 HTTPS，使用 OpenAI Secure MCP Tunnel
（或用户自己的隧道）把本机 MCP 接进去，不需要采析绘的云服务器。

## 画布的单点工具

`workflow_update` 是"整份替换"，适合应用一份草稿；外部 agent 只改一个节点时不该重写全图。因此有五个
单点动词（`backend/ai/tools/canvas.py`）：

| 工具 | 作用 | 语义 |
|---|---|---|
| `canvas_add_node` | 加一个节点，返回新 id | 参数按节点类型种子合并；类型不合法按名拒绝 |
| `canvas_update_node` | 改标题/参数/坐标 | 参数**合并**不是替换；类型不可改 |
| `canvas_remove_node` | 删节点并连带删线 | 最后一个节点拒绝删除 |
| `canvas_connect` | 连一条线 | 幂等：重复连线返回 `created=false`；拒绝自环 |
| `canvas_disconnect` | 删一条线 | 线不存在返回 `removed_connections=0`，不报错 |

两条必须知道的行为：

- 它们写**已保存文件**，不写浏览器里的未保存草稿。返回里的 `reload_required` 说页面是否需要重新打开；
  页面有未保存改动时还会带 `warning=canvasDirty`。
- 保存前只过 `workflow_draft.problems`（类型、params 形状、连线端点），**不做**运行期完整性校验：
  画布允许有还没填参数的节点。能不能跑，用 `workflow_validate` 单独问。

## 接入示例

stdio：

```jsonc
{
  "mcpServers": {
    "caixihui": {
      "command": "python",
      "args": ["tools/mcp_server.py"],
      "cwd": "<仓库根>"   // 脚本把 backend/ 加入 sys.path
    }
  }
}
```

HTTP：

```bash
curl -s http://127.0.0.1:5000/api/mcp \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $CIXI_MCP_TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## 扩展一个新工具

1. 在 `backend/ai/tools/<域>.py` 写 handler `(args, ctx) -> dict`，并在文件末尾的 `TOOLS` 元组加一条
   `ToolSpec`（名字带域前缀、参数 ≤ 8、描述写清何时不该用）。
2. 模块加进 `ai/tools/__init__.py` 的 `_DOMAINS` 与 `TOOLS` 合并；只读/写类工具再加进
   `policy.UNIVERSAL_TOOLS`。
3. 在 `docs/capabilities/tool-descriptions.md` 补一行——门禁会拒绝漏列。
4. 不需要动 MCP：`tools/list` 与 `tools/call` 从同一张表来。

## 一致性门禁

- `tests/unit/capabilities/test_mcp_and_cli.py`：协议、stdio 帧、真实工具执行。
- `tests/api/test_mcp_transport.py`：JSON / SSE / GET 405 / 会话头 / 令牌。
- `tests/unit/ai/test_canvas_tools.py`：五个单点动词，以及"MCP 能列出并执行它们"。
- `tests/unit/gates/test_capability_surfaces.py` 的 `mcp:capabilities` 表面：与内核清单双向断言。
