"""Fetch only the immutable BGE tokenizer assets; no weights, credentials or remote code."""
from pathlib import Path
import argparse,hashlib,json,urllib.request,ssl
import certifi
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=root/'.local/tokenizers/bge-m3');args=p.parse_args()
m=json.loads((root/'backend/config/embedding-tokenizer.json').read_text());args.output.mkdir(parents=True,exist_ok=True)
for name,digest in m['files'].items():
 if name not in ('tokenizer.json','tokenizer_config.json'):raise ValueError('unexpected tokenizer asset')
 with urllib.request.urlopen(f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{name}",context=ssl.create_default_context(cafile=certifi.where()),timeout=90) as r:data=r.read()
 if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('tokenizer digest mismatch')
 (args.output/name).write_bytes(data)
(args.output/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
print('Pinned BGE tokenizer verified:',args.output)
