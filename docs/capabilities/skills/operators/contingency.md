# operator.contingency

把两个类别列交叉列联，输出每格的计数、期望计数与行内占比。

## When to use

论文附录的交叉列联表，或把两个类别的对应关系画成热力图。

Do not use it when:

- 要按一列汇总数值用 groupby_agg；要检验格子是否独立，用处理节点的卡方检验。

## Prerequisites

- An upstream table (the analysis node’s input).
- `row_col` names a column that must exist (default: none — required).
- `col_col` names a column that must exist (default: none — required).

## Steps

1. Put a step `{"op": "contingency", …}` in the analysis node’s `steps`, or set `operation` to `contingency`.
2. A missing column, a blank required box or a value outside a declared select refuses by name.
3. The step returns a NEW table with columns `row`, `col`, `count`, `expected`, `row_pct`.

## Examples

```json
{
  "type": "analysis",
  "params": {
    "operation": "contingency",
    "steps": "[{\"op\": \"contingency\", \"params\": {\"row_col\": \"正文\", \"col_col\": \"正文\"}}]"
  }
}
```

## Template JSON

```json
{
  "type": "analysis",
  "params": {
    "operation": "contingency",
    "steps": "[{\"op\": \"contingency\", \"params\": {\"row_col\": \"正文\", \"col_col\": \"正文\"}}]"
  }
}
```

## Parameters

| name | type | default | required | allowed |
|---|---|---|---|---|
| `row_col` | string |  |  |  |
| `col_col` | string |  |  |  |

## Failure modes

- A named column the table does not hold: `analysis.step_col_missing`.
- A blank required parameter: `analysis.need_param`.
- A value outside a declared select: `analysis.bad_option`.

## Acceptance

- The output table carries exactly: row, col, count, expected, row_pct.

## Reach it

Tools: `workflow_schema`, `present_artifact`, `workflow_validate`
Documentation: `docs/capabilities/operators/contingency.md`
Skill page: `docs/capabilities/skills/operators/contingency.md`
Contract tests: `tests/unit/capabilities/test_operator_manifests.py`
