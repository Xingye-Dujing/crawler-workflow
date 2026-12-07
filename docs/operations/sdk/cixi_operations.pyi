"""Generated from the operation registry by tools/gen_operations.py — do not edit."""

from typing import Any, Literal, TypedDict
from typing import Required

CixiOperationId = Literal[
    'analysis.catalog',
    'analysis.run',
    'app.errors',
    'biblio.build',
    'biblio.sources',
    'browser.act',
    'browser.collect',
    'browser.open',
    'browser.screenshot',
    'browser.search',
    'browser.sources',
    'canvas.add_node',
    'canvas.connect',
    'canvas.disconnect',
    'canvas.remove_node',
    'canvas.update_node',
    'capability.catalog',
    'capability.list',
    'capability.load',
    'catbus.status',
    'chart.catalog',
    'chart.render',
    'code.read',
    'code.search',
    'codebook.apply',
    'coverage.read',
    'dataset.list',
    'dataset.page',
    'dataset.peek',
    'dataset.preview',
    'dataset.profile',
    'dataset.query',
    'dataset.request_access',
    'dataset.sample',
    'docs.search',
    'document.meta',
    'document.read',
    'export.delete',
    'export.list',
    'git.amend',
    'git.branch_create',
    'git.branches',
    'git.checkout',
    'git.commit',
    'git.diff',
    'git.discard',
    'git.init',
    'git.log',
    'git.plan',
    'git.pull',
    'git.push',
    'git.stage',
    'git.stash',
    'git.status',
    'git.unstage',
    'knowledge.delete',
    'knowledge.import',
    'knowledge.list',
    'knowledge.read',
    'knowledge.search',
    'knowledge.write',
    'model.catalog',
    'model.infer',
    'model.rerank',
    'node_result.apply',
    'operation.audit',
    'panel.dump',
    'panel.list',
    'panel.set',
    'paper.build',
    'process.catalog',
    'project.close',
    'project.init',
    'project.open',
    'project.policy',
    'project.policy_write',
    'project.status',
    'project.workflow_list',
    'project.workflow_read',
    'project.workflow_write',
    'python.files',
    'python.read',
    'python.run',
    'python.save_script',
    'python.script',
    'python.scripts',
    'python.write',
    'report.render',
    'run.cmd',
    'run.console',
    'run.list',
    'run.log',
    'run.rerun_node',
    'run.status',
    'scholar.collect',
    'scholar.search',
    'term.lookup',
    'todo.add',
    'todo.complete',
    'todo.delete',
    'todo.list',
    'todo.update',
    'web.fetch',
    'web.search',
    'workflow.create',
    'workflow.current',
    'workflow.delete',
    'workflow.export',
    'workflow.list',
    'workflow.node',
    'workflow.read',
    'workflow.rename',
    'workflow.run',
    'workflow.schema',
    'workflow.stop',
    'workflow.update',
    'workflow.validate',
    'workspace.import',
]

class AnalysisCatalogArgs(TypedDict, total=False):
    pass

class AnalysisRunArgs(TypedDict, total=False):
    dataset_id: Required[str]
    steps: Required[list[dict[str, Any]]]
    name: str

class AppErrorsArgs(TypedDict, total=False):
    lines: int

class BiblioBuildArgs(TypedDict, total=False):
    dataset_id: Required[str]
    params: dict[str, Any]
    title: str
    export: bool

class BiblioSourcesArgs(TypedDict, total=False):
    pass

class BrowserActArgs(TypedDict, total=False):
    action: Required[Literal['click', 'type', 'press', 'scroll', 'back', 'wait']]
    target: str
    value: str

class BrowserCollectArgs(TypedDict, total=False):
    query: str
    urls: list[str]
    limit: int
    site: str
    name: str

class BrowserOpenArgs(TypedDict, total=False):
    url: Required[str]
    max_chars: int
    screenshot: bool

class BrowserScreenshotArgs(TypedDict, total=False):
    full: bool
    element: int

class BrowserSearchArgs(TypedDict, total=False):
    query: Required[str]
    limit: int
    site: str

class BrowserSourcesArgs(TypedDict, total=False):
    limit: int

class CanvasAdd_nodeArgs(TypedDict, total=False):
    name: Required[str]
    type: Required[str]
    title: str
    params: dict[str, Any]
    x: int
    y: int

class CanvasConnectArgs(TypedDict, total=False):
    name: Required[str]
    source: Required[str]
    target: Required[str]

class CanvasDisconnectArgs(TypedDict, total=False):
    name: Required[str]
    source: Required[str]
    target: Required[str]

class CanvasRemove_nodeArgs(TypedDict, total=False):
    name: Required[str]
    node_id: Required[str]

class CanvasUpdate_nodeArgs(TypedDict, total=False):
    name: Required[str]
    node_id: Required[str]
    title: str
    params: dict[str, Any]
    x: int
    y: int

class CapabilityCatalogArgs(TypedDict, total=False):
    kind: str
    query: str
    limit: int

class CapabilityListArgs(TypedDict, total=False):
    kind: Literal['node', 'operator', 'chart', 'platform']

class CapabilityLoadArgs(TypedDict, total=False):
    skill_id: Required[str]

class CatbusStatusArgs(TypedDict, total=False):
    pass

class ChartCatalogArgs(TypedDict, total=False):
    pass

class ChartRenderArgs(TypedDict, total=False):
    dataset_id: Required[str]
    chart_type: Required[str]
    x_field: str
    y_field: str
    value_field: str
    title: str
    engine: Literal['echarts', 'matplotlib']
    emit_latex: bool
    emit_latex_table: bool

class CodeReadArgs(TypedDict, total=False):
    path: Required[str]
    lines: int

class CodeSearchArgs(TypedDict, total=False):
    query: Required[str]

class CodebookApplyArgs(TypedDict, total=False):
    codebook: Required[dict[str, Any]]

class CoverageReadArgs(TypedDict, total=False):
    pass

class DatasetListArgs(TypedDict, total=False):
    pass

class DatasetPageArgs(TypedDict, total=False):
    dataset_id: str
    offset: int
    limit: int
    columns: list[str]
    width: int

class DatasetPeekArgs(TypedDict, total=False):
    dataset_id: str
    columns: list[str]
    rows: int
    width: int

class DatasetPreviewArgs(TypedDict, total=False):
    dataset_id: Required[str]
    rows: int

class DatasetProfileArgs(TypedDict, total=False):
    dataset_id: str

class DatasetQueryArgs(TypedDict, total=False):
    dataset_id: str
    op: Required[Literal['count', 'filter', 'groupby', 'max', 'mean', 'median', 'min', 'nunique', 'std', 'sum', 'value_counts']]
    columns: list[str]
    by: list[str]
    agg: Literal['count', 'max', 'mean', 'median', 'min', 'nunique', 'std', 'sum']
    where: dict[str, Any]
    limit: int
    width: int

class DatasetRequest_accessArgs(TypedDict, total=False):
    dataset_id: Required[str]
    rows: int
    reason: str

class DatasetSampleArgs(TypedDict, total=False):
    dataset_id: str
    limit: int
    columns: list[str]
    offset: int

class DocsSearchArgs(TypedDict, total=False):
    query: Required[str]
    limit: int

class DocumentMetaArgs(TypedDict, total=False):
    handle: Required[str]

class DocumentReadArgs(TypedDict, total=False):
    handle: Required[str]
    page: int
    limit: int

class ExportDeleteArgs(TypedDict, total=False):
    name: Required[str]
    group: str

class ExportListArgs(TypedDict, total=False):
    pass

class GitAmendArgs(TypedDict, total=False):
    root: str
    message: Required[str]

class GitBranch_createArgs(TypedDict, total=False):
    root: str
    branch: Required[str]

class GitBranchesArgs(TypedDict, total=False):
    root: str

class GitCheckoutArgs(TypedDict, total=False):
    root: str
    branch: Required[str]

class GitCommitArgs(TypedDict, total=False):
    root: str
    message: Required[str]

class GitDiffArgs(TypedDict, total=False):
    root: str
    path: str
    staged: bool

class GitDiscardArgs(TypedDict, total=False):
    root: str
    paths: Required[list[str]]

class GitInitArgs(TypedDict, total=False):
    root: str

class GitLogArgs(TypedDict, total=False):
    root: str
    limit: int

class GitPlanArgs(TypedDict, total=False):
    root: str
    action: Required[Literal['stage', 'unstage', 'discard', 'commit', 'amend', 'stash', 'pull', 'push', 'checkout', 'branch_create', 'init']]
    paths: list[str]
    message: str
    branch: str

class GitPullArgs(TypedDict, total=False):
    root: str

class GitPushArgs(TypedDict, total=False):
    root: str

class GitStageArgs(TypedDict, total=False):
    root: str
    paths: Required[list[str]]

class GitStashArgs(TypedDict, total=False):
    root: str
    message: str

class GitStatusArgs(TypedDict, total=False):
    root: str

class GitUnstageArgs(TypedDict, total=False):
    root: str
    paths: Required[list[str]]

class KnowledgeDeleteArgs(TypedDict, total=False):
    entry_id: Required[str]

class KnowledgeImportArgs(TypedDict, total=False):
    handle: Required[str]
    title: str
    collection_id: str
    tags: str
    project: str

class KnowledgeListArgs(TypedDict, total=False):
    collection_id: str
    project: str
    limit: int

class KnowledgeReadArgs(TypedDict, total=False):
    entry_id: Required[str]

class KnowledgeSearchArgs(TypedDict, total=False):
    query: Required[str]
    collection_id: str
    project: str
    limit: int

class KnowledgeWriteArgs(TypedDict, total=False):
    entry_id: str
    title: Required[str]
    body_md: str
    collection_id: str
    tags: str
    source_kind: str
    source_id: str
    links: list[dict[str, Any]]

class ModelCatalogArgs(TypedDict, total=False):
    task: str

class ModelInferArgs(TypedDict, total=False):
    model_id: Required[str]
    dataset_id: str
    rows: list[dict[str, Any]]
    column: Required[str]
    limit: int
    sample_rows: int

class ModelRerankArgs(TypedDict, total=False):
    query: Required[str]
    candidates: Required[list[str]]
    model: str
    top_k: int

class Node_resultApplyArgs(TypedDict, total=False):
    run_id: Required[str]
    node_id: Required[str]
    result: Required[Any]

class OperationAuditArgs(TypedDict, total=False):
    limit: int
    operation: str
    caller: str

class PanelDumpArgs(TypedDict, total=False):
    pass

class PanelListArgs(TypedDict, total=False):
    host: Literal['island', 'classic', 'all']

class PanelSetArgs(TypedDict, total=False):
    profile: str
    hidden: list[str]
    order: dict[str, Any]
    active: str

class PaperBuildArgs(TypedDict, total=False):
    run_id: Required[str]
    title: str

class ProcessCatalogArgs(TypedDict, total=False):
    pass

class ProjectCloseArgs(TypedDict, total=False):
    pass

class ProjectInitArgs(TypedDict, total=False):
    project: Required[str]
    name: str
    allowed_groups: list[str]

class ProjectOpenArgs(TypedDict, total=False):
    project: Required[str]

class ProjectPolicyArgs(TypedDict, total=False):
    project: str

class ProjectPolicy_writeArgs(TypedDict, total=False):
    project: Required[str]
    allowed_groups: Required[list[str]]

class ProjectStatusArgs(TypedDict, total=False):
    project: str

class ProjectWorkflow_listArgs(TypedDict, total=False):
    project: Required[str]

class ProjectWorkflow_readArgs(TypedDict, total=False):
    project: Required[str]
    name: Required[str]

class ProjectWorkflow_writeArgs(TypedDict, total=False):
    project: Required[str]
    name: Required[str]
    workflow: Required[dict[str, Any]]
    expected_revision: str

class PythonFilesArgs(TypedDict, total=False):
    pass

class PythonReadArgs(TypedDict, total=False):
    name: Required[str]
    max_bytes: int

class PythonRunArgs(TypedDict, total=False):
    script_id: Required[str]
    rows: list[dict[str, Any]]
    args: dict[str, Any]
    max_rows: int
    timeout: int

class PythonSave_scriptArgs(TypedDict, total=False):
    id: Required[str]
    name: Required[str]
    code: Required[str]
    description: str
    inputs: list[str]
    outputs: list[str]
    tags: list[str]

class PythonScriptArgs(TypedDict, total=False):
    script_id: Required[str]

class PythonScriptsArgs(TypedDict, total=False):
    pass

class PythonWriteArgs(TypedDict, total=False):
    name: Required[str]
    content: Required[str]

class ReportRenderArgs(TypedDict, total=False):
    run_id: Required[str]
    title: str
    options: dict[str, Any]
    include_conclusion: bool

class RunCmdArgs(TypedDict, total=False):
    command: Required[str]
    timeout: int

class RunConsoleArgs(TypedDict, total=False):
    run_id: str
    limit: int

class RunListArgs(TypedDict, total=False):
    pass

class RunLogArgs(TypedDict, total=False):
    run_id: Required[str]
    limit: int
    level: Literal['debug', 'info', 'warning', 'error']

class RunRerun_nodeArgs(TypedDict, total=False):
    run_id: Required[str]
    workflow_name: Required[str]
    node_id: Required[str]

class RunStatusArgs(TypedDict, total=False):
    run_id: str

class ScholarCollectArgs(TypedDict, total=False):
    query: Required[str]
    sources: list[str]
    limit: int
    year_from: int
    name: str

class ScholarSearchArgs(TypedDict, total=False):
    query: Required[str]
    sources: list[str]
    limit: int
    year_from: int

class TermLookupArgs(TypedDict, total=False):
    term: Required[str]
    sources: list[str]

class TodoAddArgs(TypedDict, total=False):
    title: Required[str]
    notes_md: str
    list_id: str
    due_date: str
    priority: int
    origin: Literal['user', 'plan', 'ai']
    conversation_id: str

class TodoCompleteArgs(TypedDict, total=False):
    todo_id: Required[str]
    done: bool

class TodoDeleteArgs(TypedDict, total=False):
    todo_id: Required[str]

class TodoListArgs(TypedDict, total=False):
    list_id: str
    status: Literal['open', 'done']
    limit: int

class TodoUpdateArgs(TypedDict, total=False):
    todo_id: Required[str]
    title: str
    notes_md: str
    list_id: str
    due_date: str
    priority: int
    tags: str

class WebFetchArgs(TypedDict, total=False):
    url: Required[str]

class WebSearchArgs(TypedDict, total=False):
    query: Required[str]
    limit: int

class WorkflowCreateArgs(TypedDict, total=False):
    name: Required[str]
    workflow: Required[dict[str, Any]]
    summary: str

class WorkflowCurrentArgs(TypedDict, total=False):
    name: str
    node_id: str

class WorkflowDeleteArgs(TypedDict, total=False):
    name: Required[str]

class WorkflowExportArgs(TypedDict, total=False):
    name: Required[str]

class WorkflowListArgs(TypedDict, total=False):
    pass

class WorkflowNodeArgs(TypedDict, total=False):
    node_id: Required[str]
    name: str
    run_id: str

class WorkflowReadArgs(TypedDict, total=False):
    name: Required[str]

class WorkflowRenameArgs(TypedDict, total=False):
    name: Required[str]
    new_name: Required[str]

class WorkflowRunArgs(TypedDict, total=False):
    name: Required[str]

class WorkflowSchemaArgs(TypedDict, total=False):
    pass

class WorkflowStopArgs(TypedDict, total=False):
    pass

class WorkflowUpdateArgs(TypedDict, total=False):
    name: Required[str]
    workflow: Required[dict[str, Any]]
    summary: str

class WorkflowValidateArgs(TypedDict, total=False):
    workflow: dict[str, Any]
    name: str

class WorkspaceImportArgs(TypedDict, total=False):
    path: Required[str]
    name: str
