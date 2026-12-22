"""Build the current local review from a small, evidence-backed delta. No network."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

CATEGORIES = {'交通':'01 机票与铁路','住宿':'02 住宿','打车':'03 打车','其他':'04 其他'}
RESULTS = {'self':'公务，我垫付','company':'公司或他人支付','private':'私人消费，不报销'}
def need(ok, message):
    if not ok:
        raise ValueError(message)

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def locate(value):
    if value:
        root=Path(value).expanduser().resolve()
    else:
        home=Path.home()/'Documents'
        matches=[d for d in [Path.cwd(),home/'Reimbursement',*home.glob('*/Reimbursement')]
                 if (d/'核对网页/核对批次.json').is_file()]
        roots=set(d.resolve() for d in matches)
        need(len(roots)==1,'未找到唯一工作区，请从本机项目记录核实后用 --root 指定。')
        root=roots.pop()
    need((root/'核对网页/核对批次.json').is_file(),'本地核对工作区不可用')
    return root

def item_id(v):
    need(isinstance(v,str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,79}',v) and
         v not in ['old','constructor','prototype','toString','valueOf'],'标识应为稳定的字母、数字、短横线或下划线')
    return v

def clean(v,n=48):
    s=re.sub(r'[\\/:*?"<>|\x00-\x1f]+',' ',str(v)).strip(' .')[:n]
    need(s and s not in ['.','..'],'空文件名')
    return s

def days(period):
    need(isinstance(period,list) and len(period)==2,'日期区间须含起止日')
    start,end=map(dt.date.fromisoformat,period)
    need(start<=end,'日期次序错误')
    return [start.isoformat(),end.isoformat()]

def pages(p):
    need(0<p.stat().st_size<=50*1024*1024,'附件须为非空文件，最大 50 MB')
    if p.suffix.lower()=='.pdf':
        import pypdfium2
        with pypdfium2.PdfDocument(p) as pdf:
            need(len(pdf)>0,'PDF 无可读页面')
            return len(pdf)
    from PIL import Image
    need(p.suffix.lower() in ('.jpg','.jpeg','.png','.webp'),'请在工作区先将预览副本转换为支持的格式，保留原件')
    with Image.open(p) as im:
        im.verify()
    return 1

def within(root,p):
    need(p.resolve().is_relative_to(root.resolve()),'路径越界')
    return p

def write_new(src,dst,expected):
    dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if dst.exists():
        need(digest(dst)==expected,'已有异名内容冲突，未替换原文件')
        return
    with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as tmp:
        temp=Path(tmp.name)
    try:
        shutil.copyfile(src,temp)
        need(digest(temp)==expected,'来源文件已改变')
        os.link(temp,dst)
    finally:
        temp.unlink(missing_ok=True)

def snapshot(root):
    w=root/'核对网页'
    ledger=read(w/'核对批次.json')
    number=int(ledger['current'])
    need(number>0 and number not in {x['batch'] for x in ledger['closed']},'批次索引冲突')
    path=w/f'第{number}批 底稿.json'
    answers=w/f'第{number}批 核对记录.json'
    tag=(digest(w/'核对批次.json'),digest(path),digest(answers) if answers.exists() else '')
    return ledger,path,read(path),read(answers) if answers.exists() else {},tag

def identities(base,state):
    apps={n.strip().upper() for v in base['trips'].values() for n in v.get('oa','').splitlines() if n.strip()}
    hashes={v['hash'] for v in [*base['files'].values(),*state.get('uploads',{}).values()]}
    keys={s for i in base['items'] for s in i.get('keys',[])}
    return apps,hashes,keys

def form_snapshot(form):
    """Record a dated observation for local review. This does not operate the portal."""
    need(isinstance(form,dict),'报销单核对记录格式错误')
    state=form.get('state')
    need(state in ('待补资料','仅本地拟填','保存待核','草稿已回读','无需提交','本人已提交'),'报销单状态不明')
    at,ref,note=(form.get(key,'') for key in ('at','ref','note'))
    need(all(isinstance(x,str) for x in (at,ref,note)),'核对时间、单号和说明须为文字')
    dt.datetime.strptime(at,'%Y-%m-%d %H:%M')
    need(0<len(note.strip())<=1200 and len(ref)<=100,'请精简并保留金额核对说明')
    if state in ('草稿已回读','本人已提交'):
        need(ref.strip() and form.get('verified') is True,'缺少单号或核对依据，不能标记为已回读或已提交')
    return dict(state=state,at=at,ref=ref.strip(),note=note.strip(),verified=form.get('verified') is True)

def prepare(root,plan,archive):
    ledger,path,b,state,tag=snapshot(root)
    number=ledger['current']
    need(number==plan['batch'],'批次已改变，禁止导入上一批')
    need(plan['version']==state.get('version',0),'已有新回答，先重新阅读')
    need(plan['revision']==tag[1],'底稿已更新，先重新核对')
    old_apps,old_files,old_keys=set(),set(),set()
    for row in ledger['closed']:
        previous=read(within(path.parent,path.parent/row['base']))
        prior=read(within(path.parent,path.parent/row['answers'])) if row.get('answers') else {}
        for target,values in zip((old_apps,old_files,old_keys),identities(previous,prior)):
            target.update(values)
    if 'sources' in plan:
        need(isinstance(plan['sources'],list) and all(isinstance(s,str) for s in plan['sources']),'来源须为文字数组')
        b['sources']=plan['sources']
    trips=b['trips']
    order=b['tripOrder']
    byid={i['id']:i for i in b['items']}
    pending={}
    seen=set()
    for t in plan.get('trips',[]):
        k=item_id(t['id'])
        need(k not in seen,'行程标识重复')
        seen.add(k)
        previous_form=trips.get(k,{}).get('form')
        if k=='OTHER':
            trips[k]=dict(name='其他公务垫付',heading='其他公务垫付',oa='',code='',records=[],parts=[],closure='单独核对',application='独立事项',focus=t.get('focus','核对用途、支付与审批。'))
        else:
            period=days(t['window'])
            oa=t.get('oa','').strip().upper()
            prev=t.get('prior',trips.get(k,{}).get('prior'))
            need(not t.get('returned'),'返驻后再次出发应按实际时间拆成两趟，后段用 prior 指向前段')
            need(not oa or re.fullmatch(r'[A-Z0-9._-]{2,64}',oa),'每条申请只填一个编号')
            need(oa not in old_apps,'申请已在历史批次，须单独核实，不导入')
            need(not trips.get(k,{}).get('oa') or trips[k]['oa']==oa,'原申请不可被另一申请覆盖')
            need(not oa or all(j==k or v.get('oa','').upper()!=oa for j,v in trips.items()),'同一申请不能跨趟重复使用')
            approved=days(t['approved']) if t.get('approved') and oa else None
            name=t['name'].strip()
            need(name,'缺行程名称')
            parts=t.get('parts',[])
            need(isinstance(parts,list) and len(parts)<=4 and all(isinstance(x,str) for x in parts),'行程说明最多四项')
            issue='申请待核' if not oa or not approved else ('超出申请范围' if period[0]<approved[0] or period[1]>approved[1] else '已匹配申请')
            if not oa and prev:issue='须另核独立申请'
            folder=(period[0]+' '+clean(name,24)+' '+clean(oa or '待核-'+k,44))
            trips[k]=dict(name=period[0][5:]+' 至 '+period[1][5:]+' '+name,heading=name,window=period,
                          approved=approved,oa=oa,code=t.get('code',''),records=t.get('records',[]),parts=parts,
                          closure=t.get('closure','待核对'),application=issue,focus=t.get('focus','核对行程和凭证。'),
                          prior=prev,separate=bool(prev),needsOwn=bool(prev and not oa),folder=folder)
        if 'form' in t:
            latest=form_snapshot(t['form'])
            if previous_form:
                need(latest['at']>=previous_form['at'],'请重新读取最新单据，避免覆盖较新的核对记录')
                if previous_form.get('ref'):
                    need(latest['ref']==previous_form['ref'],'原单号发生变化，请先核查是否重复建单')
            trips[k]['form']=latest
        elif previous_form:
            trips[k]['form']=previous_form
        if k not in order:order.append(k)
    for t in trips.values():
        if t.get('prior') is None:t.pop('separate',None)
    for k,t in trips.items():
        prev=t.get('prior')
        if prev:
            need(prev in trips and prev!=k and prev!='OTHER' and trips[prev]['window'][1]<=t['window'][0],'前一趟行程或日期不符')
            trips[prev]['separate']=True
            need(not t.get('oa') or t['oa']!=trips[prev].get('oa'),'返驻后必须另有申请')
    def folder(k):
        return Path('按申请整理')/f'第{number}批'/trips[k].get('folder','其他公务垫付')
    keys={s:i['id'] for i in byid.values() for s in i.get('keys',[])}
    owners={b['files'][f]['hash']:i['id'] for i in byid.values() for f,n in i['docs']}
    uploaded={f['hash']:f.get('target') for f in state.get('uploads',{}).values()}
    for i in state.get('added',[]):
        if i.get('trip')=='OTHER' and 'OTHER' not in trips:
            trips['OTHER']=dict(name='其他或待归属',heading='其他或待归属',oa='',code='',records=[],parts=[],closure='待归属',application='未关联',focus='先核归属和付款。')
    seen.clear()
    for row in plan.get('items',[]):
        iid=item_id(row['id'])
        need(iid not in seen and all(iid!=x['id'] for x in state.get('added',[])),'重复的费用标识')
        seen.add(iid)
        existing=byid.get(iid,{})
        k=row['trip']
        need(k in trips and existing.get('trip',k)==k,'申请归属待核，不自动跨趟移动')
        t=trips[k]
        d=dt.date.fromisoformat(row['date']).isoformat()
        if k!='OTHER':
            need(t['window'][0]<=d<=t['window'][1],f'{iid} 业务日期不在本趟实际行程内')
        cat=row['category']
        need(cat in CATEGORIES,'费用分类不在支持范围')
        amt=row.get('amount')
        currency=row.get('currency','')
        need(amt is None or (type(amt) in (int,float) and 0<=amt<1e12 and re.fullmatch('[A-Z]{3}',currency)),'请核实金额和原币')
        need(row.get('payer') in (None,'','unknown',*RESULTS),'付款类型无法识别')
        default=RESULTS.get(row.get('payer'))
        saved=state.get('answers',{}).get(iid)
        if existing:
            need(existing['date']==d and existing['kind']==row.get('kind',cat),'日期或科目改变，先核对是否为另一笔费用')
        if saved:
            need(existing.get('amount')==amt and existing.get('currency')==currency,'已回答的金额发生变化，单独核实')
        refs=list(existing.get('docs',[]))
        ids=set(existing.get('keys',[]))
        for key in row.get('keys',[]):
            key=key.strip().upper()
            need(key and key not in old_keys and keys.get(key,iid)==iid,f'{iid} 的订单或票号重复')
            ids.add(key)
            keys[key]=iid
        for spec in row.get('docs',[]):
            rel=Path(spec['path'])
            need(not rel.is_absolute() and '..' not in rel.parts,'附件只读本次收件目录内的相对路径')
            src=within(root,root/rel)
            need(src.is_file() and not src.is_symlink() and (rel.parts[:2]==('待整理',f'第{number}批') or rel.parts[:3]==('待整理','网页补充',f'第{number}批')),'仅接收当次获准整理的凭证')
            sha=digest(src)
            need(sha not in old_files and owners.get(sha,iid)==iid and uploaded.get(sha,iid)==iid,'存在同一文件的历史或其他费用记录，先核对，禁止重复申报')
            owners[sha]=iid
            if sha in uploaded:continue
            fk='f'+sha[:24]
            n=pages(src)
            prefix=CATEGORIES[cat]
            title=' '.join([d,clean(row['name'],28),str(amt if amt is not None else '')+currency,clean(spec['label'],20),sha[:8]]).replace('  ',' ')
            dst=folder(k)/prefix/(title+src.suffix.lower())
            if fk not in b['files']:
                pending[fk]=(src,within(root,root/dst),sha)
                b['files'][fk]=dict(path=str(dst),pages=n,hash=sha)
            for j in range(1,n+1):
                if [fk,j] not in refs:refs.append([fk,j])
        taxi=bool(row.get('nonMainlandTaxi'))
        need(not taxi or cat=='打车','非大陆打车标识只能用于打车')
        options=list(RESULTS.values())
        app=t.get('approved')
        if taxi and app and app[0]<=d<=app[1]:options=options[:2]
        need(default is None or default in options,'付款归属与公务规则冲突')
        need(not default or row.get('source'),'已有结论须有来源')
        need(not saved or saved['answer'] in options+['其他情况'],'原回答与新口径冲突')
        need(not (default and saved and saved['answer']!=default),'来源与原回答不一致，请保留原答并列出冲突')
        byid[iid]=dict(id=iid,trip=k,date=d,amount=amt,currency=currency,name=row['name'],kind=row.get('kind',cat),
                       folderCategory=CATEGORIES[cat],group='个人垫付' if not default or default==RESULTS['self'] else '新到票据',
                       source=row['source'],q='实际付款归属',options=options,nonMainlandTaxi=taxi,
                       hint=row['hint'],details=row.get('details',row['hint']),docs=refs,keys=sorted(ids),inferred=default)
    b['items']=list(byid.values())
    for i in b['items']:
        t=trips[i['trip']]
        if t.get('window'):need(t['window'][0]<=i['date']<=t['window'][1],'行程变更与已有凭证日期冲突')
    # Regenerate placement when the approved application or payer changes.
    # Raw originals and browser uploads stay at their source paths.
    displaced={}
    copies={}
    for i in b['items']:
        iid=i['id']
        payer=state.get('answers',{}).get(iid,{}).get('answer',i.get('inferred'))
        category=i.get('folderCategory','04 其他')
        if payer==RESULTS['company']:category='90 企业支付 仅核对'
        elif payer==RESULTS['private']:category='92 已排除'
        dst_dir=folder(i['trip'])/category
        for fk in dict.fromkeys(f for f,n in i['docs']):
            v=b['files'][fk]
            old=Path(v['path'])
            dst=dst_dir/old.name
            if old==dst:continue
            if fk in pending:
                src,_,sha=pending[fk]
            else:
                src=within(root,root/old)
                sha=v['hash']
                need(digest(src)==sha and old.parts[:2]==('按申请整理',f'第{number}批'),'无法安全重排原附件')
                displaced[src]=sha
            pending[fk]=(src,within(root,root/dst),sha)
            v['path']=str(dst)
        for fk,doc in state.get('uploads',{}).items():
            target=doc.get('target')
            if target!=iid and state.get('answers',{}).get(target,{}).get('link')!=iid:continue
            src=within(root,root/doc['path'])
            need(digest(src)==doc['hash'],'网页补充件发生变化')
            fname=i['date']+' '+clean(i['name'],22)+' 补充凭证 '+doc['hash'][:10]+src.suffix
            dest=within(root,root/dst_dir/fname)
            copies[fk]=str(dest.relative_to(root))
            if not dest.exists() or digest(dest)!=doc['hash']:
                pending['upload-'+fk]=(src,dest,doc['hash'])
    for fk,doc in state.get('uploads',{}).items():
        if fk in copies:continue
        manual=next((i for i in state.get('added',[]) if i['id']==doc.get('target')),None)
        if not manual or manual['trip'] not in trips:continue
        src=within(root,root/doc['path'])
        need(digest(src)==doc['hash'],'网页补充件发生变化')
        dst=within(root,root/folder(manual['trip'])/'91 待核'/src.name)
        copies[fk]=str(dst.relative_to(root))
        if not dst.exists() or digest(dst)!=doc['hash']:pending['upload-'+fk]=(src,dst,doc['hash'])
    for fk,old in b.get('attachedCopies',{}).items():
        if fk in copies and copies[fk]!=old:
            src=within(root,root/old)
            need(Path(old).parts[:2]==('按申请整理',f'第{number}批'),'非本批生成的副本，保留原件')
            if src.exists():displaced[src]=state['uploads'][fk]['hash']
    b['attachedCopies']=copies
    for fk,v in b['files'].items():
        if fk not in pending:need(digest(within(root,root/v['path']))==v['hash'],'已有凭证变化或缺失')
    content=(json.dumps(b,ensure_ascii=False,indent=2)+'\n').encode()
    same=hashlib.sha256(content).hexdigest()==tag[1]
    if archive and (not same or pending):
        out=Path(archive).resolve()
        need(out.name=='outputs' and not out.is_relative_to(root),'归档须使用项目外的会话 outputs')
        stamp=dt.datetime.now().strftime('%Y-%m-%d %H%M%S %f')
        need(snapshot(root)[4]==tag,'批次或回答已变更，停止写入')
        write_new(path,out/(path.stem+' '+stamp+'.json'),tag[1])
        for k in order:within(root,root/folder(k)).mkdir(mode=0o700,parents=True,exist_ok=True)
        for src,sha in displaced.items():
            need(not src.is_symlink() and digest(src)==sha,'旧凭证副本已改变，保留原件')
        for src,dst,sha in pending.values():write_new(src,dst,sha)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            f.write(content);f.flush();os.fsync(f.fileno())
        try:
            need(snapshot(root)[4]==tag,'已有新资料，底稿未替换')
            os.replace(f.name,path)
        finally:Path(f.name).unlink(missing_ok=True)
        for src,sha in displaced.items():
            # Only relocate replaced, generated copies to session outputs. Never touch source receipts.
            if any(root/v['path']==src for v in b['files'].values()) or str(src.relative_to(root)) in copies.values():
                continue
            if digest(src)==sha and src.stat().st_dev==out.stat().st_dev:
                dest=out/(src.stem+' '+stamp+src.suffix)
                need(not dest.exists(),'快照名称冲突；保留旧副本')
                src.rename(dest)
                need(digest(dest)==sha,'旧副本留档校验失败')
    return dict(batch=number,mode='apply' if archive else 'check',unchanged=same and not pending,trips=len(order),items=len(byid),new_files=len(pending))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action',choices=['status','check','apply'])
    ap.add_argument('--root')
    ap.add_argument('--plan')
    ap.add_argument('--archive')
    args=ap.parse_args()
    os.umask(0o077)
    root=locate(args.root)
    if args.action=='status':
        index,p,b,s,tag=snapshot(root)
        print(json.dumps(dict(root=str(root),batch=index['current'],revision=tag[1],version=s.get('version',0),
          last_confirmation=index['closed'][-1].get('confirmed') if index['closed'] else None,
          trips=len(b['tripOrder']),items=len(b['items'])+len(s.get('added',[])),answers=len(s.get('answers',{}))),ensure_ascii=False))
    else:
        need(args.plan and (args.action=='check' or args.archive),'缺少本次计划或归档目录')
        print(json.dumps(prepare(root,read(Path(args.plan)),args.archive if args.action=='apply' else None)))
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as exc:sys.exit(f'未完成。{exc}')
