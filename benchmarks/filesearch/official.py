"""One frozen search, no additional Reader instruction beyond the native AMB/extension template."""
from reader import prompt
import general
SOURCES=(*general.SOURCES,'general.py')
MODES=('fixed','active')
def select_view(row,mode,live):
    return general.select_view(row,mode,live)
def answer(row,ctx):
    return ctx,*prompt(row,ctx['body'],'standard')
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
