"""Plugin manifests and the permission vocabulary.

A manifest is data. It names what the plugin contributes, which permissions it needs and which
API version it was written for; the host validates all three before a single handler is reached.
"""

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

API_VERSION = 1

PLUGIN_ID_RE = re.compile(r'^[a-z][a-z0-9._-]{2,63}$')
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+$')
#: A contributed tool is a model-facing function name: lowercase snake_case, no dots (a dot would
#: read as a namespace the product does not have).
TOOL_NAME_RE = re.compile(r'^[a-z][a-z0-9_]{1,63}$')
HOST_RE = re.compile(r'^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$')
ENV_REF = re.compile(r'^env:([A-Z][A-Z0-9_]{1,63})$')
#: A provider id reads like the built-ins' (``openrouter``, ``ollama``), not like a plugin id.
PROVIDER_ID_RE = re.compile(r'^[a-z][a-z0-9_]{1,31}$')
MODEL_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$')
#: What a provider may promise. A capability the turn cannot act on would be a switch that does
#: nothing, so the manifest is validated against the product's own vocabulary.
PROVIDER_CAPABILITIES = frozenset(
    {
        'tools',
        'thinking',
        'web_search',
        'read_url',
        'vision',
        'inline_images',
        'files',
        'ask_user',
        'continue',
        'safety',
        'title',
        'latest_reminder',
    }
)

PERMISSIONS = frozenset(
    {
        'read:project',
        'read:canvas',
        'read:dataset',
        'read:run',
        'read:docs',
        'read:code',
        'read:web',
        'net:http',
        'provider:custom',
        'code:execute',
    }
)

KINDS = frozenset({'skill-pack', 'provider-pack', 'tool-pack', 'mcp-server', 'code'})

CONTRIBUTIONS = frozenset({'skills', 'providers', 'tools', 'ui'})


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version: str
    kind: str
    api: int = API_VERSION
    permissions: frozenset = frozenset()
    skills: tuple = ()
    providers: tuple = ()
    tools: tuple = ()
    ui: tuple = ()
    entry: str = ''
    description: str = ''
    raw: dict = field(default_factory=dict, compare=False)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'version': self.version,
            'kind': self.kind,
            'api': self.api,
            'permissions': sorted(self.permissions),
            'skills': list(self.skills),
            'providers': list(self.providers),
            'tools': list(self.tools),
            'ui': list(self.ui),
            'entry': self.entry,
            'description': self.description,
        }


def _url_host(url: str, what: str) -> str:
    """The lowercased host of an http(s) URL, or a refusal named after the field that carried it."""
    from urllib.parse import urlsplit

    parts = urlsplit(str(url or ''))
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError(f'{what} must be an http(s) URL')
    return parts.hostname.lower()


def _validate_tool(tool: dict, index: int) -> None:
    """One contributed HTTP tool: a name the model can call, one URL and the hosts it may reach."""
    label = f'tool {index}'
    name = str(tool.get('name') or '').strip()
    if not TOOL_NAME_RE.match(name):
        raise ValueError(f'{label} needs a snake_case name (got {name or "(empty)"})')
    if not str(tool.get('description') or '').strip():
        raise ValueError(f'{label} needs a description the model can choose on')
    host = _url_host(str(tool.get('url') or ''), f'{label} url')
    allowed = tool.get('allowed_hosts')
    if not isinstance(allowed, list) or not allowed:
        raise ValueError(f'{label} must declare allowed_hosts')
    hosts = [str(item).strip().lower() for item in allowed]
    for entry in hosts:
        if not HOST_RE.match(entry):
            raise ValueError(f'{label} allowed_hosts entry {entry!r} is not a host')
    if host not in hosts:
        raise ValueError(f'{label} url host {host!r} is not in allowed_hosts')
    method = str(tool.get('method') or 'GET').upper()
    if method not in ('GET', 'POST'):
        raise ValueError(f'{label} method must be GET or POST')
    parameters = tool.get('parameters')
    if parameters is not None and (not isinstance(parameters, dict) or parameters.get('type') != 'object'):
        raise ValueError(f'{label} parameters must be a JSON object schema')
    headers = tool.get('headers') or {}
    if not isinstance(headers, dict):
        raise ValueError(f'{label} headers must be an object')
    for header, value in headers.items():
        if not re.match(r'^[A-Za-z][A-Za-z0-9-]{1,63}$', str(header)):
            raise ValueError(f'{label} header name {header!r} is not a header token')
        # A manifest is data a user pastes; a literal secret in it would be stored in the ledger
        # and shown by every list call. Only the NAME of an environment variable may appear.
        if not ENV_REF.match(str(value or '')):
            raise ValueError(f'{label} header {header} must name a secret as env:NAME')
    timeout = tool.get('timeout', 20)
    if not isinstance(timeout, int) or not 1 <= timeout <= 60:
        raise ValueError(f'{label} timeout must be an integer between 1 and 60')


def _validate_mcp(payload: dict) -> None:
    """A remote MCP server: one http(s) URL. A local command is code execution, not this kind."""
    transport = str(payload.get('transport') or 'http').strip().lower()
    if transport != 'http':
        raise ValueError('an mcp-server pack supports only the http transport')
    _url_host(str(payload.get('url') or ''), 'mcp server url')


def _validate_provider(entry: dict, index: int) -> None:
    """One provider: an id the picker keys on, a base URL and at least one model with its promises."""
    label = f'provider {index}'
    identifier = str(entry.get('id') or '').strip()
    if not PROVIDER_ID_RE.match(identifier):
        raise ValueError(f'{label} needs a lowercase id (got {identifier or "(empty)"})')
    if not str(entry.get('name') or '').strip():
        raise ValueError(f'{label} needs a name')
    _url_host(str(entry.get('base_url') or ''), f'{label} base_url')
    models = entry.get('models')
    if not isinstance(models, list) or not models:
        raise ValueError(f'{label} must declare at least one model')
    for position, model in enumerate(models, 1):
        if not isinstance(model, dict):
            raise ValueError(f'{label} model {position} must be an object')
        if not MODEL_ID_RE.match(str(model.get('id') or '')):
            raise ValueError(f'{label} model {position} needs an id')
        context = model.get('max_context', 128000)
        if not isinstance(context, int) or not 1 <= context <= 10_000_000:
            raise ValueError(f'{label} model {position} max_context is not a token count')
        unknown = frozenset(str(item) for item in model.get('capabilities') or ()) - PROVIDER_CAPABILITIES
        if unknown:
            raise ValueError(f'{label} model {position} promises unknown capabilities: {", ".join(sorted(unknown))}')
    unknown = frozenset(str(item) for item in entry.get('capabilities') or ()) - PROVIDER_CAPABILITIES
    if unknown:
        raise ValueError(f'{label} promises unknown capabilities: {", ".join(sorted(unknown))}')
    if not isinstance(entry.get('requires_key', True), bool):
        raise ValueError(f'{label} requires_key must be a bool')


def _validate_code(payload: dict) -> None:
    """A code entry is a relative ``.py`` path inside the account's plugin directory."""
    entry = PurePosixPath(str(payload.get('entry') or ''))
    if not str(payload.get('entry') or '').strip():
        raise ValueError('a code plugin must declare its entry file')
    if entry.is_absolute() or '..' in entry.parts or entry.suffix != '.py':
        raise ValueError('a code plugin entry must be a relative .py path')


def validate_manifest(payload) -> Manifest:
    if not isinstance(payload, dict):
        raise ValueError('manifest must be an object')
    plugin_id = str(payload.get('id') or '').strip()
    if not PLUGIN_ID_RE.match(plugin_id):
        raise ValueError(f'invalid plugin id: {plugin_id or "(empty)"}')
    name = str(payload.get('name') or plugin_id).strip()
    version = str(payload.get('version') or '').strip()
    if not VERSION_RE.match(version):
        raise ValueError('version must look like 1.2.3')
    kind = str(payload.get('kind') or 'skill-pack').strip()
    if kind not in KINDS:
        raise ValueError(f'unknown plugin kind: {kind}')
    api = int(payload.get('api') or payload.get('api_version') or API_VERSION)
    if api != API_VERSION:
        raise ValueError(f'unsupported plugin API {api}')
    permissions = frozenset(str(item) for item in payload.get('permissions') or ())
    unknown = permissions - PERMISSIONS
    if unknown:
        raise ValueError(f'unknown permission(s): {", ".join(sorted(unknown))}')
    if kind == 'code' and 'code:execute' not in permissions:
        raise ValueError('a code plugin must request code:execute')
    if kind == 'provider-pack' and 'provider:custom' not in permissions:
        raise ValueError('a provider pack must request provider:custom')
    if kind == 'tool-pack' and 'net:http' not in permissions:
        raise ValueError('a tool pack must request net:http')
    if kind == 'mcp-server' and 'net:http' not in permissions:
        raise ValueError('an mcp-server pack must request net:http')
    if kind == 'skill-pack' and tuple(payload.get('ui') or ()):
        # A skill pack writes only this account's skill library, which is why the install route
        # lets a non-admin add one. ``ui`` contributions go into the PROCESS-WIDE host registry,
        # so allowing them here would turn that exemption into an authorization bypass.
        raise ValueError('a skill pack may not register process-wide ui contributions')
    # Every contribution list is walked with ``.get`` by the installer, so an entry that is not an
    # object used to be an AttributeError deep inside install — an HTML 500 the panel cannot parse —
    # instead of the named bad-manifest the route already turns into a 400. A ui entry also needs
    # its own id: that id is half of the process-wide registration name.
    for list_name in ('skills', 'providers', 'tools', 'ui'):
        entries = payload.get(list_name) or ()
        if not isinstance(entries, (list, tuple)):
            raise ValueError(f'{list_name} must be a list')
        for index, item in enumerate(entries, 1):
            if not isinstance(item, dict):
                raise ValueError(f'{list_name} entry {index} must be an object')
            if list_name == 'ui' and not str(item.get('id') or '').strip():
                raise ValueError(f'ui entry {index} needs an id')
    if kind == 'tool-pack':
        if not payload.get('tools'):
            raise ValueError('a tool pack must declare at least one tool')
        for index, tool in enumerate(payload.get('tools') or (), 1):
            _validate_tool(tool, index)
    if kind == 'mcp-server':
        _validate_mcp(payload)
    if kind == 'provider-pack':
        if not payload.get('providers'):
            raise ValueError('a provider pack must declare at least one provider')
        for index, provider in enumerate(payload.get('providers') or (), 1):
            _validate_provider(provider, index)
    if kind == 'code':
        _validate_code(payload)
    return Manifest(
        id=plugin_id,
        name=name,
        version=version,
        kind=kind,
        api=api,
        permissions=permissions,
        skills=tuple(payload.get('skills') or ()),
        providers=tuple(payload.get('providers') or ()),
        tools=tuple(payload.get('tools') or ()),
        ui=tuple(payload.get('ui') or ()),
        entry=str(payload.get('entry') or ''),
        description=str(payload.get('description') or ''),
        raw=dict(payload),
    )
