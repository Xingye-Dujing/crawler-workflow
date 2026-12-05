"""Declarative HTTP tools: a data-only pack the assistant can call, with no code to trust.

A ``tool-pack`` manifest names, for each tool, the model-facing name and description, the JSON
schema of its arguments, one URL and the hosts it may reach. Installation validates that shape
(``extensions.manifest``); this module turns one validated entry into the ``ToolSpec`` the turn
builds, and performs the request at call time.

Three rules keep a pack from becoming an open proxy:

* **Only the declared hosts.** A redirect is not followed and a URL whose host is not in
  ``allowed_hosts`` is refused by name, so a pack cannot be pointed at another service later.
* **No stored secrets.** A header may only name an environment variable (``env:ACME_KEY``); the
  manifest, the install ledger and every list call carry the name, never the value.
* **Bounded answers.** The body is capped and the result says so; a tool that would paste a whole
  API response into the context is a context leak, not a feature.
"""

from __future__ import annotations

import json
import os
from urllib.parse import urlsplit

from ai.errors import AIError
from ai.types import ToolSpec

#: How much of one response reaches the model. A pack can return more by declaring a narrower tool.
MAX_CHARS = 4000


def _host(url: str) -> str:
    return str(urlsplit(url).hostname or '').lower()


def _headers(entry: dict) -> dict:
    out = {'Accept': 'application/json'}
    for name, value in (entry.get('headers') or {}).items():
        env_name = str(value or '')[len('env:') :] if str(value or '').startswith('env:') else ''
        secret = os.environ.get(env_name, '') if env_name else ''
        if not secret:
            raise AIError('ai.pluginSecretMissing', kind='config', name=env_name or str(name))
        out[str(name)] = secret
    return out


def _payload(entry: dict, args: dict) -> dict:
    return {'params': args} if str(entry.get('method') or 'GET').upper() == 'GET' else {'json': args}


def _answer(response) -> dict:
    body = response.text or ''
    truncated = len(body) > MAX_CHARS
    body = body[:MAX_CHARS]
    content_type = str(response.headers.get('Content-Type') or '')
    data = None
    if 'json' in content_type.lower():
        try:
            data = json.loads(body)
            body = json.dumps(data, ensure_ascii=False)[:MAX_CHARS]
        except ValueError:
            data = None
    return {
        'ok': bool(response.ok),
        'status': int(response.status_code),
        'data': data if data is not None else body,
        'truncated': truncated,
    }


def call(entry: dict, args: dict) -> dict:
    """One declared request; a host, a secret or a transport failure is a named refusal."""
    import requests

    url = str(entry.get('url') or '')
    host = _host(url)
    allowed = {str(item).strip().lower() for item in entry.get('allowed_hosts') or ()}
    if not host or host not in allowed:
        raise AIError('ai.pluginHostRefused', kind='refused', host=host or '(none)')
    try:
        response = requests.request(
            str(entry.get('method') or 'GET').upper(),
            url,
            headers=_headers(entry),
            timeout=int(entry.get('timeout') or 20),
            # A redirect would leave the host this pack declared, silently widening its reach.
            allow_redirects=False,
            **_payload(entry, args if isinstance(args, dict) else {}),
        )
    except requests.RequestException as exc:
        raise AIError('ai.pluginNetwork', kind='network', detail=str(exc)[:200]) from exc
    return _answer(response)


def build(entry: dict) -> ToolSpec:
    """One manifest tool entry as the ``ToolSpec`` a turn binds."""
    name = str(entry.get('name') or '').strip()

    def handler(args: dict, _ctx: dict) -> dict:
        return call(entry, args)

    return ToolSpec(
        name=name,
        description=str(entry.get('description') or ''),
        parameters=entry.get('parameters') or {'type': 'object', 'properties': {}},
        permission='net:http',
        handler=handler,
        builtin=False,
    )


def build_mcp(url: str, entry: dict) -> ToolSpec:
    """One tool discovered on a remote MCP server, bound to a call that re-handshakes."""
    from ai import mcp_client

    name = str(entry.get('name') or '').strip()

    def handler(args: dict, _ctx: dict) -> dict:
        return mcp_client.call_tool(url, name, args)

    return ToolSpec(
        name=name,
        description=str(entry.get('description') or name),
        parameters=entry.get('inputSchema') or {'type': 'object', 'properties': {}},
        permission='net:http',
        handler=handler,
        builtin=False,
    )
