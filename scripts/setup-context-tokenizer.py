"""Fetch only hash-pinned tokenizer JSON assets, never model weights or remote code."""
import argparse
import hashlib
import json
from pathlib import Path
import ssl
import urllib.request
import certifi

root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output',type=Path,default=root/'.local/tokenizers/qwen2.5-3b')
args=p.parse_args()
manifest=json.loads((root/'backend/config/context-tokenizer.json').read_text())
context=ssl.create_default_context(cafile=certifi.where())
prepared={}
for name,digest in manifest['files'].items():
    if name not in ('tokenizer.json','tokenizer_config.json'):raise ValueError('Unexpected tokenizer asset')
    url=f"https://huggingface.co/{manifest['repository']}/resolve/{manifest['revision']}/{name}"
    with urllib.request.urlopen(url,context=context,timeout=60) as response:data=response.read(32*1024*1024)
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Tokenizer hash mismatch')
    prepared[name]=data
args.output.mkdir(parents=True,exist_ok=True)
for name,data in prepared.items():(args.output/name).write_bytes(data)
(args.output/'manifest.json').write_text(json.dumps(manifest,indent=2))
print('Tokenizer ready:',manifest['repository'],manifest['revision'])
