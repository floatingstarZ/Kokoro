"""Check the two mechanisms in the development walkthrough against saved Reader frames."""
from attribution import frame
from ledger2 import entry, V, read, digest, save
from life_evidence import source
from support import material


def sample():
    decline = read(V/'proof/deferral/Days189-signals.json')['trigger']
    data = {k:entry('Days189',k) for k in ('Index','Ask','W2')}
    claim = next(k for k in data['Index']['rows'] if k.startswith('life__') and k.endswith('_q192')
                 and '4s store' in read(data['Index']['folder']/'evidence'/(k+'.json'))['trace']['routes'][0][0].lower())
    other = 'locomo__conv-43_q86'
    user,idno = claim.split('__')[1].rsplit('_q',1)
    ref = source()[user]['qa'][int(idno)]
    assert '3,500' in ref['answer'] and 'insurance' in ref['answer']
    lo = material('locomo')['conv-43']['qa'][86]
    assert 'John' in lo['question'] and lo['evidence']==['D5:1']
    records, audit = {},{}
    for k,name in ((claim,'payment'),(other,'speaker')):
        assert decline[k]
        prompts = {a:frame(item,k) for a,item in data.items()}
        assert prompts['Index']['template']==prompts['Ask']['template']
        audit[name] = digest(prompts)
        logged = {}
        for arm,stage in data.items():
            evidence = read(stage['folder']/'evidence'/(k+'.json'))
            trace = evidence['trace']
            answer = stage['answers'][k]
            cost = stage['costs'][k]
            score = int(stage['rows'][k]['score'])
            logged[arm] = dict(memory=answer['memory'],score=score,model_search=len(answer['calls']),
                               tokens=cost['reader']['totalTokens']+cost['search'].get('totalTokens',0))
            if k==claim:
                targets = (14750,14751)
                result = [i in trace['ids'] for i in targets]
                assert result==[arm=='Ask']*2 and score==int(arm=='Ask')
                if arm=='Ask':
                    assert 'amount 3500' in evidence['body'] and '1200 yuan' in evidence['body']
                    assert '3,500' in answer['answer'] and '1,200' in answer['answer']
                    assert len(trace['routes'])==7 and len(answer['calls'])==1
                    assert trace['routes'][5][0]=='car maintenance mobile payment transaction'
                    ledger = [[len(route[2]),*[route[2].index(i)+1 if i in route[2] else None for i in targets]]
                              for route in trace['routes']]
                    assert ledger[5]==[235,4,5]
                else:
                    assert not answer['calls']
            else:
                assert 90 in trace['ids'] and '@90 Tim |' in evidence['body']
                assert 'skyped with' in evidence['body'].lower()
                assert score==int(arm!='W2')
                if arm=='W2':
                    assert 'basketball' in answer['answer']
                else:
                    assert 'Tim' in answer['answer'] and 'characters' in answer['answer']
        records[name] = logged
    proof = dict(frames=audit,cases=records,routes=ledger)
    save(V/'proof/rollup/dev-samples.json',proof)
    print('verified two development cases',digest(proof))


if __name__=='__main__':
    sample()
