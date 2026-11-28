"""OpenAI chat-completions transport, shared by OpenCode Go and OpenRouter.

Both services speak the same wire protocol; the differences are the endpoint, the identity
headers and what the model can do, and those are declared by the provider spec rather than
branched on here. This module only translates the canonical message list into ``messages`` /
``tool_calls`` and the stream back into our event names.
"""

import json

import requests

from ai.errors import AIProviderError
from ai.providers.base import Provider, data_frames, event, http_error, open_stream
from ai.types import ProviderSpec

#: ``reasoning_effort`` values an OpenAI-compatible endpoint accepts; ``max`` is DeepSeek's own
#: word, so it degrades to the strongest value these endpoints document instead of a 400.
EFFORTS = {'low': 'low', 'medium': 'medium', 'high': 'high', 'max': 'high', 'minimal': 'low'}


def _assistant_message(message: dict) -> dict:
    blocks = message.get('blocks') or []
    text = ''.join(str(block.get('text') or '') for block in blocks if block.get('type') == 'text')
    thinking = ''.join(str(block.get('thinking') or '') for block in blocks if block.get('type') == 'thinking')
    calls = [
        {
            'id': block.get('id'),
            'type': 'function',
            'function': {
                'name': block.get('name'),
                'arguments': json.dumps(block.get('input') or {}, ensure_ascii=False),
            },
        }
        for block in blocks
        if block.get('type') == 'tool_use'
    ]
    payload = {'role': 'assistant', 'content': text}
    if calls:
        payload['tool_calls'] = calls
    if thinking:
        # DeepSeek's OpenAI-compatible route accepts reasoning_content on replay; a provider
        # that does not simply ignores an unknown assistant field.
        payload['reasoning_content'] = thinking
    return payload


def _user_content(message: dict):
    """Text, plus any image the user attached, as OpenAI ``image_url`` content parts.

    This transport has no Files API, but it may still declare ``vision``. The agent hands an image
    row its local copy's path; without this branch the capability was a promise the wire did not
    keep (the attachment was silently dropped from the request).
    """
    text = str(message.get('content') or '')
    attachments = (message.get('meta') or {}).get('attachments') or ()
    images = [row for row in attachments if str(row.get('kind') or '') == 'image']
    if not images:
        return text
    from ai import file_text

    parts = []
    for row in images:
        mime, encoded = file_text.image_payload(row)
        parts.append({'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{encoded}'}})
    if text:
        parts.append({'type': 'text', 'text': text})
    return parts


def to_messages(system: str, messages: list) -> list:
    out = []
    if system:
        out.append({'role': 'system', 'content': system})
    for message in messages:
        role = str(message.get('role') or '')
        if role == 'assistant':
            out.append(_assistant_message(message))
        elif role == 'tool':
            out.append(
                {
                    'role': 'tool',
                    'tool_call_id': message.get('tool_call_id') or '',
                    'content': str(message.get('content') or ''),
                }
            )
        else:
            out.append({'role': 'user', 'content': _user_content(message)})
    return out


def to_tools(tools: list) -> list:
    return [
        {
            'type': 'function',
            'function': {
                'name': tool['name'],
                'description': tool.get('description') or '',
                'parameters': tool.get('input_schema') or {'type': 'object', 'properties': {}},
            },
        }
        for tool in tools or ()
    ]


class OpenAICompatibleProvider(Provider):
    """One OpenAI-compatible endpoint; ``spec`` decides identity and capabilities."""

    spec: ProviderSpec

    def __init__(self, spec: ProviderSpec, extra_headers: dict | None = None, user_agent: str = ''):
        self.spec = spec
        self.extra_headers = extra_headers or {}
        self.user_agent = user_agent

    def _headers(self, request: dict) -> dict:
        headers = {'Content-Type': 'application/json'}
        if self.user_agent:
            headers['User-Agent'] = self.user_agent
        if request.get('api_key'):
            headers['Authorization'] = f'Bearer {request["api_key"]}'
        headers.update(self.extra_headers)
        session = str(request.get('session_id') or '')
        if session and 'x-opencode-session' not in headers:
            headers['x-opencode-session'] = session
        return headers

    def _payload(self, request: dict) -> dict:
        payload = {
            'model': request.get('model') or (self.spec.models[0].id if self.spec.models else ''),
            'messages': to_messages(request.get('system') or '', request.get('messages') or []),
            'stream': True,
            'stream_options': {'include_usage': True},
        }
        tools = to_tools(request.get('tools') or [])
        if tools:
            payload['tools'] = tools
            payload['tool_choice'] = 'auto'
        if request.get('max_tokens'):
            payload['max_tokens'] = int(request['max_tokens'])
        if request.get('thinking') and self.spec.supports('thinking', payload['model']):
            wanted = str(request.get('reasoning_effort') or 'high').lower()
            payload['reasoning_effort'] = EFFORTS.get(wanted, 'high')
        # The same number the agent reads from settings; an endpoint that does not want it ignores a
        # standard field, and this transport declares no capability that depends on it.
        if request.get('temperature') is not None:
            payload['temperature'] = max(0.0, min(2.0, float(request['temperature'])))
        if request.get('web_search') and self.spec.supports('web_search', payload['model']):
            # OpenRouter and Go do not offer DeepSeek's server tool; the capability check above
            # means this branch is only reachable by a provider that explicitly declares it.
            payload['web_search_options'] = {}
        return payload

    def stream(self, request: dict):
        payload = self._payload(request)
        response = open_stream(
            self.spec.base_url,
            self._headers(request),
            payload,
            int(request.get('timeout') or 180),
            request.get('cancel_event'),
        )
        tool_calls: dict[int, dict] = {}
        finish_reason = ''
        try:
            for name, frame in data_frames(response, request.get('cancel_event')):
                if name == 'error':
                    error = frame.get('error') if isinstance(frame, dict) else None
                    raise AIProviderError(
                        'ai.server',
                        kind='network',
                        detail=str(error or frame)[:300],
                    )
                if isinstance(frame, dict) and frame.get('error'):
                    raise AIProviderError('ai.server', kind='network', detail=str(frame['error'])[:300])
                usage = frame.get('usage') if isinstance(frame, dict) else None
                if usage:
                    yield event('usage', usage=usage)
                for choice in (frame.get('choices') or []) if isinstance(frame, dict) else ():
                    delta = choice.get('delta') or {}
                    reasoning = delta.get('reasoning_content')
                    if isinstance(reasoning, dict):
                        reasoning = reasoning.get('content') or reasoning.get('text') or ''
                    if reasoning:
                        yield event('thinking_delta', text=str(reasoning))
                    content = delta.get('content')
                    if content:
                        yield event('text_delta', text=str(content))
                    for call in delta.get('tool_calls') or ():
                        index = int(call.get('index') or 0)
                        slot = tool_calls.setdefault(index, {'id': '', 'name': '', 'arguments': ''})
                        if call.get('id'):
                            slot['id'] = str(call['id'])
                        function = call.get('function') or {}
                        if function.get('name'):
                            slot['name'] += str(function['name'])
                        if function.get('arguments'):
                            slot['arguments'] += str(function['arguments'])
                    if choice.get('finish_reason'):
                        finish_reason = str(choice['finish_reason'])
            for slot in (tool_calls[index] for index in sorted(tool_calls)):
                if not slot['name']:
                    continue
                try:
                    arguments = json.loads(slot['arguments'] or '{}')
                except ValueError:
                    arguments = None
                # A half-written argument object means the stream was cut (or the model emitted
                # broken JSON). Either way it cannot be executed; see `deepseek.stream`.
                usable = isinstance(arguments, dict)
                yield event(
                    'tool_call',
                    id=slot['id'] or '',
                    name=slot['name'],
                    arguments=arguments if usable else {},
                    raw_arguments=slot['arguments'],
                    parse_error=not usable,
                )
            yield event('done', stop_reason=finish_reason or 'end_turn')
        finally:
            response.close()

    @staticmethod
    def _accept_model(_row: dict) -> bool:
        """A gateway-specific filter on the live catalogue; the default accepts every model."""
        return True

    def list_models(self, api_key: str = '', host: str = '') -> list:
        if not self.spec.models_url:
            return super().list_models(api_key, host)
        try:
            response = requests.get(
                self.spec.models_url,
                headers={'Authorization': f'Bearer {api_key}'} if api_key else {},
                timeout=20,
            )
            if response.status_code != 200:
                raise http_error(response.status_code, response.text[:200])
            payload = response.json()
        except (requests.RequestException, ValueError, AIProviderError):
            return super().list_models(api_key, host)
        rows = payload.get('data') if isinstance(payload, dict) else payload
        models = []
        for row in rows or ():
            if isinstance(row, dict) and row.get('id') and self._accept_model(row):
                models.append({'id': str(row['id']), 'label': str(row.get('name') or row['id'])})
        return models or super().list_models(api_key, host)
