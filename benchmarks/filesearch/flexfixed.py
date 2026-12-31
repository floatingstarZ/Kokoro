"""Multi-window fixed comparator. Give wide, readable archives to the Reader before paying a model to filter."""
import g2
from gate_sources import MODES,SOURCES as BASE,PATHS as ACTIONS,resolve,present
SOURCES=(*BASE,'gate_sources.py')
PATHS={'F8':ACTIONS['F8'],'W2':ACTIONS['W2'],'GF2':(g2,'fixed')}
CONTROL='F8'
BASES=('F8','W2','GF2','P8')

def choose(features):
    if features['interleaved']:return 'F8'
    if features['archive']+26*features['records']<=47000:return 'GF2'
    return 'W2'

def select_view(row,mode,live):
    return resolve(row,mode,live,PATHS,choose)

def answer(row,info):
    return present(row,info,PATHS)

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
