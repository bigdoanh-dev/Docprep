"""Fetch only hash-pinned tokenizer JSON assets, never model weights or remote code."""
import argparse
import hashlib
import json
from pathlib import Path
import ssl
import urllib.request
import certifi
import os
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output',type=Path,help='Override the model-specific asset directory')
p.add_argument('--model',default='qwen2.5:3b',help='Exact Ollama generator model name')
p.add_argument('--from-environment',action='store_true',help='Provision the enabled Chat runtime generator, reading backend/.env')
args=p.parse_args()
if args.from_environment:
    values={**dotenv_values(root/'backend/.env'), **os.environ}
    enabled=any(values.get(k)=='1' for k in ('PHASE_CONTEXT_ENABLED','PHASE_ROUTER_ENABLED'))
    if not enabled or values.get('PHASE_MODEL_PROVIDER','disabled') in ('disabled','scripted'):
        print('Context tokenizer: AI or Memory disabled; no download required.')
        raise SystemExit(0)
    # Hosted dev/test generators are counted with Qwen 3.5 (context_pack.tokenizer).
    args.model='qwen3.5:9b' if values.get('PHASE_MODEL_PROVIDER') in ('anthropic','google') else values.get('YHDP_LLM_MODEL','')
manifests=[json.loads(path.read_text()) for path in sorted((root/'backend/config').glob('context-tokenizer*.json'))]
manifest=next((m for m in manifests if args.model in m['models']),None)
if manifest is None:
    raise SystemExit(f'No pinned context tokenizer for {args.model!r}; configure a verified tokenizer before enabling Memory.')
family='qwen3.5-9b' if manifest['repository']=='Qwen/Qwen3.5-9B' else 'qwen2.5-3b'
args.output=args.output or root/'.local/tokenizers'/family
if all((args.output/name).is_file() and hashlib.sha256((args.output/name).read_bytes()).hexdigest()==digest
       for name,digest in manifest['files'].items()) and (args.output/'manifest.json').is_file():
    if json.loads((args.output/'manifest.json').read_text())==manifest:
        print('Tokenizer already verified:',args.model)
        raise SystemExit(0)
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
