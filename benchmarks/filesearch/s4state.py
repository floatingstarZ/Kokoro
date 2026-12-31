from stateview import *
from reader import prompt as render
from s2 import COMMON
SOURCES=('evidence.py','s2.py','openfiles.py','stategraph.py','stateview.py')
MODES=('active','nograph')
def prepare(row,mode,live):
    s=row['suite'];assert s=='meme'
    db,m=connect(row)
    try:
        tr=lookup(db,m,row,'active'+('+' if live else ''),'specific')
        rows=table(db)
        body=lens(row,rows,tr,live,enabled=mode=='active')
        job,sc=render(row,body,'standard')
        extra="""Use effective values in the resolved current-fields index when it covers the question. A recorded field is still valid if no actual change has occurred yet. In a condition-met record, extract the promised replacement verbatim. For an upstream change with no replacement, report that the current value is unknown due to the change. Never repeat a removed value. For requests to list everything within a category include adjacent attributes, conventions, membership, tools, implementation standards, and concrete criteria, across all sessions. For a chronology query return the full sequence including former values in order. For exact text reproduce the original complete quote, including newlines and punctuation, as plain text without outer quotation marks."""
        if tr['lens']=='literal':
            extra="""A request for exact words requires the original quoted content, not a summary. Return the whole literal text inside the quote, including newlines and punctuation, without the introductory words or outer quotation marks."""
        return dict(body=body,trace=tr),COMMON+extra+'\n\n'+job,sc
    finally:db.close()
