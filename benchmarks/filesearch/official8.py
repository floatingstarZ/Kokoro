"""Hold the exact Lite8 or F8 file trace fixed. Feed its body into unmodified AMB and extension readers."""
import bounded,lite8
from reader import prompt
SOURCES=(*lite8.SOURCES,'lite8.py')
MODES=('active','fixed')

def select_view(row,mode,live):
    if mode=='fixed':
        return bounded.select_view(row,'fixed',live)
    return lite8.select_view(row,mode,live)

def answer(row,ctx):
    return ctx,*prompt(row,ctx['body'],'standard')

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
