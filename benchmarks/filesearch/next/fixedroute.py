"""Pre-defined ablation if Auto qualifies. Hold the decision rule fixed, disable the one-hop rewrite."""
from routekit import apply
from compiled import RULES
MODES=('fixed',)
def prepare(row,mode,live):
    assert mode=='fixed'
    assert RULES==[(['scarce','!dense'],'Q8')]
    return apply(row,[(c,'F8' if route=='Q8' else route) for c,route in RULES],False)
