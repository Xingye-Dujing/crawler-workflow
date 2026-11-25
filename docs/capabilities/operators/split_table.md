# split_table（clean）

> 由 `tools/gen_capabilities.py` 从 `backend/capabilities_kernel/operators/` 的清单生成，请勿手改。
> 技能正文：`docs/capabilities/skills/operators/split_table.md`；机器可读：`backend/capabilities_kernel/generated/catalog.json`。

按行序把一张表切成若干分片，每行写入分片编号。

## 何时使用

按比例拆分，或按已连接的输出文件节点数量均分后逐份落盘。

不要用于：

- 只想减少行数用 sample_rows；要逐连线不同数据请改用多个采样/筛选步骤。

## 参数

| 参数 | 类型 | 默认 | 必填 | 可选值 |
|---|---|---|---|---|
| `mode` | string | `auto` |  | auto, ratio |
| `shard_count` | integer | `0` |  |  |
| `ratios` | string |  |  |  |
| `shard_column` | string | `分片` |  |  |
| `shuffle` | boolean | `False` |  |  |
| `seed` | integer |  |  |  |

## 读取的列

- 不可为空：`shard_column`

## 输出形状

保留上游列，追加清单声明的列。

## 契约测试

- `tests/unit/capabilities/test_operator_manifests.py`
