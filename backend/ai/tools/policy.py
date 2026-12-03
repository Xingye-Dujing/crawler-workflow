"""The one name table left: what every turn may read, whatever skill was chosen.

Approval tables used to live here too. The engine no longer asks before a mutating call, so a table
describing which calls "need approval" would be a promise nothing keeps; it is gone with the gate.
"""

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
