"""Development-only comparison of long-archive operators on varied documents."""
import s2,s3
from evidence import connect,table,lookup
from longread import route,chunk_map,titles
from reader import prompt
from library import nt
SOURCES=(*s3.SOURCES,'s3.py','longread.py','directio.py')
MODES=('active',)
def prepare(row,mode,live):
    assert row['suite']=='mab'
    db,m=connect(row)
    try:
        action=route(m,row['q']['retrieval'])
        if not action:return s3.prepare(row,mode,live)
        tr=lookup(db,m,row,mode+('+' if live else ''),'specific')
        rows=table(db)
        if action=='ties':
            body=titles(row,rows,m,tr)
            hint="""Give exactly 20 ranked recommendations, one numbered title per line. Infer the seeker's preferences from the new conversation and successful matches in previous dialogues. Balance repeated co-mentions against genre, era and tone. Prioritize widely recommended fitting movies in this archive. Exclude titles already discussed. The first five should be the most plausible next responses."""
        else:
            body=chunk_map(row,rows,m,tr,live)
            hint="""Summarize the actual work, not the illustrative example. Start directly with the content. Follow the events or argument from beginning to end, including names as they occur in the supplied evidence. Do not translate them back to familiar originals. Cover every major phase, its pivotal events or claims, consequences, and the ending. Honor the requested length. Use prose without a preface or comments."""
        assert nt(body)<=47000
        tr.update(cap=47000,operator=action)
        raw,schema=prompt(row,body,'standard')
        return dict(body=body,trace=tr),s2.COMMON+'\n'+raw+'\n'+hint,schema
    finally:db.close()
