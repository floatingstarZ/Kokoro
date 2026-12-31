"""Private copies of shared launcher and scoring adapters for replay after the worktree moves on."""
from fsdata import *
import sqlite3,shutil,platform,subprocess,importlib.metadata
from fscall import m,PROFILE
def dependencies():
    # Actual modules after the lock driver imported all inference and scoring adapters.
    paths={}
    for v in list(sys.modules.values()):
        f=getattr(v,'__file__',None)
        if not f:continue
        p=Path(f).resolve()
        if p.suffix=='.py' and not p.is_relative_to(SRC) and any(p.is_relative_to(ROOT/d) for d in ('benchmarks','src/kokoro')):
            paths[str(p.relative_to(ROOT))]=filehash(p)
    for rel in ('benchmarks/expansion/mab/__main__.py','benchmarks/expansion/mab/sources.lock.json',
                'benchmarks/expansion/mini900.lock.json','benchmarks/mini700.lock.json'):
        paths[rel]=filehash(ROOT/rel)
    assert {'benchmarks/mini700_transport.py','benchmarks/hs900_common.py','benchmarks/hs900_extensions.py','src/kokoro/core/experiment.py'}<=paths.keys()
    return dict(external=paths,runtime=environment(),inputs=dict(standby=filehash(CX()/'index-audit.json'),main=filehash(OUT/'panel.json'),protocol=filehash(LOCK)))
def CX():return OUT/'confirmation'
def environment():
    return dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version,arch=platform.machine(),
        packages={x:importlib.metadata.version(x) for x in ('numpy','tiktoken')},
        scorer=subprocess.check_output([shutil.which('python3.13'),'--version'],text=True).strip(),
        cli=m.a.m.CLI,models=[m.READER,m.JUDGE],amb=m.a.upstream.SHA,profile=PROFILE)
def backup(base,rec):
    for rel,v in rec['external'].items():
        dest=base/'external'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists():shutil.copyfile(ROOT/rel,dest)
        assert filehash(dest)==v
def verify(base,rec):
    assert rec['runtime']==environment()
    for rel,v in rec['external'].items():
        assert filehash(base/'external'/rel)==v,rel
        assert filehash(ROOT/rel)==v,'external input changed: '+rel
    assert filehash(CX()/'index-audit.json')==rec['inputs']['standby'] and filehash(OUT/'panel.json')==rec['inputs']['main']
    assert filehash(LOCK)==rec['inputs']['protocol']
