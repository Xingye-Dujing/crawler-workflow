# 采析绘 MCP

采析绘把"助手能做的一切"通过 Model Context Protocol 暴露出去，所以任何一个支持 MCP 的客户端
（编辑器、ChatGPT 连接器、另一个 agent）都能做到和内置助手一样多的事：读画布与节点、读写工作流、
查数据集与运行、跑分析、看错误并重跑失败子树。

## 表面

工具列表不是手工维护的：它就是 `AgentWorkspace.tools`（`AgentWorkspace.tools.names()`）减去六个
控制工具（`ask_user_question`/`update_plan`/`present_artifact`/`request_approval`/`recipe_start`/
`recipe_skip`——它们要暂停一回合等一个 UI 答案）。新增一个 AI 工具，MCP 同一次提交里就有它；
名字、参数 schema、执行路径都与内置助手相同。

两个传输，同一个处理器（`backend/services/mcp.py`）：

| 传输 | 入口 | 适合 |
|---|---|---|
| stdio | `python tools/mcp_server.py`（仓库根目录运行） | 本机客户端（编辑器、Claude Desktop 等） |
| HTTP | `POST /api/mcp`，单条 JSON-RPC 对象 | 无法启动本地进程的托管客户端 |

协议方法：`initialize`、`ping`、`tools/list`、`tools/call`。工具级失败以 `isError: true` 的结果
返回（客户端能读到产品自己的句子），协议级失败才是 JSON-RPC error。

## 接入示例

```jsonc
// 任何支持 MCP 的客户端配置（以 stdio 为例）
{
  "mcpServers": {
    "caixihui": {
      "command": "python",
      "args": ["tools/mcp_server.py"],
      // 必须在仓库根目录运行：脚本把 backend/ 加入 sys.path
      "cwd": "<仓库根>"
    }
  }
}
```

HTTP 客户端直接 POST：

```bash
curl -s http://127.0.0.1:5000/api/mcp -H 'Content-Type: application/json' -d \
  '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## 起步工具

- `workflow_current` — 用户此刻打开的画布：文件名、运行名、是否有未保存修改、选中节点、全部
  节点 id/type/标题与连线。浏览器会把这份事实报到 `/api/ai/ws/active-workflow`
  （`services/active_workflow.py`），服务器端与 MCP 共用它。
- `workflow_node` — 一个节点的全部内容：params、上下游连线、该类型的参数表，以及（有运行时）
  上次运行的状态、行数与 5 行输出样本。
- `workflow_schema` — 合法词汇表：每个节点类型的种子参数、文件形状与规则。
- `capability_catalog` / `capability_load` — 能力技能的 L1/L2（节点、算子、图表、平台）。
- `dataset_peek` / `dataset_query` / `run_status` / `app_errors` / `rerun_node` … — 其余见
  `tools/list`。

## 一致性门禁

`tests/unit/gates/test_capability_surfaces.py` 的 `mcp:capabilities` 表面通过 JSON-RPC 处理器调用
`capability_catalog`，与内核清单双向断言；`tests/unit/capabilities/test_mcp_and_cli.py` 覆盖协议
（initialize/ping/未知工具/stdio 帧）与真实工具执行。
