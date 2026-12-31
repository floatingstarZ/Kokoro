"""Compare with original AMB/extension reader templates using Flex retrieval unchanged."""
import flex
from reader import prompt
from flex import select_view,MODES
SOURCES=(*flex.SOURCES,'flex.py')

def answer(row,ctx):
    return ctx,*prompt(row,ctx['body'],'standard')

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
