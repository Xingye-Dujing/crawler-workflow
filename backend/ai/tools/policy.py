"""The name tables every surface reads: what a turn may call, what it never dispatches, what the host serves.

Approval tables used to live here too. The engine no longer asks before a mutating call, so a table
describing which calls "need approval" would be a promise nothing keeps; it is gone with the gate.
"""

#: Tools the runtime intercepts instead of dispatching to a handler: they pause a turn for a human
#: answer or an artifact decision. They are part of the assistant's vocabulary but have no entry in
#: ``TOOLS``, so every reader that asks "is this name reachable?" needs this set beside the registry.
#: Product-owned on purpose: the domain must not import the agent engine to learn its own verbs.
CONTROL_TOOLS = frozenset(
    {
        'ask_user_question',
        'present_artifact',
        'recipe_skip',
        'recipe_start',
        'request_approval',
        'update_plan',
    }
)

#: Names the host serves generically (files, workspace browsing, Python scripts, skills) rather than
#: as product tools. The host adapter does not re-declare them, and the coverage matrix must not
#: count them as product entries. Frozen here so ``ai/coverage.py`` does not import the adapter — and
#: through it, the engine that is being replaced. (``web_search``/``fetch_url`` are NOT here: the
#: product's own ``ai/tools/web.py`` serves them, so they are product entries; ``docs_search`` is a
#: product tool in ``catalog.py`` for the same reason.)
HOST_GENERIC_TOOLS = frozenset(
    {
        'ask_user_question',
        'capabilities',
        'history_search',
        'present_artifact',
        'project_facts',
        'python_delete_script',
        'python_files',
        'python_fork_script',
        'python_read',
        'python_run',
        'python_save_script',
        'python_script',
        'python_scripts',
        'python_status',
        'python_write',
        'recipe_skip',
        'recipe_start',
        'request_approval',
        'run_cmd',
        'skill_catalog',
        'skill_load',
        'update_plan',
        'workspace_import',
        'workspace_info',
        'workspace_list',
        'workspace_read',
        'workspace_write',
    }
)

#: The product's always-allowed vocabulary: every turn may read the project, its workflow files, the
#: working folder, apply mutations and ask for dataset rows, whatever skill was chosen.
UNIVERSAL_TOOLS = frozenset(
    {
        'ai_coverage',
        'app_errors',
        'export_delete',
        'export_list',
        'request_dataset_access',
        'rerun_node',
        'capability_catalog',
        'capability_load',
        'canvas_add_node',
        'canvas_connect',
        'canvas_disconnect',
        'canvas_remove_node',
        'canvas_update_node',
        'workflow_delete',
        'workflow_export',
        'workflow_current',
        'workflow_node',
        'workflow_list',
        'workflow_read',
        'workflow_rename',
        'workflow_run',
        'workflow_schema',
        'workflow_stop',
        'workflow_update',
        'workflow_validate',
        'workspace_info',
        'workspace_list',
        'workspace_read',
    }
)
