"""Runtime-only program. No score files, folds or labels. Confirmed against the exported development edit list."""
from routekit import apply
MODES=('auto',)
RULES=[(['scarce','!dense'],'Q8')]
def prepare(row,mode,live):
    assert mode=='auto'
    return apply(row,RULES,live)
