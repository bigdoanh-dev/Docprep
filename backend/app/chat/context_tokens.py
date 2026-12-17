"""Exact local model tokenization. No network, downloads or character estimates at runtime."""
import hashlib
import json
from pathlib import Path
from functools import lru_cache

from app.errors import ApiError


class ModelTokenizer:
    def __init__(self, directory, model):
        from tokenizers import Tokenizer
        from jinja2.sandbox import ImmutableSandboxedEnvironment
        path = Path(directory)
        manifest = json.loads((path/'manifest.json').read_text())
        if model not in manifest['models']:
            raise ApiError(503, 'context_tokenizer_model_mismatch', 'Chưa cấu hình tokenizer đúng model.')
        for name, digest in manifest['files'].items():
            if name not in ('tokenizer.json','tokenizer_config.json') or hashlib.sha256((path/name).read_bytes()).hexdigest()!=digest:
                raise ApiError(503, 'context_tokenizer_invalid', 'Tokenizer không khớp phiên bản đã cấu hình.')
        config = json.loads((path/'tokenizer_config.json').read_text())
        self.tokenizer = Tokenizer.from_file(str(path/'tokenizer.json'))
        env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        self.template = env.from_string(config['chat_template'])
        self.model, self.revision = model, manifest['revision']
        self.version = hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()

    def count(self, text):
        return len(self.tokenizer.encode(text, add_special_tokens=False).ids)

    def messages(self, system, user):
        rendered = self.template.render(messages=[{'role':'system','content':system}, {'role':'user','content':user}],
                                        add_generation_prompt=True, tools=None, enable_thinking=False)
        return self.count(rendered)

    def clip(self, text, tokens):
        return self.tokenizer.decode(self.tokenizer.encode(text,add_special_tokens=False).ids[:tokens],
                                     skip_special_tokens=False)


@lru_cache(maxsize=4)
def load(directory, model):
    try:
        return ModelTokenizer(directory, model)
    except ApiError:
        raise
    except (ImportError,OSError,ValueError,KeyError) as exc:
        raise ApiError(503,'context_tokenizer_unavailable','Chưa có tokenizer hợp lệ; không ước lượng token thay thế.') from exc
