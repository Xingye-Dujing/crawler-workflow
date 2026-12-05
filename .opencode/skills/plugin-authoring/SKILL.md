---
name: plugin-authoring
description: Write or review a 采析绘 AI plugin manifest — a declarative skill pack, HTTP tool pack or remote MCP server, or a local code plugin — with the correct id, version, api, kind, permissions and contributions. Use when adding an extension or auditing an install.
---

# Plugin authoring

`backend/extensions/manifest.py` validates every install; `backend/ai_host/harness/plugins.py`
keeps the per-account install ledger and builds the per-turn overlays;
`backend/ai/plugin_tools.py` turns a declared HTTP tool into a `ToolSpec`;
`backend/ai/mcp_client.py` speaks to a remote MCP server. A manifest is data unless `kind` is
`code`.

## Activated kinds (2026-12)

| kind | what it adds | permission |
|---|---|---|
| `skill-pack` | skills rendered beside the built-ins | any `read:*` the skill uses |
| `tool-pack` | declared HTTP tools bound per turn | `net:http` |
| `mcp-server` | a remote MCP server's tools, discovered at install | `net:http` |
| `provider-pack` | an OpenAI-compatible endpoint and its models, offered to the installing account | `provider:custom` |
| `code` | a local Python file whose `register(registry)` adds tools/providers/skills; local/admin only, cloud refuses it | `code:execute` |

## Manifest

```json
{
  "id": "acme.research-pack",
  "name": "Acme research pack",
  "version": "1.0.0",
  "api": 1,
  "kind": "skill-pack",
  "description": "Two project research skills.",
  "permissions": ["read:docs", "read:dataset"],
  "skills": [
    {
      "id": "acme.research.data",
      "name": "Acme data",
      "description": "Answer from the project data only.",
      "prompt": "Answer only from the supplied context; cite the source.",
      "context": ["project", "docs", "dataset"],
      "tools": ["dataset_profile", "docs_search"],
      "suggested": ["Summarize the project docs."]
    }
  ]
}
```

A tool pack declares one entry per tool:

```json
{
  "id": "acme.tools",
  "name": "Acme tools",
  "version": "1.0.0",
  "api": 1,
  "kind": "tool-pack",
  "permissions": ["net:http"],
  "tools": [
    {
      "name": "acme_lookup",
      "description": "Look up one record by id.",
      "url": "https://api.acme.com/v1/records",
      "allowed_hosts": ["api.acme.com"],
      "method": "GET",
      "timeout": 20,
      "headers": {"X-Api-Key": "env:ACME_KEY"},
      "parameters": {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "required": ["id"]
      }
    }
  ]
}
```

A remote MCP server pack declares one URL:

```json
{
  "id": "acme.mcp",
  "name": "Acme MCP",
  "version": "1.0.0",
  "api": 1,
  "kind": "mcp-server",
  "permissions": ["net:http"],
  "url": "https://mcp.acme.com/mcp"
}
```

A provider pack declares an OpenAI-compatible endpoint and the models it serves:

```json
{
  "id": "acme.provider",
  "name": "Acme provider",
  "version": "1.0.0",
  "api": 1,
  "kind": "provider-pack",
  "permissions": ["provider:custom"],
  "providers": [
    {
      "id": "acme",
      "name": "Acme AI",
      "description": "An OpenAI-compatible endpoint.",
      "base_url": "https://api.acme.com/v1/chat/completions",
      "requires_key": true,
      "capabilities": ["tools", "thinking"],
      "models": [
        {"id": "acme-large", "label": "Acme Large", "max_context": 128000, "capabilities": ["tools"]}
      ]
    }
  ]
}
```

Every capability must be one the turn can act on (`tools`, `thinking`, `web_search`, `read_url`,
`vision`, `inline_images`, `files`, `ask_user`, `continue`, `safety`, `title`, `latest_reminder`);
an unknown promise is refused. The provider id must not shadow a built-in (`deepseek`,
`opencode_go`, `openrouter`, `ollama`) or a sibling pack.

A code plugin points at a file the user placed in the account's `ai_plugins/` directory:

```json
{
  "id": "acme.code",
  "name": "Acme code",
  "version": "1.0.0",
  "api": 1,
  "kind": "code",
  "permissions": ["code:execute"],
  "entry": "acme/plugin.py"
}
```

```python
def register(registry):
    registry.add_tool(
        'acme_echo',
        'Echo the arguments back.',
        {'type': 'object', 'properties': {}},
        lambda args, ctx: {'ok': True, 'args': args},
        permission='read:project',
    )
    # registry.add_provider(provider) / registry.add_skill(id=..., name=..., prompt=..., tools=[...])
```

Rules:

- `id` matches `^[a-z][a-z0-9._-]{2,63}$`; `version` is `x.y.z`; `api` is `1`; `kind` is one of the
  five above.
- A tool name is `^[a-z][a-z0-9_]{1,63}$` and must not shadow a product tool
  (`ai.tools.TOOLS`) or another installed pack — that is `plugin.builtinConflict`.
- A tool URL is `http(s)`, its host must appear in `allowed_hosts`, the method is `GET` or `POST`,
  and the timeout is 1–60 s. Redirects are not followed, so a pack cannot leave its declared hosts.
- A header value is `env:NAME` only. The manifest, the ledger and every list call carry the name;
  the value is read from the process environment at call time and never stored.
- The answer body is capped at `plugin_tools.MAX_CHARS` and the result says `truncated: true`.
- An `mcp-server` install performs `initialize` + `tools/list`; an unreachable server is refused by
  name (`plugin.mcpUnreachable`) and nothing is stored. Tools are cached in the install row —
  re-install to refresh a changed server. Only the http transport is supported; a local stdio
  command would be code execution and belongs to `kind: "code"`.

## Install and lifecycle

1. The panel posts the manifest to `POST /api/ai/ws/plugins`.
2. The server validates it, refuses a duplicate id, refuses a tool name that collides with a
   built-in or a sibling pack, discovers a remote MCP server's tools, and writes one ledger row.
3. `POST /api/ai/ws/plugins/<id>/enable` toggles it; `DELETE /api/ai/ws/plugins/<id>` removes it.
   Disabling rebuilds the turn without the pack's tools and removes its skills.
4. The ledger lives in the account's `ai.db` (`__machine__/plugins.installed`), so an install
   affects only the account that made it. Conversations keep their transcript; a tool that no
   longer exists is never called by the model.

## Audit checklist

- Manifest id/version/api/kind/permissions declared and valid; the kind's required permission present.
- Tool entries: name, description, URL host in `allowed_hosts`, schema is an object, secrets only as
  `env:NAME`, timeout bounded.
- No tool name shadows a product tool or another pack (`plugin.builtinConflict`).
- An `mcp-server` URL is http(s); its tools were discovered at install, not invented by the model.
- A `provider-pack` is resolved from the account's ledger: the picker lists it and the chat door
  builds its model through the shared OpenAI-compatible transport. The key is entered in the panel
  like any other provider's and is never stored in the manifest.
- A `code` plugin's `entry` is a relative `.py` path resolved inside `ai_plugins/` (no `..`, no
  absolute path, no symlink escape). The file is imported in this process at install (a broken file
  fails there with `plugin.codeFailed`) and re-loaded when its mtime/size changes. Cloud mode refuses
  it by name (`plugin.codeCloudRefused`), and the install route refuses a non-administrator when
  accounts are on. This is not a sandbox.
- Add a unit test in `tests/unit/ai/test_harness_plugins.py` (lifecycle, collisions) and
  `tests/unit/ai/test_plugin_tools.py` (host, secret, truncation) for any new branch.
