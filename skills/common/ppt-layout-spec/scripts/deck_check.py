"""Read PPTX in presentation order. Return review signals, never a release verdict."""
from argparse import ArgumentParser
from collections import Counter
from difflib import SequenceMatcher
import json
import posixpath as pp
import re
from pathlib import Path
from urllib.parse import unquote
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
UNITS = {'天':'d', '日':'d', 'day':'d', 'days':'d', '周':'w', 'week':'w', 'weeks':'w',
         '个月':'mo','月':'mo','month':'mo','months':'mo', '年':'y','year':'y','years':'y',
         '小时':'h','hour':'h','hours':'h','分钟':'min','minute':'min','minutes':'min',
         '个百分点':'pp','percentage point':'pp','percentage points':'pp','%':'%'}
NUM = r'(?<![\d.])[-+±]?\d+(?:\.\d+)?'
QUANTITY = re.compile('('+NUM+r')(?:\s*(?:[-–—~至到]|to)\s*(\d+(?:\.\d+)?))?\s*('+
                      '|'.join(sorted(UNITS,key=len,reverse=True))+r')(?![a-z])',re.I)


def norm(t):
    return ''.join(unicodedata.normalize('NFKC',t).casefold().split())


def facts(text):
    text = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',unicodedata.normalize('NFKC',text)).lower().replace('−','-')
    text = re.sub(r'(?<=\d)%\s*[-–—~至到]\s*(?=\d+(?:\.\d+)?%)','~',text)
    text = re.sub(r'(?<=\d)[-‐‑–](?=(?:day|week|month|year|hour|minute)s?\b)',' ',text)
    return sorted(a+('..'+b if b else '')+UNITS[unit] for a,b,unit in QUANTITY.findall(text))


def relpath(part):
    return pp.join(pp.dirname(part),'_rels',pp.basename(part)+'.rels')


def target(part, dest):
    return pp.normpath(pp.join(pp.dirname(part),unquote(dest.split('#')[0]))).lstrip('/')


def relations(z, part):
    path = relpath(part)
    return {r.get('Id'):r for r in ET.fromstring(z.read(path))} if path in z.NameToInfo else {}


def parts(z):
    doc = ET.fromstring(z.read('ppt/presentation.xml'))
    rel = relations(z,'ppt/presentation.xml')
    return [target('ppt/presentation.xml',rel[e.get(REL+'id')].get('Target'))
            for e in doc.findall(P+'sldIdLst/'+P+'sldId')]


def extract(root):
    return '\n'.join(''.join(t.text or '' for t in p.iter(A+'t')) for p in root.iter(A+'p')).strip()


def read(path):
    result = []
    with ZipFile(path) as z:
        for i, part in enumerate(parts(z),1):
            root = ET.fromstring(z.read(part))
            text = extract(root)
            rels = relations(z,part)
            assets, missing, external, notes = Counter(), [], 0, ''
            for rid, node in rels.items():
                kind = node.get('Type').rsplit('/',1)[-1]
                if node.get('TargetMode') == 'External':
                    external += 1
                    continue
                dest = target(part,node.get('Target'))
                if dest not in z.NameToInfo:
                    missing.append(rid)
                elif kind == 'notesSlide':
                    doc = ET.fromstring(z.read(dest))
                    notes = '\n'.join(extract(sp) for sp in doc.iter(P+'sp')
                              if any(x.get('type')=='body' for x in sp.iter(P+'ph')))
                elif kind in ('image','video','media','audio','chart','oleObject','package','diagramData'):
                    assets[kind] += 1
            for node in root.iter():
                for key,val in node.attrib.items():
                    if key.startswith(REL) and val and val not in rels:
                        missing.append(val)
            result.append(dict(page=i, text=text, hidden=root.get('show','1') in ('false','0'),
                          assets=dict(assets), missing=sorted(set(missing)), external=external,
                          notes=notes, facts=facts(text), question=bool(re.search('[?？]',text))))
    if not result:
        raise ValueError('未读到页面，请核对格式')
    return result


def matches(rows, source, threshold=0.9):
    corpus = [norm(r['text']) for r in source]
    out = []
    for row in rows:
        x = norm(row['text'])
        if len(x)<20:
            out.append([row['page'],[],None])
            continue
        exact = [j+1 for j,y in enumerate(corpus) if x==y]
        if exact:
            out.append([row['page'],exact,1.0])
            continue
        best, ix = 0, []
        for j,y in enumerate(corpus):
            needed = max(best,threshold)
            if not y or 2*min(len(x),len(y))/(len(x)+len(y)) < needed:
                continue
            sm = SequenceMatcher(None,x,y,autojunk=False)
            if sm.quick_ratio()<needed:
                continue
            score = sm.ratio()
            if score>=needed:
                ix = [j+1] if score>best else ix+[j+1]
                best = score
        out.append([row['page'],ix,round(best,6) if ix else None])
    return out


def compare(rows, peer, pairs=None, baseline=False):
    if pairs is None:
        if len(rows)!=len(peer):
            return {'needs_mapping': True, 'pages':[len(rows),len(peer)]}
        pairs = [[i,i] for i in range(1,len(rows)+1)]
    if not isinstance(pairs,list) or any(not isinstance(it,list) or len(it)!=2 for it in pairs):
        raise ValueError("页码对应应为二维数组")
    if not pairs:
        raise ValueError('没有可用的页码对应')
    left,right=set(),set()
    changed=[]
    for a,b in pairs:
        if type(a)!=int or type(b)!=int or not 1<=a<=len(rows) or not 1<=b<=len(peer):
            raise ValueError('页码超出范围')
        if a in left or b in right:
            raise ValueError('只接受一对一映射，拆合页另行复核')
        left.add(a)
        right.add(b)
        first,second=rows[a-1],peer[b-1]
        keys=['facts','hidden','assets','external']
        delta={k:[first[k],second[k]] for k in keys if first[k]!=second[k]}
        if baseline:
            for k in ('text','notes'):
                if first[k]!=second[k]:
                    delta[k]='changed'
        if delta:
            changed.append([a,b,delta])
    return {'review':changed,'unmapped_left':sorted(set(range(1,len(rows)+1))-left),
            'unmapped_right':sorted(set(range(1,len(peer)+1))-right)}


def speech(rows,path):
    groups={}
    group=None
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        hit=re.match(r'^##\s+(?:Slide\s+|P)?(\d+)\b[\s.·:：—-]*(.*)$',line,re.I)
        if hit:
            group=int(hit[1])
            if group in groups:
                raise ValueError('讲稿页码重复 '+str(group))
            groups[group]=[hit[2]]
        elif group is not None and not line.startswith('!['):
            groups[group].append(line)
    if not groups:
        raise ValueError('未识别逐页讲稿标题')
    issues=[]
    for r in rows:
        n=r['page']
        if n not in groups:
            issues.append([n,'missing'])
            continue
        title,*body=groups[n]
        if norm(title) and norm(title) not in norm(r['text']):
            issues.append([n,'title'])
        extra=sorted(set(facts(' '.join(body)))-set(r['facts']))
        if extra:
            issues.append([n,'verify_spoken_values',extra])
    return {'review':issues,'out_of_range':sorted(set(groups)-{r['page'] for r in rows})}


def audit(args):
    rows=read(args.deck)
    res={'pages':len(rows),'hidden':[r['page'] for r in rows if r['hidden']],
         'question_mark':[r['page'] for r in rows if r['question']],
         'missing':{r['page']:r['missing'] for r in rows if r['missing']},
         'external_refs':{r['page']:r['external'] for r in rows if r['external']},
         'visual_review':[r['page'] for r in rows if len(norm(r['text']))<20 or
                          any(k in r['assets'] for k in ('video','audio','chart','oleObject','diagramData','package'))]}
    if args.index:
        res['index']=[[r['page'],' '.join(r['text'].split())[:100],r['assets']] for r in rows]
    if args.reuse:
        res['reuse']=matches(rows,read(args.reuse))
    if args.peer or args.baseline:
        pairs=json.loads(args.pairs.read_text()) if args.pairs else None
        res['compare']=compare(rows,read(args.peer or args.baseline),pairs,bool(args.baseline))
    elif args.pairs:
        raise ValueError('页码对应需搭配对照稿')
    if args.speech:
        res['speech']=speech(rows,args.speech)
    return res


if __name__ == '__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('deck',type=Path)
    parser.add_argument('--index',action='store_true')
    parser.add_argument('--reuse',type=Path)
    g=parser.add_mutually_exclusive_group()
    g.add_argument('--peer',type=Path)
    g.add_argument('--baseline',type=Path)
    parser.add_argument('--pairs',type=Path)
    parser.add_argument('--speech',type=Path)
    try:
        print(json.dumps(audit(parser.parse_args()),ensure_ascii=False))
    except (OSError,ValueError,KeyError,ET.ParseError,BadZipFile) as exc:
        parser.error(str(exc))
