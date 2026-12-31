"""G2 first pass only. Keep all candidate text for final answering without learned OPEN or fixed truncation."""
from wide import select_view
from g2 import answer
from g2 import SOURCES as BASE
SOURCES=(*BASE,'g2.py','wide.py')
MODES=('fixed','active')
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
