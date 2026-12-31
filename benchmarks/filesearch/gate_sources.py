"""Shared eight-thousand-token controllers. Action selection has no access to any run ledger."""
import matched,bounded,onehop,wide2
from direct_choice import resolve,present
from rules import use
SOURCES=tuple(sorted(set((*onehop.SOURCES,'onehop.py','wide2.py','cheap_signals.py','direct_choice.py','rules.py'))))
MODES=('active',)
PATHS={'F8':(bounded,'fixed'),'AM8':(matched,'active'),'Q8':(onehop,'active'),
       'P8':(onehop,'fixed'),'W2':(wide2,'fixed')}
