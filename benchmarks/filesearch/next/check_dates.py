"""Rerun the unchanged synthetic worker suite with the v1 and v2 date channels."""
from fsdata import *
import sqlite3,importlib.util
import dates,eventdates
D=W/'v2/search/dates'
def compare():
    spec=importlib.util.spec_from_file_location('frozen_synthetic',D/'review.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    lock,cases=mod.check()
    db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
    out={}
    for key,fn in [('before',dates.expand_dates),('after',eventdates.expand_dates)]:
        rows=[mod.exercise(fn,db,c) for c in cases]
        summary=mod.summary(rows)
        assert all(not x['issues'] and x['dict_same'] and x['prefix_same'] for x in rows)
        if key=='before':assert read(D/'results.json')['summary']==summary
        out[key]=dict(summary=summary,cases=rows)
        print(key,[(k,r['passed'],r['n'],r['missed']) for k,r in summary.items()])
    db.close()
    return dict(results=out,sha=filehash(D/'freeze.json'),source={x:filehash(Path(__file__).parent/x) for x in ('dates.py','eventdates.py','check_dates.py')})
if __name__=='__main__':
    rec=compare()
    save(OUT/'v2/proof'/('date-fix-'+digest(rec)[:12]+'.json'),rec)
    print(digest(rec))
