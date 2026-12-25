"""Model-pinned context counting, including Qwen 3.5's non-thinking template."""
import json
from pathlib import Path
import pytest
from app.chat import context_pack
from app.chat.context_tokens import ModelTokenizer
from app.errors import ApiError


ASSETS = Path(__file__).resolve().parents[2]/'.local/tokenizers/qwen3.5-9b'


def test_rejects_wrong_model_before_counting(tmp_path):
    (tmp_path/'manifest.json').write_text(json.dumps({'models': ['qwen2.5:3b'], 'files': {}}))
    with pytest.raises(ApiError) as error:
        ModelTokenizer(tmp_path, 'qwen3.5:9b-q4_K_M')
    assert error.value.code == 'context_tokenizer_model_mismatch'


@pytest.mark.skipif(not (ASSETS/'manifest.json').exists(), reason='Run setup-context-tokenizer.py --model qwen3.5:9b')
def test_qwen35_uses_verified_assets_and_non_thinking_chat_template(monkeypatch):
    monkeypatch.delenv('CONTEXT_TOKENIZER_PATH', raising=False)
    tok = context_pack.tokenizer('qwen3.5:9b-q4_K_M')
    system, user = 'Bạn là gia sư.', 'Bệnh này là gì?'
    prompt = tok.template.render(messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                                 add_generation_prompt=True, tools=None, enable_thinking=False)
    assert tok.messages(system, user) == tok.count(prompt)
    assert prompt.rstrip().endswith('</think>')
    assert tok.revision == json.loads((ASSETS/'manifest.json').read_text())['revision']
    assert context_pack.tokenizer('qwen3.5:9b').version == tok.version


@pytest.mark.parametrize('model', ['claude-haiku-5-5', 'gemini-3.5-flash-lite', 'gemma-4-26b-a4b-it'])
def test_hosted_models_borrow_qwen35_counts_only_in_dev_or_test(monkeypatch, model):
    asked = []
    monkeypatch.setattr(context_pack.context_tokens, 'load', lambda directory, name: asked.append((Path(directory).name, name)))
    monkeypatch.delenv('CONTEXT_TOKENIZER_PATH', raising=False)
    for env in ('dev', 'test', 'production'):
        monkeypatch.setattr(context_pack, 'app_env', lambda env=env: env)
        context_pack.tokenizer(model)
    # Outside dev/test the exact name is kept, so the pinned manifest rejects it.
    assert asked == [('qwen3.5-9b', 'qwen3.5:9b')] * 2 + [('qwen2.5-3b', model)]
