"""The verbs the agent may call, one module per domain.

Most tools read a dataset, a run, the capability matrix or the docs. Writes execute directly: the
engine no longer gates a mutating verb behind an approval, and every registered tool is offered to
every turn. `UNIVERSAL_TOOLS` is this product's own coverage vocabulary, not a subset of an offer
budget. Not every write is an artifact.

Two groups are the deliberate exception, both off by default and both refused on a cloud host:
``read:code`` (the repository source) needs ``ai_allow_code_context``, and ``read:python`` /
``write:python`` / ``exec:python`` (the account's script workspace) need ``ai_allow_python``.
The permission is checked at execution time in the domain module, not only where the turn's schema
list is built — a replayed history can name a tool that was not offered.

This package is the aggregation, exactly like ``nodes/catalog.py``: each domain module ends with a
``TOOLS`` tuple of its own ``ToolSpec``s, and ``TOOLS`` below is the one dict every reader uses.

``ask_user_question``, ``update_plan``, ``present_artifact``, ``request_approval``,
``recipe_start`` and ``recipe_skip`` are control tools: the runtime intercepts them and never looks
for a handler here.

| module | answers |
|---|---|
| ``catalog`` | what this build can do (coverage, capability skills, CatBus, charts, operators) |
| ``datasets`` | bounded dataset reads and the one quantitative query surface |
| ``runs`` | one run, its console, an edited result, and the failed-subtree rerun |
| ``workflows`` | saved-workflow management |
| ``workflow_check`` | the Run gate, for the open canvas or a draft |
| ``exports`` | the export shelf: the grouped tree, one file deleted |
| ``models`` | which local model this machine can run, and two bounded uses |
| ``web`` | the public web: one search, one page read (DeepSeek's standalone tool APIs) |
| ``browser`` | the real Chrome: one search, one page read, one interaction, one screenshot |
| ``python`` | the saved script library, its files, and one bounded run |
| ``workspace`` | import a local table; run one whitelisted program without a shell |
| ``code`` | the read-only source tools (local/desktop only) |
| ``canvas`` | one-node/one-wire edits of a saved workflow |
| ``policy`` | the product's universal coverage vocabulary |
"""

from ai.tools import (
    browser,
    canvas,
    catalog,
    code,
    datasets,
    documents,
    exports,
    git,
    knowledge,
    models,
    python,
    runs,
    todos,
    web,
    workflow_check,
    workflows,
    workspace,
)
from ai.tools.policy import UNIVERSAL_TOOLS
from ai.tools.runs import RERUN_REFUSAL_KEYS, rerun_refusal_message

__all__ = [
    'RERUN_REFUSAL_KEYS',
    'TOOLS',
    'UNIVERSAL_TOOLS',
    'rerun_refusal_message',
]

_DOMAINS = (
    browser,
    canvas,
    catalog,
    code,
    datasets,
    documents,
    exports,
    git,
    knowledge,
    models,
    python,
    runs,
    todos,
    web,
    workflow_check,
    workflows,
    workspace,
)


def __getattr__(name: str):
    """The historical ``ai.tools.tool_dataset_peek`` address, resolved on the OWNING module.

    A CALL keeps working, because the function is the same object wherever it is reached from. A
    PATCH must name the owner (``ai.tools.datasets._dataset_frame``): that is the namespace the
    function reads its globals from, and patching the package would leave it unchanged — the trap
    this split was careful to avoid in its own tests.
    """
    for module in _DOMAINS:
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


#: Every tool this build offers, keyed by name. The dict is built from per-domain tuples, so "which
#: spec belongs to which question" is answered by the file, and adding a tool is one entry there.
TOOLS = {
    spec.name: spec
    for spec in (
        *catalog.TOOLS,
        *datasets.TOOLS,
        *runs.TOOLS,
        *models.TOOLS,
        *python.TOOLS,
        *web.TOOLS,
        *browser.TOOLS,
        *workspace.TOOLS,
        *code.TOOLS,
        *canvas.TOOLS,
        *workflow_check.TOOLS,
        *workflows.TOOLS,
        *exports.TOOLS,
        *documents.TOOLS,
        *todos.TOOLS,
        *knowledge.TOOLS,
        *git.TOOLS,
    )
}
