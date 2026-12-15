"""Bounded Stage 5 policy. No provider or worker is created here."""
import os
from app.config import settings

def config():return {'enabled':False,'candidates':12,'input_tokens':3072,'output_tokens':1024,'preview_tokens':100,
 'linked_preview_tokens':48,'max_links':8,'max_depth':2,'max_nodes':24,'evidence_tokens':2304,'evidence_count':12,
 'timeout_s':90,'retries':1,'max_batches':2,'min_score':2,**settings().get('aspect_rerank',{})}
def enabled():return os.environ.get('PHASE_ASPECT_RERANK_ENABLED','1' if config()['enabled'] else '0')=='1'
