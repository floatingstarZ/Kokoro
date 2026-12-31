"""One-query view of an authorized snapshot. Literal re-use needs the exact prior context."""
from dataclasses import dataclass
from secrets import token_hex

from directio import checked
from evidence import compact
from ledger2 import digest
from retrieve import connect,table,search,nt


@dataclass(frozen=True)
class Packet:
    view: str
    order: tuple
    focus: tuple
    texts: tuple
    headers: tuple
    text: str

    @property
    def signature(self):
        return digest([self.view,self.order,self.focus,self.text])


def render(view,rows,order,focus=()):
    """Keep the boundaries given by the trusted address index. Never parse user-supplied row tags."""
    order = tuple(order)
    focus = tuple(sorted(set(focus).intersection(order)))
    if any(type(i)!=int or i not in rows for i in order) or len(set(order))!=len(order):
        raise ValueError('invalid addresses')
    parts = []
    headers = []
    prior = None
    for i in order:
        r = rows[i]
        label = (r['f'],r['dt'])
        title = ('[S%05d %s]'%label).replace(' ]',']')+'\n' if label!=prior else ''
        headers.append(title+('*' if i in focus else ''))
        actor = {'user':'U','assistant':'A','document':''}.get(r['role'],r['who'])
        parts.append('@%d %s | %s'%(i,actor,r['body'].strip()))
        prior = label
    value = compact(rows,order,focus)
    assert value=='\n'.join(a+b for a,b in zip(headers,parts)).strip()
    return Packet(view,order,focus,tuple(parts),tuple(headers),value)


def plain(after):
    return dict(view=after.view,final=after.signature,order=list(after.order),focus=list(after.focus),text=after.text)


def delta(before,after):
    if before.view!=after.view:
        raise ValueError('snapshot changed')
    cache = dict(zip(before.order,before.texts))
    parts = []
    last = ''
    for j,(i,prefix,body) in enumerate(zip(after.order,after.headers,after.texts)):
        last += ('\n' if j else '')+prefix
        if cache.get(i)==body:
            if last:
                parts.append(last)
            parts.append(i)
            last = ''
        else:
            last += body
    if last:
        parts.append(last)
    return {k:v for k,v in plain(after).items() if k!='text'} | dict(base=before.signature,parts=parts)


def restore(before,wire):
    if wire['view']!=before.view:
        raise ValueError('different snapshot')
    common = {'view','final','order','focus'}
    if set(wire)==common|{'text'}:
        result = wire['text']
    elif set(wire)==common|{'base','parts'} and wire['base']==before.signature:
        records = dict(zip(before.order,before.texts))
        text = []
        for item in wire['parts']:
            if type(item)==int and item in records:
                text.append(records[item])
            elif type(item)==str:
                text.append(item)
            else:
                raise ValueError('reference not in working set')
        result = ''.join(text).strip()
    else:
        raise ValueError('incompatible base or payload')
    if digest([before.view,wire['order'],wire['focus'],result])!=wire['final']:
        raise ValueError('could not reconstruct exact packet')
    return result


class ArchiveSession:
    """Caller selects the archive. An agent may only request text or expand a returned address."""
    def __init__(self,source,*,limit=4,tokens=8192):
        if type(limit)!=int or not 0<limit<=32 or type(tokens)!=int or not 0<tokens<=65536:
            raise ValueError('invalid budget')
        self._row = {k:source[k] for k in ('bank','view','prefix','n')}
        self._db,self._meta = connect(self._row)
        try:
            self._rows = table(self._db)
            self._view = digest([self._row,self._meta['db'],self._meta['table']])
            self._session = token_hex(12)
            self._open = {}
            self._remaining,self._budget = limit,tokens
            self.history = []
        except Exception:
            self._db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()

    def close(self):
        if self._db is not None:
            self._db.close()
            self._db = None
            self._rows = {}
            self._open.clear()

    def _admit(self):
        if self._db is None:
            raise RuntimeError('closed')
        if self._remaining<1 or self._budget<1:
            raise RuntimeError('budget exhausted')
        self._remaining-=1

    def _send(self,action,ids):
        checked_rows,proof = checked(self._row,self._meta,self._rows,ids)
        visible = []
        for i in ids:
            if nt(compact(checked_rows,[*visible,i],()))<=self._budget:
                visible.append(i)
        item = render(self._view,checked_rows,visible)
        self._budget -= nt(item.text)
        refs = {i:self._session+'@'+str(i) for i in visible}
        self._open.update({v:k for k,v in refs.items()})
        self.history.append(dict(action=action,signature=item.signature,files=digest(proof),
                                 count=len(visible),tokens=nt(item.text)))
        return dict(text=item.text,addresses=refs,remaining_tokens=self._budget,
                    remaining_actions=self._remaining,omitted=len(ids)-len(visible))

    def dispatch(self,request):
        self._admit()
        if type(request)!=dict:
            raise ValueError('invalid action')
        if request=={'operation':'stop'}:
            self.close()
            return dict(stopped=True)
        if request.get('operation')=='search' and set(request)=={'operation','text','limit'}:
            q,n = request['text'],request['limit']
            if type(q)!=str or not 0<len(q.strip())<=500 or q.strip().startswith('@'):
                raise ValueError('text query required')
            if type(n)!=int or not 1<=n<=32:
                raise ValueError('invalid result count')
            ids,_ = search(self._db,q,'both',[],limit=n)
            return self._send('search',ids)
        if request.get('operation')=='open' and set(request)=={'operation','address','radius'}:
            key = request['address']
            if type(key)!=str or key not in self._open:
                raise ValueError('address was not supplied in this session')
            d = request['radius']
            if type(d)!=int or not 0<=d<=12:
                raise ValueError('invalid read radius')
            i = self._open[key]
            nearby = [j for j in range(i-d,i+d+1) if j in self._rows and self._rows[j]['f']==self._rows[i]['f']]
            targets = [i]+sorted((j for j in nearby if j!=i),key=lambda v:(abs(v-i),v))
            return self._send('open',targets)
        raise ValueError('unsupported action')
