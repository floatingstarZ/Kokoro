"""Same selected passages as S3, alternative question-conditioned reading instructions."""
import s3,s2
from reader import prompt
from reading import policy
MODES=('active',)
SOURCES=(*s3.SOURCES,'s3.py','reading.py')
def prepare(row,mode,live):
    assert row['suite']=='beam'
    info,_,_=s3.prepare(row,mode,live)
    raw,schema=prompt(row,info['body'],'standard')
    return info,s2.COMMON+raw+'\n'+policy(row['q']['retrieval']),schema
