"""(When to use, when not to) for every operation group, as data.

A generated skill page opens with this paragraph, and it is hand-written because it is a teaching
decision no operation field answers. It lives apart from the renderer in ``surfaces.spec`` so the
table can grow with a new operation group without pushing the OpenAPI/SDK renderer over its
module budget. A group without an entry is a failed test, never a blank page.
"""

from __future__ import annotations

#: (when to use, when not to) for every operation group. A new group must state it: a generated
#: skill whose introduction is empty teaches nothing, and silence would look like a decision.
GROUP_GUIDANCE: dict[str, tuple[str, str]] = {
    'analysis': (
        'Apply a cleaning/analysis pipeline to a table the product already holds.',
        'Do not use it to read a table — preview it first, and never hand an LLM-only op to this '
        'deterministic pipeline (it is refused by name).',
    ),
    'app': (
        'Read the application error log when a run or the page failed.',
        'Do not treat a log line as the answer to a data question.',
    ),
    'biblio': (
        'Turn a bibliographic export into a network table, and read which exports can be read.',
        'Not a crawler and not a citation formatter: records come from a file the user exported.',
    ),
    'browser': (
        'Search the public web and read one page in this machine’s real Chrome, with a screenshot the user can open.',
        'Not a crawler and not a way around a login wall: it reads what a person sees, one page at a '
        'time, and refuses a private address or a captcha by name.',
    ),
    'canvas': (
        'Edit one node or wire at a time on the open canvas.',
        'Do not rewrite the whole graph with these verbs; use workflow.update for a full draft.',
    ),
    'capability': (
        'Read the legal vocabulary (nodes, operators, charts, platforms) before choosing an id.',
        'Do not invent a node type, operator or chart key from memory; unknown ids are refused.',
    ),
    'catbus': (
        'Check the second crawl backend (Node adapter and CLI) before deciding how to crawl.',
        'Do not install anything on the strength of this answer; report the named reason first.',
    ),
    'chart': (
        'Render a registered chart from a dataset, and read which columns each chart requires.',
        'Do not guess column names: read the chart contract, and prefer preview before a render.',
    ),
    'code': (
        "Read this product's own source when the user asks how something is implemented.",
        'Do not use it to read user data or to run code; it is a read-only source browser.',
    ),
    'codebook': (
        "Apply a coding book's labels to a table the user has reviewed.",
        'Not a free rewrite: it replaces coding columns, so the owner must consent to the call.',
    ),
    'coverage': (
        'Check which capabilities have an AI entry and which are product gaps.',
        'Do not read a gap as a broken tool: it names a capability no entry reaches yet.',
    ),
    'dataset': (
        'Import, inspect, page and export tables that the product stores.',
        'Do not pull a whole table into context; preview, then page or query.',
    ),
    'docs': (
        "Search this product's documentation for how a feature works.",
        'Not a substitute for the capability catalogue when choosing an id to run.',
    ),
    'document': (
        'Read one exported file (PDF/CSV/Markdown/text) through a signed handle, metadata first.',
        'A handle names a listed file, never a path; read a PDF page by page and say when the text was truncated.',
    ),
    'todo': (
        "Keep the user's own todo list: list, add, edit, finish or delete one item.",
        'It is not the per-turn plan: never reorder or bulk-delete, and deleting one is irreversible.',
    ),
    'knowledge': (
        "Keep the user's knowledge base: search, read, write, import a produced file, delete one entry.",
        'Notes are the person’s, not the plan’s: search before writing, keep the source, and delete only on request.',
    ),
    'git': (
        'Read and change the project’s git repository: status, diff, stage, commit, branches, pull/push.',
        'Writes are real: show the command first, never force/clean/reset, and push or discard only with consent.',
    ),
    'panel': (
        'Inspect or change which UI panels this account shows, and dump where each layout field came from.',
        'It changes the workspace’s layout, not what a panel can do: disabling one withdraws its capability.',
    ),
    'export': (
        'List or delete deliverables the product wrote into the export folder.',
        "Deleting is irreversible: it needs the owner's consent and is never a cleanup shortcut.",
    ),
    'model': (
        'Run the local model services (inference, rerank, catalogue) on text the user supplied.',
        'Do not call a hosted model through it; keys stay in the client, not in a tool argument.',
    ),
    'node_result': (
        "Adopt a stored run's node rows over the open canvas.",
        'Destroys what the canvas holds now: ask the owner before applying a stored result.',
    ),
    'operation': (
        'Read the audit ledger of what a host or the CLI changed.',
        'Read-only history: it is not a way to undo a call.',
    ),
    'paper': (
        'Build the LaTeX/PDF paper for a finished run from the files it filed.',
        'Not a re-render and not a free-form document writer: only the run’s own figures and tables enter.',
    ),
    'process': (
        'Read the text-processing operations and the switches they accept.',
        'The catalogue is vocabulary, not execution; a run needs a canvas or analysis step.',
    ),
    'project': (
        'Open, close, inspect or restrict a project directory, and read/write its workflow files.',
        "A project's agent boundary is the owner's decision; a host cannot lift or rewrite it.",
    ),
    'python': (
        "Keep and run Python scripts in the product's own script library (local only).",
        'Not a sandbox and not a way to reach the network: say so before running untrusted code.',
    ),
    'report': (
        'Render the self-contained HTML report for a finished run.',
        'The model-written conclusion is a panel action; this surface refuses it rather than inventing one.',
    ),
    'run': (
        'Inspect, stop or rerun parts of a run, and read its console.',
        "Rerunning a node drops its rows: it spends real work and needs the owner's consent.",
    ),
    'scholar': (
        'Search the scholarly indices into this product’s bibliographic table, and save the rows as a dataset.',
        'Metadata, not full text; 知网 needs the user’s saved login, and a saved table is reproducible only '
        'because the query is re-run rather than accepted from the caller.',
    ),
    'term': (
        'Look a professional term up and return its definitions with the URL to cite.',
        'Community definitions, not this project’s own vocabulary; and the overlap number measures wording, not truth.',
    ),
    'web': (
        'Fetch one page or search the web for material the user asked about.',
        'Do not paste a whole page into the answer; fetch, summarize, cite.',
    ),
    'workflow': (
        'Read, validate, run or replace a saved workflow, and edit the open canvas file.',
        'Running spends accounts and time; validate first and let the owner consent to a run.',
    ),
    'workspace': (
        'Import a local table file or run one whitelisted program on this machine.',
        'Machine-level: refused by name on a hosted account, and never a general shell.',
    ),
}
