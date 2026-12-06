"""Workflow-draft preview: an ordered walkthrough of what applying would change.

Applying a draft loads it as the canvas (``workflow.loadFromJSON`` clears and rebuilds), so the
preview describes a replacement, not a merge: a node the draft omits is removed, not kept. The
walkthrough orders the draft's own nodes by DAG depth — what a reader must understand first comes
first — and then names the removals and the wires. Every line is the server's answer; the card only
paints it.
"""

from collections import deque

from nodes.labels import node_label

from ai.previews.base import Preview, PreviewItem, PreviewStep, register
from i18n import t

#: A chat card is not a diff viewer: beyond this many steps the walkthrough is summarized.
MAX_STEPS = 24


def _ids(workflow: dict | None) -> set[str]:
    nodes = (workflow or {}).get('nodes') or []
    return {str(node.get('id') or '') for node in nodes if isinstance(node, dict) and node.get('id')}


def _detail(node: dict) -> str:
    params = node.get('params') if isinstance(node.get('params'), dict) else {}
    parts = [str(node.get('type') or '')]
    for key in ('operation', 'mode', 'backend', 'platform'):
        value = str(params.get(key) or node.get(key) or '').strip()
        if value:
            parts.append(value)
    return ' · '.join(part for part in parts if part)


def _wire_key(wire: dict) -> str:
    return f'{str(wire.get("from") or "")}->{str(wire.get("to") or "")}'


def _depths(nodes: list[dict], wires: list[dict]) -> dict[str, int]:
    """Longest-path depth from a root; a cycle keeps depth 0 rather than recursing forever."""
    known = {str(node.get('id') or '') for node in nodes if node.get('id')}
    children: dict[str, list[str]] = {nid: [] for nid in known}
    indegree = dict.fromkeys(known, 0)
    for wire in wires:
        source, target = str(wire.get('from') or ''), str(wire.get('to') or '')
        if source in known and target in known and source != target:
            children[source].append(target)
            indegree[target] += 1
    depth = dict.fromkeys(known, 0)
    queue = deque(nid for nid, count in indegree.items() if count == 0)
    while queue:
        current = queue.popleft()
        for child in children[current]:
            depth[child] = max(depth[child], depth[current] + 1)
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return depth


def _changes(before: dict, after: dict) -> str:
    """The fields that differ, in the order a reader would notice them."""
    parts: list[str] = []
    old_type, new_type = str(before.get('type') or ''), str(after.get('type') or '')
    if old_type != new_type:
        parts.append(t('ai.preview.typeChanged', old=old_type or '—', new=new_type or '—'))
    if str(before.get('title') or '') != str(after.get('title') or ''):
        parts.append(t('ai.preview.titleChanged'))
    old_params = before.get('params') if isinstance(before.get('params'), dict) else {}
    new_params = after.get('params') if isinstance(after.get('params'), dict) else {}
    keys = sorted(key for key in set(old_params) | set(new_params) if old_params.get(key) != new_params.get(key))
    if keys:
        parts.append(t('ai.preview.paramsChanged', keys='、'.join(keys[:6])))
    return '；'.join(parts)


def _preview(payload: dict, current: dict | None = None) -> Preview:
    draft_nodes = [node for node in (payload.get('nodes') or []) if isinstance(node, dict)]
    current_nodes = {
        str(node.get('id') or ''): node
        for node in (current or {}).get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    draft_ids = {str(node.get('id') or '') for node in draft_nodes}
    depth = _depths(draft_nodes, [wire for wire in payload.get('connections') or [] if isinstance(wire, dict)])
    ordered = sorted(
        enumerate(draft_nodes),
        key=lambda pair: (depth.get(str(pair[1].get('id') or ''), 0), pair[0]),
    )

    steps: list[PreviewStep] = []
    items: list[PreviewItem] = []
    added = changed = 0
    for _index, node in ordered:
        nid = str(node.get('id') or '')
        before = current_nodes.get(nid)
        if before is None:
            added += 1
            steps.append(PreviewStep(node_label(node, nid), _detail(node), 'add'))
            items.append(
                PreviewItem(
                    id=nid,
                    label=f'{t("ai.preview.add")} · {node_label(node, nid)}',
                    detail=_detail(node),
                    action='add',
                    selectable=True,
                )
            )
            continue
        detail = _changes(before, node)
        if not detail:
            continue
        changed += 1
        steps.append(PreviewStep(node_label(node, nid), detail, 'change'))
        items.append(
            PreviewItem(
                id=nid,
                label=f'{t("ai.preview.change")} · {node_label(node, nid)}',
                detail=detail,
                action='change',
                selectable=True,
            )
        )

    removed_nodes = [node for nid, node in current_nodes.items() if nid not in draft_ids]
    for node in sorted(removed_nodes, key=lambda row: str(row.get('id') or '')):
        nid = str(node.get('id') or '')
        steps.append(PreviewStep(node_label(node, nid), _detail(node), 'remove'))
        items.append(
            PreviewItem(
                id=f'remove:{nid}',
                label=f'{t("ai.preview.remove")} · {node_label(node, nid)}',
                detail=_detail(node),
                action='remove',
                selectable=False,
            )
        )

    before_wires = {_wire_key(wire) for wire in (current or {}).get('connections') or [] if isinstance(wire, dict)}
    after_wires = {_wire_key(wire) for wire in payload.get('connections') or [] if isinstance(wire, dict)}
    wires_added = len(after_wires - before_wires)
    wires_removed = len(before_wires - after_wires)
    if wires_added or wires_removed:
        steps.append(
            PreviewStep(
                t('ai.preview.wireStep', added=wires_added, removed=wires_removed),
                t('ai.preview.wireDetail'),
                'wire',
            )
        )
    if len(steps) > MAX_STEPS:
        steps = steps[: MAX_STEPS - 1] + [
            PreviewStep(t('ai.preview.moreSteps', n=len(steps) - MAX_STEPS + 1), '', 'info')
        ]

    if not (added or changed or removed_nodes or wires_added or wires_removed):
        summary = t('ai.preview.noChange')
    else:
        summary = t(
            'ai.preview.changeSummary',
            added=added,
            changed=changed,
            removed=len(removed_nodes),
            wires=wires_added,
        )
    warnings = [t('ai.preview.replaceNote')] if removed_nodes else []
    return Preview(
        # The registry stamps the asked-for key (this previewer serves both workflow kinds).
        kind='workflow',
        title=t('ai.preview.title'),
        summary=summary,
        items=items,
        warnings=warnings,
        steps=steps,
    )


register('workflow', _preview)
register('workflow_draft', _preview)
