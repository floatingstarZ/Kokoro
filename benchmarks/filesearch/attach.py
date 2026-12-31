"""Stage or attach one audited aggregate snapshot. Never touch an earlier release."""
from pathlib import Path
from html import escape
import argparse,json,shutil,sys,re,os
from fsdata import ROOT,W,SRC,read,save,filehash,sha
import board_versions as versions
BOARD=versions.ROOT
ARCHIVE=ROOT/'research'/'memory'/'Notes'
NEW=('index.html','board.js','board.css')
TAG1='<!-- File search start -->';TAG2='<!-- File search end -->'
JS1='/* File search start */';JS2='/* File search end */'
def once(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)
def replace(s,head,tail,content):
    assert s.count(head)==s.count(tail)==1
    return s.split(head)[0]+head+'\n'+content.rstrip()+'\n'+tail+s.split(tail)[1]
def html(s,fragment):
    prefix='<section id="fsBoard" hidden>'
    assert fragment.startswith(prefix) and fragment.endswith('</section>')
    body=fragment[len(prefix):-len('</section>')]
    fragment=prefix+'</section>\n<template id="fsTemplate">'+body+'</template>'
    if TAG1 in s:return replace(s,TAG1,TAG2,fragment)
    start='<main class="wrap">'
    nav='<a data-page="matrix" href="?view=matrix">'
    s=once(s,nav,'<a data-page="file-search" href="?view=file-search">文件记忆</a>\n        '+nav)
    s=once(s,start,start+'\n'+TAG1+'\n'+fragment+'\n'+TAG2)
    ext='<a href="?view=benchmark-guide#extensionGuide">MEME 与 MemoryAgentBench</a> 已抽样，待实测。'
    if ext in s:
        s=once(s,ext,ext.split(' 已抽样')[0]+' 已抽样。<a href="?view=file-search">查看文件搜索七套实测 →</a>')
    return s
def js(s,version):
    code=(SRC/'board_fragment.js').read_text()
    if JS1 in s:return replace(s,JS1,JS2,code)
    for old,new in [
        ('        "bad-cases",\n        "discussion",','        "bad-cases",\n        "file-search",\n        "discussion",'),
        ('  discussion: "讨论",','  "file-search": "文件记忆实验",\n  discussion: "讨论",'),
        ('  if (pageKey === "discussion") return setupDiscussion();','  if (pageKey === "file-search") return setupFileSearch();\n  if (pageKey === "discussion") return setupDiscussion();'),
        ('      const versionPath = pageKey === "bad-cases"',f'      const versionPath = pageKey === "file-search" && Number(r.version.slice(1)) < {version} ? "" :\n        pageKey === "bad-cases"')]:
        s=once(s,old,new)
    old='新增 200 问已用本地词面查找走通写入与查询，未作答或判分。'
    if old in s:s=once(s,old,'最初对新增 200 问做本地词面接线时未作答或判分。另见 <a href="?view=file-search">文件记忆实验</a> 的七套实测。')
    return s+'\n'+JS1+'\n'+code.rstrip()+'\n'+JS2+'\n'
def css(s):
    code=(SRC/'board_fragment.css').read_text()
    if JS1 in s:return replace(s,JS1,JS2,code)
    return s+'\n'+JS1+'\n'+code.rstrip()+'\n'+JS2+'\n'
def version():
    obj=(BOARD/'history.js').read_text()
    items=json.loads(obj.removeprefix("const HISTORY = ").removesuffix(";\n"))
    assert versions.script(items)==obj
    return len(items)+1,items[-1]
def write_static(path,data):
    assert not path.is_symlink()
    tmp=path.with_name('.'+path.name+'.filesearch-tmp')
    with tmp.open('xb') as f:f.write(data)
    os.chmod(tmp,path.stat().st_mode & 0o777 if path.exists() else 0o600)
    tmp.replace(path)
def prepare(folder,apply=False):
    folder=Path(folder)
    assert folder.resolve().is_relative_to(W.resolve())
    tag=folder.name
    v,base=version();hashes=versions.hashes(BOARD,versions.CURRENT)
    site=folder/'leaderboard';site.mkdir(exist_ok=True)
    source=(folder/'fragment.html').read_text()
    assets={k:(BOARD/k).read_text() for k in (*versions.CURRENT,'history.js')}
    assets.update({'index.html':html(assets['index.html'],source),'board.js':js(assets['board.js'],v),'board.css':css(assets['board.css'])})
    if not apply:
        releases=site/'releases'
        if not releases.exists():releases.symlink_to(versions.RELEASES,target_is_directory=True)
        assert releases.resolve()==versions.RELEASES.resolve()
        for kind,content in assets.items():
            (site/kind).write_text(content)
        stage=dict(base=hashes,version=base['version'],proposed=versions.hashes(site,versions.CURRENT))
        save(folder/'stage.json',stage,update=True)
        print('Staged',site,'over',base['version'],'same as archive',hashes==base['hashes'])
        return
    assert folder.parent==W/'reports' and re.fullmatch('[A-Za-z0-9_-]+',tag)
    assert hashes==base['hashes'],'Other leaderboard edits pending. Reconcile before attaching.'
    st=read(folder/'stage.json')
    assert st['base']==hashes and st['version']==base['version']
    assert all(assets[k]==(site/k).read_text() for k in assets)
    assert versions.hashes(site,versions.CURRENT)==st['proposed']
    meta=read(folder/'Notes'/('FileSearch-'+tag+'.json'))
    assert not meta['recipe'].get('preview') and meta['recipe']['tag']==tag
    assert (folder/'ui-check.json').is_file() and read(folder/'ui-check.json')['hashes']==st['proposed']
    editions=folder/'Notes';note_files=list(editions.glob('FileSearch-'+tag+'*'))
    assert len(note_files)==5 and all(p.is_file() and not p.is_symlink() for p in note_files)
    for line in (editions/('FileSearch-'+tag+'.sha256')).read_text().splitlines():
        d,file=line.split('  ');assert filehash(editions/file)==d
    for path in note_files:
        target=ARCHIVE/path.name
        if target.exists():assert filehash(target)==filehash(path)
        else:write_static(target,path.read_bytes())
    assert hashes==versions.hashes(BOARD,versions.CURRENT)
    for k in ('board.css','board.js','index.html'):
        assert filehash(BOARD/k)==hashes[k]
        write_static(BOARD/k,assets[k].encode())
    assert versions.hashes(BOARD,versions.CURRENT)==st['proposed']
    print('Applied',tag,'to existing local files. Run board_versions.py --save to archive.')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('path',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();prepare(args.path,args.apply)
