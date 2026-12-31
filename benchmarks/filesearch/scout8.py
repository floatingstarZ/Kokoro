"""Exploratory reviewer proposal. Only request extra evidence if the top three are assistant examples."""
import lite8
from cheap_signals import inspect
from gate_sources import MODES,present
from role_signal import signature,trigger
from lite8 import PATHS,CONTROL
SOURCES=(*lite8.SOURCES,'lite8.py','role_signal.py')
BASES=(*lite8.BASES,)

def observe(row):
    obs=inspect(row)
    # Normalize to a JSON array before recording and comparing with the saved trace.
    obs['roles']=list(signature(row))
    return obs
def choose(features):
    if trigger(features,tuple(features['roles'])):return 'AM8'
    return lite8.choose(features)
def select_view(row,mode,live):
    assert mode=='active'
    obs=observe(row)
    target=choose(obs)
    pkg,op=PATHS[target]
    ctx=pkg.select_view(row,op,live)
    ctx['trace']['gate']=dict(path=target,features=obs)
    return ctx
def answer(row,info):
    return present(row,info,PATHS)
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
