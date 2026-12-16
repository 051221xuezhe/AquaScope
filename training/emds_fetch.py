"""Obtain EMDS-7 in an ephemeral Colab directory for auditing only."""
from pathlib import Path
import hashlib
import subprocess
import requests


def digest(path, algorithm):
    h = hashlib.new(algorithm)
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def fetch_emds(temp):
    temp.mkdir(parents=True,exist_ok=True)
    info=requests.get('https://api.figshare.com/v2/articles/16869571',timeout=35)
    info.raise_for_status()
    files=info.json()['files']
    print('Figshare files',[(f['name'],f['size'],f['id']) for f in files][:12],flush=True)
    ann=[f for f in files if any(x in f['name'].lower() for x in ('annotation','label','xml'))]
    paths=[]
    for f in (ann or files):
        target=temp/Path(f['name']).name
        if not target.exists() or target.stat().st_size!=f['size']:
            subprocess.run(['curl','-fsSL','--retry','4','--connect-timeout','35',
                            '--speed-time','90','--speed-limit','500','-C','-','-o',str(target),
                            'https://ndownloader.figshare.com/files/'+str(f['id'])],check=True)
        if target.stat().st_size!=f['size'] or digest(target,'md5')!=f['computed_md5']:
            raise ValueError('Checksum mismatch: '+target.name)
        paths.append(target)
    return paths
