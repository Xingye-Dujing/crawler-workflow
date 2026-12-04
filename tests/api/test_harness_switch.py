"""The switch through the real route: one POST, the new engine answers, the store has the turn.

The model is scripted — this case measures the wiring (flag -> manager -> facade -> service -> graph
-> projector -> HTTP), not a provider. A network model would make the test depend on a daemon and
tell us nothing extra about the seam.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.api, pytest.mark.serial]


class ScriptedChat:
    def __new__(cls, *args, **kwargs):
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration, ChatResult

        class _Chat(BaseChatModel):
            index: int = 0

            @property
            def _llm_type(self) -> str:
                return 'scripted-switch'

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                self.index += 1
                message = AIMessage(content='新引擎回答')
                return ChatResult(generations=[ChatGeneration(message=message)])

            def bind_tools(self, tools, **kwargs):
                return self

        return _Chat()


def test_a_chat_post_is_answered_and_persisted_by_the_new_engine(client, monkeypatch):
    monkeypatch.delenv('CIXI_FLAG_AGENT_HARNESS', raising=False)
    import ai_host.harness.factory as factory

    monkeypatch.setattr(factory, 'build_model', lambda provider, name, key='', **kwargs: ScriptedChat())
    factory.reset()

    response = client.post(
        '/api/ai/ws/chat',
        json={'text': '你好', 'stream': False, 'provider': 'ollama', 'model': 'qwen3.5:4b'},
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert data['ok'] is True
    assert data['text'] == '新引擎回答'
    assert any(event['type'] == 'done' for event in data['events'])

    listing = client.get('/api/ai/ws/conversations').get_json()
    assert listing['ok'] is True
    assert any(row['title'] for row in listing['conversations'])

    # The panel's own read path (`workspace.store`) must see the turn the harness wrote.
    conversation = listing['conversations'][0]
    detail = client.get(f'/api/ai/ws/conversations/{conversation["id"]}').get_json()
    assert [row['role'] for row in detail['messages']] == ['user', 'assistant']
    assert detail['messages'][-1]['blocks'][0]['text'] == '新引擎回答'

    workspace = client.get('/api/ai/ws/workspace').get_json()
    assert workspace['ok'] is True
    assert workspace['workspace']['capability'] == 'workspace_folder'
