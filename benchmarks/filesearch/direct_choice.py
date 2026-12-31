"""Route using only direct observation of an initial program search. One branch executes per question."""
from cheap_signals import inspect
def resolve(row,mode,live,paths,chooser):
    assert mode=='active'
    evidence=inspect(row)
    target=chooser(evidence)
    method,branch=paths[target]
    obj=method.select_view(row,branch,live)
    assert 'gate' not in obj['trace']
    obj['trace']['gate']=dict(path=target,features=evidence)
    return obj
def present(row,obj,paths):
    method,_=paths[obj['trace']['gate']['path']]
    return method.answer(row,obj)
