// Generated from the operation registry by tools/gen_operations.py — do not edit.

export type CixiOperationId =
  | 'analysis.catalog'
  | 'analysis.run'
  | 'app.errors'
  | 'biblio.build'
  | 'biblio.sources'
  | 'browser.act'
  | 'browser.collect'
  | 'browser.open'
  | 'browser.screenshot'
  | 'browser.search'
  | 'browser.sources'
  | 'canvas.add_node'
  | 'canvas.connect'
  | 'canvas.disconnect'
  | 'canvas.remove_node'
  | 'canvas.update_node'
  | 'capability.catalog'
  | 'capability.list'
  | 'capability.load'
  | 'catbus.status'
  | 'chart.catalog'
  | 'chart.render'
  | 'code.read'
  | 'code.search'
  | 'codebook.apply'
  | 'coverage.read'
  | 'dataset.list'
  | 'dataset.page'
  | 'dataset.peek'
  | 'dataset.preview'
  | 'dataset.profile'
  | 'dataset.query'
  | 'dataset.request_access'
  | 'dataset.sample'
  | 'docs.search'
  | 'document.meta'
  | 'document.read'
  | 'export.delete'
  | 'export.list'
  | 'git.amend'
  | 'git.branch_create'
  | 'git.branches'
  | 'git.checkout'
  | 'git.commit'
  | 'git.diff'
  | 'git.discard'
  | 'git.init'
  | 'git.log'
  | 'git.plan'
  | 'git.pull'
  | 'git.push'
  | 'git.stage'
  | 'git.stash'
  | 'git.status'
  | 'git.unstage'
  | 'knowledge.delete'
  | 'knowledge.import'
  | 'knowledge.list'
  | 'knowledge.read'
  | 'knowledge.search'
  | 'knowledge.write'
  | 'model.catalog'
  | 'model.infer'
  | 'model.rerank'
  | 'node_result.apply'
  | 'operation.audit'
  | 'panel.dump'
  | 'panel.list'
  | 'panel.set'
  | 'paper.build'
  | 'process.catalog'
  | 'project.close'
  | 'project.init'
  | 'project.open'
  | 'project.policy'
  | 'project.policy_write'
  | 'project.status'
  | 'project.workflow_list'
  | 'project.workflow_read'
  | 'project.workflow_write'
  | 'python.files'
  | 'python.read'
  | 'python.run'
  | 'python.save_script'
  | 'python.script'
  | 'python.scripts'
  | 'python.write'
  | 'report.render'
  | 'run.cmd'
  | 'run.console'
  | 'run.list'
  | 'run.log'
  | 'run.rerun_node'
  | 'run.status'
  | 'scholar.collect'
  | 'scholar.search'
  | 'term.lookup'
  | 'todo.add'
  | 'todo.complete'
  | 'todo.delete'
  | 'todo.list'
  | 'todo.update'
  | 'web.fetch'
  | 'web.search'
  | 'workflow.create'
  | 'workflow.current'
  | 'workflow.delete'
  | 'workflow.export'
  | 'workflow.list'
  | 'workflow.node'
  | 'workflow.read'
  | 'workflow.rename'
  | 'workflow.run'
  | 'workflow.schema'
  | 'workflow.stop'
  | 'workflow.update'
  | 'workflow.validate'
  | 'workspace.import'
;

export interface AnalysisCatalogArgs {
}

export interface AnalysisRunArgs {
  /** The table to clean. */
  dataset_id: string;
  /** Ordered steps, each {op, params}; see analysis.catalog for the ops. */
  steps: Array<Record<string, unknown>>;
  /** Name for the result dataset. */
  name?: string;
}

export interface AppErrorsArgs {
  lines?: number;
}

export interface BiblioBuildArgs {
  /** The normalized record table. */
  dataset_id: string;
  /** The biblio node parameters (entity_type, output_shape, top_n, …). */
  params?: Record<string, unknown>;
  title?: string;
  export?: boolean;
}

export interface BiblioSourcesArgs {
}

export interface BrowserActArgs {
  action: "click" | "type" | "press" | "scroll" | "back" | "wait";
  /** Element number from browser_open (click/type/press). */
  target?: string;
  /** Text for type; enter/escape/tab for press; seconds or screens for scroll/wait. */
  value?: string;
}

export interface BrowserCollectArgs {
  /** Search for this and read the top hits. */
  query?: string;
  /** Read these pages instead of searching (at most eight). */
  urls?: Array<string>;
  limit?: number;
  /** One search source id (bing, baidu, google). */
  site?: string;
  /** Dataset name; defaults to the query. */
  name?: string;
}

export interface BrowserOpenArgs {
  /** An http(s) URL to open. */
  url: string;
  max_chars?: number;
  /** Also take one viewport screenshot and return its shot id. */
  screenshot?: boolean;
}

export interface BrowserScreenshotArgs {
  /** Capture the whole page instead of the viewport. */
  full?: boolean;
  element?: number;
}

export interface BrowserSearchArgs {
  /** What to search for, at most 128 characters. */
  query: string;
  limit?: number;
  /** One source id (bing, baidu, google). Omit to use this language’s order. */
  site?: string;
}

export interface BrowserSourcesArgs {
  limit?: number;
}

export interface CanvasAdd_nodeArgs {
  name: string;
  type: string;
  title?: string;
  params?: Record<string, unknown>;
  x?: number;
  y?: number;
}

export interface CanvasConnectArgs {
  name: string;
  source: string;
  target: string;
}

export interface CanvasDisconnectArgs {
  name: string;
  source: string;
  target: string;
}

export interface CanvasRemove_nodeArgs {
  name: string;
  node_id: string;
}

export interface CanvasUpdate_nodeArgs {
  name: string;
  node_id: string;
  title?: string;
  params?: Record<string, unknown>;
  x?: number;
  y?: number;
}

export interface CapabilityCatalogArgs {
  kind?: string;
  query?: string;
  limit?: number;
}

export interface CapabilityListArgs {
  kind?: "node" | "operator" | "chart" | "platform";
}

export interface CapabilityLoadArgs {
  skill_id: string;
}

export interface CatbusStatusArgs {
}

export interface ChartCatalogArgs {
}

export interface ChartRenderArgs {
  dataset_id: string;
  /** A key from chart.catalog. */
  chart_type: string;
  x_field?: string;
  y_field?: string;
  value_field?: string;
  title?: string;
  engine?: "echarts" | "matplotlib";
  emit_latex?: boolean;
  emit_latex_table?: boolean;
}

export interface CodeReadArgs {
  path: string;
  lines?: number;
}

export interface CodeSearchArgs {
  query: string;
}

export interface CodebookApplyArgs {
  codebook: Record<string, unknown>;
}

export interface CoverageReadArgs {
}

export interface DatasetListArgs {
}

export interface DatasetPageArgs {
  dataset_id?: string;
  offset?: number;
  limit?: number;
  columns?: Array<string>;
  width?: number;
}

export interface DatasetPeekArgs {
  dataset_id?: string;
  columns?: Array<string>;
  rows?: number;
  width?: number;
}

export interface DatasetPreviewArgs {
  dataset_id: string;
  rows?: number;
}

export interface DatasetProfileArgs {
  dataset_id?: string;
}

export interface DatasetQueryArgs {
  dataset_id?: string;
  op: "count" | "filter" | "groupby" | "max" | "mean" | "median" | "min" | "nunique" | "std" | "sum" | "value_counts";
  columns?: Array<string>;
  by?: Array<string>;
  agg?: "count" | "max" | "mean" | "median" | "min" | "nunique" | "std" | "sum";
  /** Optional filter: {column, op: eq|ne|gt|gte|lt|lte|contains, value}. */
  where?: { column?: string; op?: string; value?: unknown };
  limit?: number;
  width?: number;
}

export interface DatasetRequest_accessArgs {
  dataset_id: string;
  /** Maximum rows to read in this conversation; 0 = all rows. */
  rows?: number;
  /** Why the rows are needed. */
  reason?: string;
}

export interface DatasetSampleArgs {
  dataset_id?: string;
  limit?: number;
  columns?: Array<string>;
  offset?: number;
}

export interface DocsSearchArgs {
  /** Words or a Chinese phrase to look for. */
  query: string;
  limit?: number;
}

export interface DocumentMetaArgs {
  /** A handle from export_list. */
  handle: string;
}

export interface DocumentReadArgs {
  handle: string;
  /** First PDF page, 1-based. */
  page?: number;
  /** Character cap; the server applies its own ceiling. */
  limit?: number;
}

export interface ExportDeleteArgs {
  name: string;
  group?: string;
}

export interface ExportListArgs {
}

export interface GitAmendArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  message: string;
}

export interface GitBranch_createArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  branch: string;
}

export interface GitBranchesArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
}

export interface GitCheckoutArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  branch: string;
}

export interface GitCommitArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  message: string;
}

export interface GitDiffArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  path?: string;
  staged?: boolean;
}

export interface GitDiscardArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  /** Repository-relative paths. */
  paths: Array<string>;
}

export interface GitInitArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
}

export interface GitLogArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  limit?: number;
}

export interface GitPlanArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  action: "stage" | "unstage" | "discard" | "commit" | "amend" | "stash" | "pull" | "push" | "checkout" | "branch_create" | "init";
  /** Repository-relative paths. */
  paths?: Array<string>;
  message?: string;
  branch?: string;
}

export interface GitPullArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
}

export interface GitPushArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
}

export interface GitStageArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  /** Repository-relative paths. */
  paths: Array<string>;
}

export interface GitStashArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  message?: string;
}

export interface GitStatusArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
}

export interface GitUnstageArgs {
  /** A repository path; omitted means the open project. */
  root?: string;
  /** Repository-relative paths. */
  paths: Array<string>;
}

export interface KnowledgeDeleteArgs {
  /** The entry id from knowledge_list or knowledge_search. */
  entry_id: string;
}

export interface KnowledgeImportArgs {
  handle: string;
  title?: string;
  collection_id?: string;
  tags?: string;
  project?: string;
}

export interface KnowledgeListArgs {
  collection_id?: string;
  project?: string;
  limit?: number;
}

export interface KnowledgeReadArgs {
  /** The entry id from knowledge_list or knowledge_search. */
  entry_id: string;
}

export interface KnowledgeSearchArgs {
  query: string;
  collection_id?: string;
  project?: string;
  limit?: number;
}

export interface KnowledgeWriteArgs {
  entry_id?: string;
  title: string;
  body_md?: string;
  collection_id?: string;
  tags?: string;
  source_kind?: string;
  source_id?: string;
  links?: Array<Record<string, unknown>>;
}

export interface ModelCatalogArgs {
  /** Optional task or family to narrow the list, e.g. sentiment or embedding. */
  task?: string;
}

export interface ModelInferArgs {
  /** A model id from models_catalog. */
  model_id: string;
  dataset_id?: string;
  rows?: Array<Record<string, unknown>>;
  /** The text column to read. */
  column: string;
  /** Max rows to read; hard cap 200. */
  limit?: number;
  sample_rows?: number;
}

export interface ModelRerankArgs {
  query: string;
  candidates: Array<string>;
  model?: string;
  top_k?: number;
}

export interface Node_resultApplyArgs {
  run_id: string;
  node_id: string;
  result: unknown;
}

export interface OperationAuditArgs {
  limit?: number;
  operation?: string;
  caller?: string;
}

export interface PanelDumpArgs {
}

export interface PanelListArgs {
  host?: "island" | "classic" | "all";
}

export interface PanelSetArgs {
  profile?: string;
  hidden?: Array<string>;
  order?: Record<string, unknown>;
  active?: string;
}

export interface PaperBuildArgs {
  run_id: string;
  title?: string;
}

export interface ProcessCatalogArgs {
}

export interface ProjectCloseArgs {
}

export interface ProjectInitArgs {
  project: string;
  name?: string;
  /** Operation groups a host may use, e.g. dataset, run, workflow. Empty = all. */
  allowed_groups?: Array<string>;
}

export interface ProjectOpenArgs {
  project: string;
}

export interface ProjectPolicyArgs {
  /** Defaults to the open project. */
  project?: string;
}

export interface ProjectPolicy_writeArgs {
  project: string;
  /** Groups from project.policy; [] removes the boundary. */
  allowed_groups: Array<string>;
}

export interface ProjectStatusArgs {
  /** Defaults to the open project. */
  project?: string;
}

export interface ProjectWorkflow_listArgs {
  project: string;
}

export interface ProjectWorkflow_readArgs {
  project: string;
  name: string;
}

export interface ProjectWorkflow_writeArgs {
  project: string;
  name: string;
  workflow: Record<string, unknown>;
  expected_revision?: string;
}

export interface PythonFilesArgs {
}

export interface PythonReadArgs {
  name: string;
  max_bytes?: number;
}

export interface PythonRunArgs {
  /** Script id or exact name. */
  script_id: string;
  rows?: Array<Record<string, unknown>>;
  args?: Record<string, unknown>;
  max_rows?: number;
  timeout?: number;
}

export interface PythonSave_scriptArgs {
  /** Lower snake id, e.g. clean_city_column. */
  id: string;
  name: string;
  /** The script body (CIXI_INPUT/CIXI_OUTPUT). */
  code: string;
  description?: string;
  inputs?: Array<string>;
  outputs?: Array<string>;
  tags?: Array<string>;
}

export interface PythonScriptArgs {
  /** Script id or exact name. */
  script_id: string;
}

export interface PythonScriptsArgs {
}

export interface PythonWriteArgs {
  name: string;
  content: string;
}

export interface ReportRenderArgs {
  run_id: string;
  title?: string;
  /** The panel’s report options object. */
  options?: Record<string, unknown>;
  /** Refused by name when true: no model calls from this surface. */
  include_conclusion?: boolean;
}

export interface RunCmdArgs {
  /** Program and arguments, e.g. "git status". */
  command: string;
  timeout?: number;
}

export interface RunConsoleArgs {
  run_id?: string;
  limit?: number;
}

export interface RunListArgs {
}

export interface RunLogArgs {
  run_id: string;
  limit?: number;
  level?: "debug" | "info" | "warning" | "error";
}

export interface RunRerun_nodeArgs {
  /** The failed run whose subtree should run again. */
  run_id: string;
  /** The SAVED workflow file that produced the run. Never load it onto the canvas; the file must still match the run record. */
  workflow_name: string;
  /** The failed node; its downstream runs again too. */
  node_id: string;
}

export interface RunStatusArgs {
  run_id?: string;
}

export interface ScholarCollectArgs {
  /** A topic, a title or a DOI. */
  query: string;
  sources?: Array<string>;
  limit?: number;
  year_from?: number;
  /** Dataset name; defaults to the query. */
  name?: string;
}

export interface ScholarSearchArgs {
  /** A topic, a title or a DOI, at most 200 characters. */
  query: string;
  /** Ids: openalex, crossref, arxiv, pubmed, cnki. Omit for the keyless four. */
  sources?: Array<string>;
  limit?: number;
  /** Drop known earlier years. */
  year_from?: number;
}

export interface TermLookupArgs {
  /** The term, at most 120 characters. */
  term: string;
  /** Ids: baike, wikipedia_zh, wikipedia_en. Omit for the Chinese pair. */
  sources?: Array<string>;
}

export interface TodoAddArgs {
  title: string;
  notes_md?: string;
  list_id?: string;
  /** Local calendar date, YYYY-MM-DD. */
  due_date?: string;
  priority?: number;
  origin?: "user" | "plan" | "ai";
  conversation_id?: string;
}

export interface TodoCompleteArgs {
  /** The todo row id from todo_list or todo_add. */
  todo_id: string;
  done?: boolean;
}

export interface TodoDeleteArgs {
  /** The todo row id from todo_list or todo_add. */
  todo_id: string;
}

export interface TodoListArgs {
  list_id?: string;
  status?: "open" | "done";
  limit?: number;
}

export interface TodoUpdateArgs {
  /** The todo row id from todo_list or todo_add. */
  todo_id: string;
  title?: string;
  notes_md?: string;
  list_id?: string;
  due_date?: string;
  priority?: number;
  tags?: string;
}

export interface WebFetchArgs {
  /** An http(s) URL to read. */
  url: string;
}

export interface WebSearchArgs {
  /** What to search for, at most 128 characters. */
  query: string;
  limit?: number;
}

export interface WorkflowCreateArgs {
  name: string;
  workflow: Record<string, unknown>;
  summary?: string;
}

export interface WorkflowCurrentArgs {
  name?: string;
  node_id?: string;
}

export interface WorkflowDeleteArgs {
  name: string;
}

export interface WorkflowExportArgs {
  name: string;
}

export interface WorkflowListArgs {
}

export interface WorkflowNodeArgs {
  node_id: string;
  name?: string;
  run_id?: string;
}

export interface WorkflowReadArgs {
  name: string;
}

export interface WorkflowRenameArgs {
  name: string;
  new_name: string;
}

export interface WorkflowRunArgs {
  name: string;
}

export interface WorkflowSchemaArgs {
}

export interface WorkflowStopArgs {
}

export interface WorkflowUpdateArgs {
  name: string;
  workflow: Record<string, unknown>;
  summary?: string;
}

export interface WorkflowValidateArgs {
  workflow?: Record<string, unknown>;
  name?: string;
}

export interface WorkspaceImportArgs {
  /** Absolute path to the file. */
  path: string;
  /** Dataset name; defaults to the file name. */
  name?: string;
}
