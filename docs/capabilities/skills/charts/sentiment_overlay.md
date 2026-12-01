# chart.sentiment_overlay

情感叠加图：节点按情感分布着色，看研究板块的情绪倾向。

## When to use

文献分析时填了情感映射，想在图谱上区分正负。

Do not use it when:

- 没有情感分布列时无法着色；普通情感演化用折线图。

## Prerequisites

- An upstream table (the visualize node’s input).
- Columns written by 文献分析: `节点`, `情感分布`.

## Steps

1. Set the visualize node’s `chart_type` to `sentiment_overlay`.
2. Fill each required box with a column of the upstream table.

## Examples

```json
{
  "type": "visualize",
  "params": {
    "chart_type": "sentiment_overlay"
  }
}
```

## Template JSON

```json
{
  "type": "visualize",
  "params": {
    "chart_type": "sentiment_overlay"
  }
}
```

## Parameters

This capability takes no declared parameters.

## Failure modes

- A required box is blank: engine.chart_field_missing names the chart and the box.
- A chart type this build does not serve: engine.chart_unknown (the declared default is the fix).
- A value/coordinate column that holds no number at all: engine.chart_column_not_numeric.

## Acceptance

- The chart option or image exists for the run.
- A missing required box is named before the run.

## Reach it

Tools: `workflow_schema`, `present_artifact`, `workflow_validate`
Documentation: `docs/capabilities/charts/sentiment_overlay.md`
Skill page: `docs/capabilities/skills/charts/sentiment_overlay.md`
Contract tests: `tests/unit/capabilities/test_chart_manifests.py`
