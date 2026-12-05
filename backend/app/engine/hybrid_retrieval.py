"""Local BM25 + dense-vector recall with RRF and relevance reranking.

No inference requests leave the process. Models are provisioned explicitly;
requests never download models. Every index is built from currently visible,
eligible sources, so revocations/edits change its fingerprint immediately.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading

from app.database import db_session
from app.engine.memory_evidence import build_memory_corpus

MODEL = 'BAAI/bge-small-zh-v1.5'
_lock = threading.RLock()
_indexes = {}
_pending = {}
_workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix='retrieval-index')
STOP = {'the','what','how','why','is','a','an','to','and','in','of','for','with',
        '什么','怎么','如何','为什么','是否','哪些','相关','规范','要求','当前'}

def tokens(text):
    out = re.findall(r'[a-z0-9_]+(?:[./:-][a-z0-9_]+)*', text.lower())
    for run in re.findall(r'[\u4e00-\u9fff]+', text):
        out.extend(run[i:i+2] for i in range(len(run)-1))
    return [t for t in out if t not in STOP and len(t)>1]

def rrf(rankings, k=60):
    scores = {}
    for ranking in rankings:
        for rank, key in enumerate(dict.fromkeys(ranking), 1):
            scores[key] = scores.get(key, 0.) + 1/(k+rank)
    return sorted(scores, key=lambda key: (-scores[key], key))

@lru_cache(maxsize=1)
def encoder():
    # Only an explicitly provisioned directory enables semantic inference.
    directory = os.getenv('RETRIEVAL_MODEL_DIR','').strip()
    if not directory or not Path(directory).is_dir():
        raise RuntimeError('model_not_provisioned')
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=MODEL, specific_model_path=directory,
                         local_files_only=True, threads=1)

def _chunks(doc):
    header = doc['title']+' '+doc['code']+' '+str(doc['record'].get('code_symbol',''))
    # Code stays in BM25 for exact matching. Embed explanations rather than
    # letting long Python/SQL snippets dominate a natural-language question.
    body = doc['body']
    if doc['kind'] in ('decision','case'):
        r=doc['record']
        body='\n'.join(str(r.get(k,'')) for k in ('topic','deprecated_pattern_desc','why_abandoned','preconditions_json'))
    return [header+'\n'+body[i:i+640] for i in range(0,max(1,len(body)),520)]

def _eligible(role, route):
    history = route == 'episodic_history'
    result=[]
    for doc in build_memory_corpus(role):
        if doc['kind']=='relation':
            continue  # Existing graph traversal handles connected evidence.
        if not history and doc['status'] not in ('active','published','teaching'):
            continue
        result.append(doc)
    return result

def _build_dense(docs, index, key):
    ready = dict(index)
    try:
        import numpy as np
        model=encoder()
        texts=[];owners=[]
        for i,doc in enumerate(docs):
            for chunk in _chunks(doc):texts.append(chunk);owners.append(i)
        hashes=[hashlib.sha256((MODEL+'\n'+text).encode()).hexdigest() for text in texts]
        with db_session() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS retrieval_vectors (hash TEXT PRIMARY KEY, vector BLOB NOT NULL)')
            cached={r[0]:r[1] for r in conn.execute('SELECT hash,vector FROM retrieval_vectors')}
        missing=list(dict.fromkeys(h for h in hashes if h not in cached))
        mapping=dict(zip(hashes,texts))
        if missing:
            values=list(model.passage_embed([mapping[h] for h in missing],batch_size=16))
            fresh={h:np.asarray(v,dtype=np.float32).tobytes() for h,v in zip(missing,values)}
            with db_session() as conn:
                conn.executemany('INSERT OR REPLACE INTO retrieval_vectors VALUES (?,?)',fresh.items())
            cached.update(fresh)
        matrix=np.stack([np.frombuffer(cached[h],dtype=np.float32) for h in hashes]) if hashes else np.empty((0,512))
        matrix=matrix/np.maximum(np.linalg.norm(matrix,axis=1,keepdims=True),1e-9)
        ready.update(vectors=matrix,owners=owners,vector_status='ready')
    except Exception as exc:
        ready['vector_status']='unavailable:'+type(exc).__name__
    finally:
        with _lock:
            _indexes[key]=ready
            _pending.pop(key,None)
    return ready

def _index(docs, use_vectors, wait=False):
    # Hash full current contents including role-filtered source IDs and status.
    signature = hashlib.sha256(json.dumps([(d['source_id'],d['search_text'],d['status']) for d in docs],
                               ensure_ascii=False).encode()).hexdigest()
    key=(signature,use_vectors,os.getenv('RETRIEVAL_MODEL_DIR',''))
    with _lock:
        index=_indexes.get(key)
    if index is None:
        bags=[Counter(tokens(d['search_text'])) for d in docs]
        df=Counter(t for bag in bags for t in bag)
        index={'bags':bags,'df':df,'avglen':sum(map(lambda b:sum(b.values()),bags))/max(1,len(bags)),
               'vectors':None,'owners':[],'vector_status':'disabled'}
        if use_vectors:
            directory=os.getenv('RETRIEVAL_MODEL_DIR','').strip()
            index['vector_status']='warming' if directory and Path(directory).is_dir() else 'unavailable:RuntimeError'
        with _lock:
            if len(_indexes)>=4:_indexes.pop(next(iter(_indexes)))
            _indexes[key]=index
    future=None
    with _lock:
        if index['vector_status']=='warming':
            future=_pending.get(key)
            if future is None and len(_pending)<2:
                future=_workers.submit(_build_dense,docs,index,key)
                _pending[key]=future
    # Only an explicit administrator/startup test may wait. Requests return
    # BM25 while warming; no lock is held across inference or future.result().
    return future.result() if wait and future else index

def warm(role='intern', route='active_norms', wait=False):
    return _index(_eligible(role,route),True,wait=wait)['vector_status']

def search(query, role='intern', route='active_norms', limit=5, lexical_query=None):
    docs=_eligible(role,route)
    enabled=os.getenv('RETRIEVAL_VECTORS','1')=='1'
    index=_index(docs,enabled)
    qt=Counter(tokens(lexical_query or query));n=len(docs);scores={}
    for i,bag in enumerate(index['bags']):
        dl=sum(bag.values());score=0.
        for term in qt:
            tf=bag.get(term,0)
            if tf:
                idf=math.log(1+(n-index['df'][term]+.5)/(index['df'][term]+.5))
                score+=idf*(tf*2.2)/(tf+1.2*(.25+.75*dl/max(index['avglen'],1)))
        if score>0:scores[i]=score
    lexical=sorted(scores,key=lambda i:(-scores[i],docs[i]['source_id']))[:30]
    similarities={}
    vector_status=index['vector_status']
    if vector_status=='ready' and n:
        try:
            import numpy as np
            q=np.asarray(next(encoder().query_embed([query])),dtype=np.float32)
            q=q/max(float(np.linalg.norm(q)),1e-9)
            values=index['vectors']@q
            for owner,value in zip(index['owners'],values):
                similarities[owner]=max(similarities.get(owner,-1.),float(value))
        except Exception as exc:vector_status='unavailable:'+type(exc).__name__
    dense=sorted(similarities,key=lambda i:-similarities[i])[:30]
    fused=rrf([lexical,dense]);maximum=max(scores.values(),default=1.)
    kinds={'active_norms':{'norm','case','decision'},'decision_evolution':{'decision','case'},
           'procedural_sop':{'sop'},'episodic_history':{'norm','episode'},
           'semantic_graph':{'norm','decision','case'}}.get(route,{'norm','case','decision','sop'})
    ranked=[]
    for i in fused:
        lexical_score=scores.get(i,0)/maximum
        cosine=similarities.get(i,0.)
        fit=docs[i]['kind'] in kinds
        # Feature-based reranker, not a cross-encoder or LLM judge.
        fusion=61/(60+fused.index(i)+1)
        identifiers=[docs[i]['code'],str(docs[i]['record'].get('code_symbol',''))]
        exact=any(len(v)>3 and v.lower() in query.lower() for v in identifiers)
        relevance=.72*cosine+.12*lexical_score+.08*fit+.08*fusion+.20*exact
        ranked.append((relevance,i,cosine,lexical_score,fit))
    ranked.sort(key=lambda item:(-item[0],docs[item[1]]['source_id']))
    results=[]
    for relevance,i,cosine,lexical_score,fit in ranked:
        if not fit:continue
        results.append({'doc':docs[i],'score':relevance,'cosine':cosine,
                        'lexical_score':lexical_score,'rrf_rank':fused.index(i)+1,
                        'vector_only':i not in scores})
        if len(results)>=limit:break
    return {'results':results,'vector_status':vector_status,'corpus_size':n,
            'method':'BM25+dense/RRF+feature_rerank' if vector_status=='ready' else 'BM25/feature_rerank',
            'model':MODEL if vector_status=='ready' else None}

def render_item(doc):
    r=doc['record'];kind=doc['kind']
    if kind=='norm':citation=f"[{r['code'].split('@')[0]}@{r['version']}]"
    elif kind=='decision':citation=f"[{r['norm_citation']} · 依据 {r['incident_ref']}]"
    else:citation=f"[{kind.upper()}:{r['id']}]"
    item={'source_id':doc['source_id'],'layer':'混合检索证据','code':doc['code'],
          'version':doc['version'],'status':doc['status'],'title':doc['title'],
          'content':doc['body'],'citation':citation}
    if kind=='decision':item.update(code_symbol=r['code_symbol'],why_abandoned=r['why_abandoned'],replacement_code=r['replacement_code'])
    if r.get('topic','').startswith('teach_'):
        item['layer']='公开资料教学案例（非企业强制规范）'
    return item

