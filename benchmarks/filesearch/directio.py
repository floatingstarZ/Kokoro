"""Checked point reads. Read immutable materialized files, never take paths from the LLM."""
from library import area
from fsdata import read,filehash
def checked(row,m,rows,ids):
    limit=row['n']
    assert m['n']==limit and row['prefix']==m['prefix'] and limit==len(m['source_files'])
    needed={}
    for key in ids:
        item=rows[key];f=item['f']
        assert 1<=f<=limit and type(key)==int and item['line']==key
        needed.setdefault(f,[]).append(key)
    results={};receipt={}
    for f,keys in sorted(needed.items()):
        path=area(row)/'files'/('S%05d.json'%f)
        assert not path.is_symlink() and path.is_file()
        d=filehash(path);assert d==m['source_files'][f-1]
        receipt[path.name]=d
        raw=read(path); wanted=set(keys)
        for data in raw['lines']:
            if data[0] in wanted:
                ident=data[0];ref=rows[ident]
                assert tuple(ref)==tuple(data) and ident not in results and data[1]==f
                results[ident]=dict(zip(ref.keys(),data,strict=True))
    assert results.keys()==set(ids)
    return results,receipt
