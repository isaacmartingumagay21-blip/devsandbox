"""Explicit build/admin step. Requests never perform model downloads."""
import argparse
import json
from pathlib import Path
import shutil
import hashlib
from fastembed import TextEmbedding
from huggingface_hub import snapshot_download

REVISION='46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59'
WEIGHT_SHA256='1294ea4b6331115a353d81f96b85e8c8d7fdcc284453d5b2fab5b016230aad38'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    output=Path(args.output).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    cache=output.parent/'download-cache'
    directory=Path(snapshot_download(repo_id='Qdrant/bge-small-zh-v1.5',revision=REVISION,
        cache_dir=str(cache),allow_patterns=['model_optimized.onnx','config.json','tokenizer.json',
                                           'special_tokens_map.json','tokenizer_config.json']))
    if hashlib.sha256((directory/'model_optimized.onnx').read_bytes()).hexdigest()!=WEIGHT_SHA256:
        raise RuntimeError('Model checksum mismatch')
    if output.exists() and any(output.iterdir()):
        raise RuntimeError('Output already contains files; choose a fresh directory')
    shutil.copytree(directory,output,dirs_exist_ok=True)
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file()}
    (output/'model_manifest.json').write_text(json.dumps({'model':'BAAI/bge-small-zh-v1.5','revision':REVISION,'files':manifest},indent=2),encoding='utf8')
    check=TextEmbedding(model_name='BAAI/bge-small-zh-v1.5',specific_model_path=str(output),local_files_only=True,threads=1)
    vector=next(check.query_embed(['验证本地向量模型可以离线加载']))
    print(json.dumps({'model_dir':str(output),'dimensions':len(vector),'offline_load_verified':True}))

if __name__=='__main__':main()

