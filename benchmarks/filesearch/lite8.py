"""One short query rewrite instead of the long OPEN on interleaved archives."""
import gate8
from gate_sources import MODES,PATHS as ACTIONS,resolve,present
SOURCES=(*gate8.SOURCES,'gate8.py')
PATHS={k:ACTIONS[k] for k in ('AM8','F8','Q8')}
CONTROL='F8'
BASES=('F8','W2','Q8','P8','AM8')

def choose(features):
    if features['interleaved']:
        return 'Q8'
    return gate8.choose(features)

def select_view(row,mode,live):
    return resolve(row,mode,live,PATHS,choose)

def answer(row,info):
    return present(row,info,PATHS)

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
