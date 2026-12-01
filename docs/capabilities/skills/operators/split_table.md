# operator.split_table

按行序把一张表切成若干分片，每行写入分片编号。

## When to use

按比例拆分，或按已连接的输出文件节点数量均分后逐份落盘。

Do not use it when:

- 只想减少行数用 sample_rows；要逐连线不同数据请改用多个采样/筛选步骤。

## Prerequisites

- An upstream table (the analysis node’s input).

## Steps

1. Put a step `{"op": "split_table", …}` in the analysis node’s `steps`, or set `operation` to `split_table`.
2. A missing column, a blank required box or a value outside a declared select refuses by name.
3. The step keeps the upstream columns and appends the column(s) it names.

## Examples

```json
{
  "type": "analysis",
  "params": {
    "operation": "split_table",
    "steps": "[{\"op\": \"split_table\", \"params\": {\"shard_column\": \"分片\"}}]"
  }
}
```

## Template JSON

```json
{
  "type": "analysis",
  "params": {
    "operation": "split_table",
    "steps": "[{\"op\": \"split_table\", \"params\": {\"shard_column\": \"分片\"}}]"
  }
}
```

## Parameters

| name | type | default | required | allowed |
|---|---|---|---|---|
| `mode` | string | `auto` |  | auto, ratio |
| `shard_count` | integer | `0` |  |  |
| `ratios` | string |  |  |  |
| `shard_column` | string | `分片` |  |  |
| `shuffle` | boolean | `False` |  |  |
| `seed` | integer |  |  |  |

## Failure modes

- A named column the table does not hold: `analysis.step_col_missing`.
- A blank required parameter: `analysis.need_param`.
- A value outside a declared select: `analysis.bad_option`.

## Acceptance

- Every upstream column is still present, plus the column the step names.

## Reach it

Tools: `workflow_schema`, `present_artifact`, `workflow_validate`
Documentation: `docs/capabilities/operators/split_table.md`
Skill page: `docs/capabilities/skills/operators/split_table.md`
Contract tests: `tests/unit/capabilities/test_operator_manifests.py`
