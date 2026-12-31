"""Reuse the best fixed multi-window program. Allow only one short rewrite on large interleaved files."""
import flexfixed
from gate_sources import MODES,PATHS as ACTIONS,resolve,present
SOURCES=(*flexfixed.SOURCES,'flexfixed.py')
PATHS={k:v for k,v in flexfixed.PATHS.items() if k!='F8'}
PATHS['Q8']=ACTIONS['Q8']
CONTROL='F8'
BASES=('F8','W2','Q8','P8')

def choose(features):
    if features['interleaved']:return 'Q8'
    return flexfixed.choose(features)

def select_view(row,mode,live):
    return resolve(row,mode,live,PATHS,choose)

def answer(row,info):
    return present(row,info,PATHS)

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
