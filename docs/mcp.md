# 采析绘 MCP

> 本文描述**当前**的 MCP 实现。P12 的目标面（约 25 个操作、resources/prompts/annotations、
> Streamable HTTP、宿主包）见 [`universal-access.md`](architecture/universal-access.md)。

采析绘把"助手能做的一切"通过 Model Context Protocol 暴露出去，所以任何一个支持 MCP 的客户端
（编辑器、ChatGPT 连接器、OpenBot、另一个 agent）都能做到和内置助手一样多的事：读画布与节点、单点改画布、
读写工作流、查数据集与运行、跑分析、看错误并重跑失败子树。

## 表面（唯一真源）

工具列表不是手工维护的，也不来自任何 Agent 引擎：它就是 `backend/ai/tools/` 各模块末尾的 `TOOLS`
元组合并成的 `ai.tools.TOOLS`，减去六个控制工具（`ask_user_question`/`update_plan`/`present_artifact`/
`request_approval`/`recipe_start`/`recipe_skip`——它们要暂停一回合等一个 UI 答案）。

这条边界是刻意的：**引擎可以换，动词不能跟着换**。上一版从 `AgentWorkspace.tools` 取工具，换引擎就会
把 MCP 一起带走；现在 MCP 只依赖领域注册表，与 AI 引擎解耦。新增一个工具，MCP 同一次提交里就有它；
名字、参数 schema、执行路径都与内置助手相同。

## 传输

同一个处理器（`backend/services/mcp.py`），三种接入：

| 传输 | 入口 | 适合 |
|---|---|---|
| stdio | `python tools/mcp_server.py`（仓库根目录运行） | 本机客户端（编辑器、Claude Desktop 等） |
| HTTP JSON | `POST /api/mcp`，单条 JSON-RPC 对象 | 简单 HTTP 客户端 |
| Streamable HTTP | 同一个 POST，`Accept: text/event-stream` | 标准 MCP 客户端（返回一帧 SSE） |

- `GET /api/mcp` 返回 `405` + `Allow: POST`：本服务不提供服务器主动推送流，规范允许客户端据此回退到 POST。
- `initialize` 会生成 `Mcp-Session-Id`，之后的请求回显；每个请求换一个新 id 会让客户端以为会话丢了。
- 协议方法：`initialize`、`ping`、`tools/list`、`tools/call`。工具级失败以 `isError: true` 的结果返回
  （客户端能读到产品自己的句子），协议级失败才是 JSON-RPC error。

## 鉴权与暴露面

默认不校验，沿用"本机可信"的历史行为。要把它交给另一个进程/容器时，设置环境变量：

```bash
CIXI_MCP_TOKEN=<随机串>   # 设置后每个请求都要求 Authorization: Bearer <随机串>
```

未设置时行为完全不变；设置后缺头或错头返回 `401` + `WWW-Authenticate: Bearer`。

## 从 Docker 里的客户端接入（OpenBot 等）

容器里的 `127.0.0.1` 是容器自己，不是你的机器。两件事必须同时成立：

1. 采析绘监听在容器能到达的地址上（默认 `127.0.0.1` 只在宿主机回环，容器连不上）：
   `python backend/app.py --host 0.0.0.0`，并用防火墙限制来源，或只在本机使用。
2. 客户端地址写 `http://host.docker.internal:<端口>/api/mcp`（Docker Desktop 的宿主别名）。

同时设置 `CIXI_MCP_TOKEN`，否则等于把画布写权限开放给整个局域网。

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
