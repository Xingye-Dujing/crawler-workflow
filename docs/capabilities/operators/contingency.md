# contingency（statistics）

> 由 `tools/gen_capabilities.py` 从 `backend/capabilities_kernel/operators/` 的清单生成，请勿手改。
> 技能正文：`docs/capabilities/skills/operators/contingency.md`；机器可读：`backend/capabilities_kernel/generated/catalog.json`。

把两个类别列交叉列联，输出每格的计数、期望计数与行内占比。

## 何时使用

论文附录的交叉列联表，或把两个类别的对应关系画成热力图。

不要用于：

- 要按一列汇总数值用 groupby_agg；要检验格子是否独立，用处理节点的卡方检验。

## 参数

| 参数 | 类型 | 默认 | 必填 | 可选值 |
|---|---|---|---|---|
| `row_col` | string |  |  |  |
| `col_col` | string |  |  |  |

## 读取的列

- 必须存在的一列：`row_col`、`col_col`

## 输出形状

新表，列固定：`row`、`col`、`count`、`expected`、`row_pct`。

## 契约测试

- `tests/unit/capabilities/test_operator_manifests.py`
