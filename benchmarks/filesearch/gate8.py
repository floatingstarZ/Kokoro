"""Active opening only for scattered data or a weak lexical match on time/advice questions."""
from gate_sources import MODES,SOURCES as SHARED,PATHS as ACTIONS,use,resolve,present
SOURCES=(*SHARED,'gate_sources.py')
PATHS={k:ACTIONS[k] for k in ('AM8','F8')}
CONTROL='F8'
BASES=('F8','W2','AM8')
RULE='intent'

def choose(features):
    return 'AM8' if use(features,RULE) else 'F8'

def select_view(row,mode,live):
    return resolve(row,mode,live,PATHS,choose)

def answer(row,info):
    return present(row,info,PATHS)

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
