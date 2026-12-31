"""Unmodified MAB scores in the pinned RapidFuzz environment."""
import sys,json
from importlib.metadata import version
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab.scoring import grade
from benchmarks.expansion.mab.data import digest
sys.addaudithook(offline)
assert version('rapidfuzz')=='3.14.3'
z=json.load(sys.stdin)
request,_=grade(z['sample'],z['keys'],z['submission'])
receipt=dict(request=digest(request),policy="fs-v1 gpt-6.1-sol high",decisions=z['decisions'])
again,out=grade(z['sample'],z['keys'],z['submission'],receipt)
assert again==request
print(json.dumps(out))
