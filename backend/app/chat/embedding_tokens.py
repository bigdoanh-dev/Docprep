"""Pinned BGE tokenizer, independent from the generator's chat tokenizer."""
from pathlib import Path
from functools import lru_cache
import json,hashlib,os
from app.config import BACKEND_DIR
from app.errors import ApiError

class EmbeddingTokenizer:
    def __init__(self,directory,model):
        from tokenizers import Tokenizer
        path=Path(directory);manifest=json.loads((path/'manifest.json').read_text())
        trusted=json.loads((BACKEND_DIR/'config/embedding-tokenizer.json').read_text())
        if manifest!=trusted or model not in trusted['models']:raise ValueError('embedding tokenizer manifest mismatch')
        for name,digest in manifest['files'].items():
            if name not in ('tokenizer.json','tokenizer_config.json') or hashlib.sha256((path/name).read_bytes()).hexdigest()!=digest:raise ValueError('embedding tokenizer hash mismatch')
        self.tokenizer=Tokenizer.from_file(str(path/'tokenizer.json'));self.version=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
        self.dimensions=manifest['dimensions']
    def count(self,text):return len(self.tokenizer.encode(text,add_special_tokens=True).ids)

@lru_cache(maxsize=4)
def load(model):
    try:return EmbeddingTokenizer(os.environ.get('EMBEDDING_TOKENIZER_PATH',str(BACKEND_DIR.parent/'.local/tokenizers/bge-m3')),model)
    except (OSError,ValueError,KeyError,ImportError) as exc:raise ApiError(503,'embedding_tokenizer_unavailable','Chưa có tokenizer embedding đúng model; không ước lượng ký tự.') from exc
