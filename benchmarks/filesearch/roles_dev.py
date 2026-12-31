"""Assess an independent reviewer's assistant-heavy seed rule on known dev labels only."""
from policy_dev import *
from pick import book
from role_signal import trigger
from rules import use

def run():
    src=read(OUT/'analysis'/'roles-dev.json')
    assert src['code']==filehash(SRC/'role_signal.py') and src['digest']==digest(src['rows'])
    feat=book()
    summary={}
    for n in ('A8','AM8','RM8'):
        for intent in (False,True):
            label=n+('_intent' if intent else '_only')
            use_model={}
            for k,d in src['rows'].items():
                assert d['activate']==trigger(feat[k],tuple(d['top']))
                take=d['activate'] or (intent and use(feat[k],'intent'))
                use_model[k]=n if take else 'F8'
            rec=evaluate(label,use_model,'F8')
            print(label,rec['paths'][n],rec['changes'],round(rec['scores']['core']*100,3),round(rec['costs']['inference_totalTokens_mean']))
            summary[label]=rec
    save(OUT/'analysis'/'roles-diagnosis.json',dict(summary=summary,code=filehash(SRC/'roles_dev.py')))
    (W/'roles-dev.csv').write_text(compact(summary,'F8'))

if __name__=='__main__':run()
