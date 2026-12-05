"""The two cloud catalogues: model ids, context, capability split and price facts.

These are the providers' own published facts (DeepSeek Models & Pricing / Change Log and
``GET /inference/go/v1/models``). A stale picker entry is a user choosing a model that cannot run,
so the facts are pinned here instead of being read from a live endpoint in a fast test.
"""

from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.unit


class FakeResponse:
    status_code = 200
    text = ''

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_deepseek_catalogue_matches_the_published_models():
    from ai.providers.deepseek import DEEPSEEK_CAPABILITIES, SPEC, V4_PRO_CAPABILITIES

    assert [model.id for model in SPEC.models] == ['deepseek-flash', 'deepseek-v4-pro']
    assert [model.label for model in SPEC.models] == ['DeepSeek V4.1 Flash 1017', 'DeepSeek V4 Pro']
    assert all(model.max_context == 1_000_000 for model in SPEC.models)
    assert SPEC.base_url == 'https://api.deepseek.com/chat/completions'
    assert SPEC.models_url == 'https://api.deepseek.com/models'
    # The web tools, files, safety, titles and vision are the 2026-11-13 Flash release; Pro is text.
    assert {
        'web_search',
        'read_url',
        'files',
        'safety',
        'title',
        'vision',
    } == DEEPSEEK_CAPABILITIES - V4_PRO_CAPABILITIES


def test_deepseek_prices_are_usd_with_half_price_off_peak():
    from ai.providers.deepseek import PRICES, cost_of, is_peak

    assert set(PRICES) == {'deepseek-flash', 'deepseek-v4-pro'}
    for tiers in PRICES.values():
        assert all(off == peak / 2 for off, peak in zip(tiers['off_peak'], tiers['peak'], strict=True))
    assert PRICES['deepseek-flash']['off_peak'] == (0.003, 0.15, 0.6)
    assert PRICES['deepseek-v4-pro']['off_peak'] == (0.022, 0.66, 1.98)
    assert cost_of('deepseek-flash', 1_000_000, 0, 1_000_000, peak=False) == {
        'currency': 'USD',
        'amount': 0.003,
        'tier': 'off_peak',
    }
    assert cost_of('deepseek-flash', 0, 1_000_000, 0, peak=True) == {'currency': 'USD', 'amount': 1.2, 'tier': 'peak'}
    # Peak is 01:00-04:00 and 06:00-10:00 UTC, Mon-Fri; a holiday or a weekend is off-peak.
    monday = datetime(2026, 11, 30, 2, 0, tzinfo=UTC)
    assert is_peak(monday) is True
    assert is_peak(monday, holiday=True) is False
    assert is_peak(datetime(2026, 11, 28, 2, 0, tzinfo=UTC)) is False
    assert is_peak(datetime(2026, 11, 30, 12, 0, tzinfo=UTC)) is False


def test_balance_keeps_the_currency_the_account_reports(monkeypatch):
    from ai.providers import deepseek

    monkeypatch.setattr(
        deepseek.requests,
        'get',
        lambda *_a, **_k: FakeResponse(
            {'is_available': True, 'balance_infos': [{'currency': 'CNY', 'total_balance': '10.00'}]}
        ),
    )
    result = deepseek.DeepSeekProvider().balance('key')
    assert result['currency'] == 'CNY'
    assert result['balances'][0]['currency'] == 'CNY'


def test_go_catalogue_is_the_chat_completions_subset():
    from ai.providers.opencode_go import SPEC, OpenCodeGoProvider

    by_id = {model.id: model for model in SPEC.models}
    assert {'deepseek-v4.1-flash', 'deepseek-v4-pro', 'glm-5.3', 'kimi-k3', 'hy4-flash'} <= set(by_id)
    # Responses-only and Messages-only models cannot be called through this transport.
    assert 'gpt-6-luna' not in by_id
    assert 'qwen3.8-flash' not in by_id
    assert by_id['deepseek-v4.1-flash'].max_context == 1_000_000
    assert by_id['kimi-k3'].max_context == 1_048_576
    assert 'vision' not in by_id['deepseek-v4.1-flash'].capabilities
    assert 'vision' not in by_id['deepseek-v4-pro'].capabilities
    assert SPEC.base_url == 'https://opencode.ai/inference/go/openai/v1/chat/completions'
    assert SPEC.models_url == 'https://opencode.ai/inference/go/v1/models'
    assert OpenCodeGoProvider._accept_model({'api': {'chat-completions': {}}}) is True
    assert OpenCodeGoProvider._accept_model({'api': {'messages': {}}}) is False


def test_zen_catalogue_is_the_chat_completions_free_tier():
    """Zen is the Console catalogue: the `-free` ids live only here, not on the Go endpoint."""
    from ai.providers.opencode_zen import SPEC, OpenCodeZenProvider

    assert SPEC.public_models is True
    assert SPEC.base_url == 'https://opencode.ai/inference/openai/v1/chat/completions'
    assert SPEC.models_url == 'https://opencode.ai/zen/v1/models'
    assert any(model.id.endswith('-free') for model in SPEC.models)
    assert OpenCodeZenProvider._accept_model({'api': {'chat-completions': {}}}) is True
    assert OpenCodeZenProvider._accept_model({'api': {'responses': {}}}) is False

    from ai.providers import registry

    assert registry.ORDER.index('opencode_zen') > registry.ORDER.index('opencode_go')
    assert 'opencode_zen' in registry.PROVIDERS


def test_go_refresh_carries_the_gateways_own_model_facts():
    """The list endpoint states tools/reasoning/modalities/context; the picker and the gate read it."""
    from ai.providers.opencode_go import SPEC, OpenCodeGoProvider

    assert SPEC.public_models is True
    entry = OpenCodeGoProvider._model_entry(
        {
            'id': 'glm-5.4',
            'name': 'GLM-5.4',
            'capabilities': {'tools': {'supported': True}, 'reasoning': {'supported': True}},
            'modalities': {'input': ['text', 'image/png'], 'output': ['text']},
            'limit': {'context': 1_000_000},
        }
    )
    assert entry['max_context'] == 1_000_000
    assert set(entry['capabilities']) == {'tools', 'ask_user', 'thinking', 'vision', 'inline_images'}
    text_only = OpenCodeGoProvider._model_entry({'id': 'hy3', 'capabilities': {'tools': {'supported': True}}})
    assert 'vision' not in text_only['capabilities']


def test_a_provider_adopts_what_its_gateway_publishes():
    from ai.providers.opencode_go import OpenCodeGoProvider

    provider = OpenCodeGoProvider()
    original = provider.spec
    try:
        provider.adopt_models(
            [{'id': 'fresh-free', 'label': 'Fresh Free', 'max_context': 1000, 'capabilities': ['tools', 'thinking']}]
        )
        assert [model.id for model in provider.spec.models] == ['fresh-free']
        assert provider.spec.supports('tools', 'fresh-free') is True
        assert provider.spec.supports('vision', 'fresh-free') is False
        provider.adopt_models([])
        assert [model.id for model in provider.spec.models] == ['fresh-free'], 'an empty answer erases nothing'
    finally:
        provider.spec = original


def test_go_requests_always_carry_a_session_header():
    """Go refuses a chat request without ``x-opencode-session``; a conversation names it, and a
    one-shot analyzer has no conversation, so the transport keeps one stable id per process."""
    from ai.providers.opencode_go import OpenCodeGoProvider

    provider = OpenCodeGoProvider()
    headers = provider._headers({'api_key': 'k', 'session_id': 'conv_1'})
    assert headers['x-opencode-session'] == 'conv_1'
    assert headers['User-Agent'] == 'CaiXiHui-AI/1.0'
    fallback = provider._headers({'api_key': 'k'})
    assert fallback['x-opencode-session'] == provider._session
    assert fallback['x-opencode-session']


def test_openrouter_static_list_is_every_currently_free_model():
    from ai.providers.openrouter import OR_CAPABILITIES, OR_PLAIN_CAPABILITIES, OR_VISION_CAPABILITIES, SPEC

    ids = [model.id for model in SPEC.models]
    assert {
        'baidu/ernie-5.5-flash-preview:free',
        'liquid/lfm-3-1.7b:free',
        'particle-ai/particle-1:free',
        'recursive/flint-v1.0:free',
        'nvidia/nemotron-3.5-super-vl:free',
        'nvidia/nemotron-3.5-lightning:free',
        'nvidia/nemotron-3-ultra-550b-a55b:free',
        'nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free',
        'google/gemma-4-26b-a4b-it:free',
        'google/gemma-4-31b-it:free',
        'google/lyria-3-pro-preview',
        'google/lyria-3-clip-preview',
        'openrouter/free',
    } == set(ids)
    by_id = {model.id: model for model in SPEC.models}
    assert by_id['openrouter/free'].max_context == 200_000
    assert by_id['particle-ai/particle-1:free'].max_context == 1_048_576
    assert by_id['particle-ai/particle-1:free'].capabilities == OR_VISION_CAPABILITIES
    assert by_id['liquid/lfm-3-1.7b:free'].capabilities == OR_CAPABILITIES
    # The Lyria previews are free but are not chat models: no tools and no thinking.
    assert by_id['google/lyria-3-pro-preview'].capabilities == OR_PLAIN_CAPABILITIES


def test_openrouter_refresh_keeps_only_free_models(monkeypatch):
    from ai.providers import openrouter

    monkeypatch.setattr(
        openrouter.requests,
        'get',
        lambda *_a, **_k: FakeResponse(
            {
                'data': [
                    {
                        'id': 'liquid/lfm-3-1.7b:free',
                        'name': 'LFM3 free',
                        'pricing': {'prompt': '0', 'completion': '0'},
                    },
                    {
                        'id': 'openai/gpt-6.2-sol',
                        'name': 'Paid',
                        'pricing': {'prompt': '0.000002', 'completion': '0.00001'},
                    },
                ]
            }
        ),
    )
    provider = openrouter.OpenRouterProvider()
    assert [row['id'] for row in provider.list_models('key')] == ['liquid/lfm-3-1.7b:free']
    assert provider._accept_model({'pricing': {'prompt': '0', 'completion': '0'}}) is True
    assert provider._accept_model({'pricing': {'prompt': '0', 'completion': '1'}}) is False


def test_go_refresh_keeps_only_models_this_transport_can_call(monkeypatch):
    from ai.providers import openai_compat, opencode_go

    monkeypatch.setattr(
        openai_compat.requests,
        'get',
        lambda *_a, **_k: FakeResponse(
            {
                'data': [
                    {'id': 'glm-5.3', 'name': 'GLM-5.3', 'api': {'chat-completions': {}}},
                    {'id': 'gpt-6-luna', 'name': 'GPT-6 Luna', 'api': {'responses': {}}},
                ]
            }
        ),
    )
    rows = opencode_go.OpenCodeGoProvider().list_models('key')
    assert [row['id'] for row in rows] == ['glm-5.3']
