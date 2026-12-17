"""Offline review renderer and read-only conflict check. No network access."""
import sys, json, hashlib, os, re
from pathlib import Path

def require(test, message):
    if not test:
        raise ValueError(message)

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def version(plan):
    return hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]

def validate(plan):
    used = set()
    for i, item in enumerate(plan['items']):
        k = (item['table'], item['id'] or item['title'])
        require(k not in used and item['table'] in plan['tables'], '重复或未知目标')
        used.add(k)
        require(item['table'] in ('商机','接待'),'未知表')
        primary='商机名称' if item['table']=='商机' else '客户/伙伴名称'
        wrong={'接待/活动目标','交流情况及下一步计划','客户/伙伴名称','华为陪同团队','时间','地点','方案部参与人员'} if item['table']=='商机' else {'商机名称','建设组织','当前进展与下一步计划','商机阶段','方案经理','区域'}
        require(not wrong.intersection(item['fields']), '表和字段不对应')
        require(primary in (item['guard'] if item['id'] else item['fields']), '缺少目标主字段')
        require(item['title'] and item['fields'] and item['note'], '缺标题、依据或差异')
        for field, (old, new, manual) in item['fields'].items():
            require(isinstance(manual, bool) and old != new and new not in (None,''), '无差异或空写入')
            require(isinstance(new, str) and isinstance(old, (str,type(None))), '请先转展示文本')
            if field == '当前进展与下一步计划':
                require(new.startswith('[下一步] ') and new.count('[下一步]') == 1, '计划须唯一且置顶')
            if field == '预计成交时间（年月）':
                require(re.fullmatch(r'\d{4}\.([1-9]|1[0-2])', new), '成交月份格式错误')
        require(set(item.get('required',[]))<=set(item['fields']), '联动字段不存在')
    require(used, '没有待审记录')

def render(plan, path):
    data = {k:plan[k] for k in ('date','summary','coverage')}
    data.update(batch=version(plan), items=[{k:x[k] for k in ('title','group','note','fields','table')} | {'create':not x['id'],'required':x.get('required',[])} for x in plan['items']])
    template = (Path(__file__).resolve().parents[1]/'assets'/'review.html').read_text(encoding='utf-8')
    html = template.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    with open(path,'x',encoding='utf-8') as f:
        f.write(html)
    print(data['batch'],len(data['items']),sum(len(x['fields']) for x in data['items']))

def check(plan, reply, live):
    require(reply.get('batch')==version(plan) and reply.get('action')=='确认写入所选', '版本不匹配或仅为反馈')
    require(live['tables']==plan['tables'] and live['app']==plan['app'], '台账不一致')
    result, seen = [],set()
    for key, changes in reply['selected'].items():
        require(re.fullmatch('[1-9][0-9]*',key) and int(key)<=len(plan['items']) and changes, '未知序号或空选择')
        x=plan['items'][int(key)-1]
        require(key not in seen, '重复条目')
        seen.add(key)
        ref=x['id']
        data=live['rows'][x['table']].get(ref) if ref else {}
        out={}
        for field, edit in changes.items():
            old, target, _=x['fields'][field]
            value=target if edit is None else edit
            require(isinstance(value,str) and value.strip(),'空值须另审')
            if value==old:
                continue
            if data is not None and data.get(field)==value:
                continue
            out[field]=value
        if not out:
            continue
        needed=set(x.get('required',[]))
        if (not ref or needed.intersection(changes)) and not needed.issubset(changes):
            result.append(dict(row=key, status='缺少关联字段，暂缓'))
            continue
        status='新建前查重' if not ref else '复核后更新'
        if ref and (data is None or any(data.get(f)!=v for f,v in x['guard'].items()) or any(data.get(f)!=x['fields'][f][0] for f in out)):
            status='有冲突，重新审核'
        result.append(dict(row=key,table=x['table'],id=ref,status=status,fields=out))
    return result

if __name__=='__main__':
    os.umask(0o077)
    op, src, *args=sys.argv[1:]
    p=load(src)
    validate(p)
    if op=='render':
        render(p,*args)
    elif op=='check':
        print(json.dumps(check(p,*map(load,args)),ensure_ascii=False,indent=2))
    else:
        raise ValueError('render PLAN HTML | check PLAN REPLY LIVE')
