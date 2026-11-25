# ADR-005：表格分割采用“分片列 + 输出节点按序号过滤”

- 状态：已接受（2026-11-25）
- 相关：[ADR-001](ADR-001-kernel-replacement.md)、[ADR-002](ADR-002-capability-manifest.md)
- 影响：`capabilities_kernel/operators/split_table/`、`capabilities_kernel/nodes/output/`、`nodes/context.py`、
  `engine/run/walk.py`、`panels/node-analysis.js`、`panels/split-live.js`

## 背景

用户要求把一张表按给定比例、或按已连接的“输出文件”节点数量均分，并在设置面板实时显示已连接数量。
当前引擎的明确约定是：一个节点产出**一张**表，fan-out 给每个下游的是同一份完整快照
（`docs/workflow.md`“连线分支”、`tests/api/test_fan_in_fan_out_results.py`）；输出节点把多张上游表
合并成**一个**文件。没有“按连线分别输出不同数据”的端口概念。

## 决策

1. 新增分析算子 `split_table`：按行序（可选固定种子打乱）给每行写入一个分片编号列（默认 `分片`）。
   它只 `add` 一列，不改变表身份、`node_rows`、资产哈希或续跑语义。
2. 输出节点增加两个声明参数 `shard_column`/`shard_index`；合并后按 `分片 == shard_index` 过滤再写出。
   没有这两个参数时保持原来的“写全部”行为，老画布零改动。
3. 运行循环把一个**通用**图事实放进 `NodeCall.downstream`：节点 id → 直接下游节点的类型列表（按连线顺序）。
   算子清单用 `graph_inputs=('downstream',)` 声明要接收它；`DataAnalysisService.run_pipeline` 按声明注入，
   **`split_table` 自己**在 `auto` 模式下数其中 `output` 的个数。共享层只传递事实，不知道任何算子名字——
   下一个需要图事实的算子只改自己的清单与处理函数，不改执行器。
4. 面板的“已连接输出文件 N”是清单里的虚拟 `live` 控件，由画布自己的 `canvas.connections` 派生；
   连线变化时原地刷新，并把 `shard_column`/`shard_index` 按连线顺序写入各输出节点（真实编辑，不是打开面板的副作用）。
   重算前先清空既有输出节点的这两个字段：断线后的节点不能继续按旧序号过滤。
5. 清单的**面板键就是规范参数名**（`mode`/`ratios`/`shard_column`/…），不再有 `split_*` 第二套拼写。
   生成文档、AI 目录、表单与规范化器读同一组名字；`shard_column` 的空白由门禁按名拒绝，不默认填充。

## 为什么不是别的方案

- **逐连线独立分片**（每个下游拿不同行）：要改 `node_rows`、`assets`、`input_sha`、预览、续跑与
  `engine/run/walk.py` 的全部读取路径，违反“不为单个能力在共享层加分支”。代价远超一个分片列。
- **新节点类型一次写 N 个文件**：下游“输出文件”节点就不再接到行，用户连的线与真正写出的文件没有因果关系，
  是假接线。
- **只写死比例、不读拓扑**：面板要显示的“已连接数量”就没有服务端对照，前后端会各自持有一份图的事实。

## 后果与验收

- `NodeCall` 多一个带默认值的字段；直接调用 `execute_node` 的测试无需改动即可继续工作。
- 新增算子的一处清单派生出参数、面板、AI 技能、文档与测试矩阵；生成物门禁必须重渲染。
- 分片为空、比例和不为 1、没有下游输出节点都按名拒绝，绝不产出空文件或空表。
- 验收：10 行按 `0.6,0.4` → 6/4；连 3 个输出节点 → 面板显示 3 且各自写出 1/3；断开一个计数变 2 且被断开节点的分片字段被清空。

## 复核修正（同批次）

只读审计发现并已修复的三处偏差，记录在这里以免回退：

- 生成文档教 `mode`/`ratios`，面板却写 `split_mode`/`split_ratios`：API 调用会拿到空值，用户要的 6/4 静默变成按连线数均分。
  统一为规范名，`test_no_key_outside_the_panel_changes_the_kwargs` 把“第二套键”钉死为门禁。
- 面板自定义分片列名写 `split_shard_column`，连线包装只读 `shard_column`：算子写到 `shard` 列、输出节点却找 `分片`，整次运行失败。现读同一字段。
- 共享执行器曾直接判断 `op == 'split_table'`。改为清单声明的 `graph_inputs` 通用钩子，并加源码断言防止按名分支回来。
