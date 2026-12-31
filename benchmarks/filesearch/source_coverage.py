"""Verify that the local import closure of every inference policy is materialized, even for nested imports."""
import ast,importlib,sys
from functools import cache
from fsdata import *
from engine import code
from grade import read_answers,outputs

@cache
def imports(file):
    names=set()
    root=ast.parse((SRC/file).read_text())
    # Ignore CLI-only analysis code in a library loaded by the inference process.
    root.body=[s for s in root.body if not (isinstance(s,ast.If) and
        ast.unparse(s.test)=="__name__ == '__main__'")]
    for n in ast.walk(root):
        if isinstance(n,ast.Import):
            names.update(i.name.split('.')[0] for i in n.names)
        if isinstance(n,ast.ImportFrom) and n.module:
            names.add(n.module.split('.')[0])
    return {k+'.py' for k in names if (SRC/(k+'.py')).is_file()}

def closure(files):
    found=set()
    stack=list(files)
    while stack:
        file=stack.pop()
        if file in found:continue
        found.add(file)
        if file.endswith('.py'):stack.extend(imports(file))
    return found

def verify(names):
    rows={}
    for name in names:
        if name[0]=='@':
            mod=importlib.import_module(name[1:])
            files=code(mod)
        else:
            d=outputs(name,'dev');_,m=read_answers(d)
            mod=importlib.import_module(m['trial']['style'])
            files=code(mod)
            assert files==m['source'] and all(filehash(d/'code'/k)==v for k,v in files.items())
        missing=closure(['engine.py',mod.__name__+'.py'])-set(files)
        rows[name]=sorted(missing)
    print('Checked',len(names),'missing',{k:v for k,v in rows.items() if v})
    assert not any(rows.values())

if __name__=='__main__':verify(sys.argv[1:])
