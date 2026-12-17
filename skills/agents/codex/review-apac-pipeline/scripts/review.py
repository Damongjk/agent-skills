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

MONTH = '预计成交时间（年月）'
PROGRESS = '当前进展与下一步计划'
CLOSED = {'关闭','输单','已关闭','已输单'}

def choice(plan, x, field, value):
    if field==MONTH:
        require(re.fullmatch(r'[0-9]{4}年([1-9]|1[0-2])月',value), '预计成交时间请用中文年月，如 2026年12月')
    spec = plan.get('choices',{}).get(x['table'],{}).get(field)
    if field in ('国家/地区','方案内容','优先级','商机阶段','区域','地点'):
        require(spec and spec.get('options'),'请从原表读取字段选项 '+field)
    if spec:
        values = value.split('、') if spec['multi'] else [value]
        require(len(set(values))==len(values) and set(values)<=set(spec['options']), '无效选项 '+field)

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
        fields = item['fields']
        stage = item['guard'].get('商机阶段')
        closed = fields.get('商机阶段',[None,stage])[1] in CLOSED
        if item['table']=='商机' and plan.get('mode','weekly')=='weekly':
            require(stage not in CLOSED, '已关闭商机不列入周更')
            require(stage!='挂起' or item.get('fresh'), '无新进展的挂起商机不列入周更')
        for field, value in item.get('extra',{}).items():
            require((field in plan['choices'][item['table']] or (field==MONTH and item['table']=='商机')) and field not in fields,'非选项或重复')
            if value:
                choice(plan,item,field,value)
        for field, (old, new, manual) in item['fields'].items():
            clearing = field==PROGRESS and closed and item.get('clearProgress') and old and new=='' and {PROGRESS,'备注'}<=set(item.get('required',[]))
            require(isinstance(manual, bool) and old != new and (new or clearing), '无差异或空写入')
            choice(plan,item,field,new)
            require(isinstance(new, str) and isinstance(old, (str,type(None))), '请先转展示文本')
            if field == '当前进展与下一步计划':
                require('[下一步]' not in new if closed else new.startswith('[下一步] ') and new.count('[下一步]') == 1, '关闭不写计划，在跟计划须唯一且置顶')
        require(set(item.get('required',[]))<=set(item['fields']), '联动字段不存在')
    require(used, '没有待审记录')

def render(plan, path):
    data = {k:plan[k] for k in ('date','summary','coverage')}
    if plan.get('previousMonthBatch'):
        data['previousMonthBatch']=plan['previousMonthBatch']
    data.update(batch=version(plan), choices=plan.get('choices',{}), items=[])
    for x in plan['items']:
        entry={k:x[k] for k in ('title','group','note','fields','table','excluded','comment','carried','clearProgress','extra','required') if k in x}
        entry.update(create=not x['id'], required=x.get('required',[]), stage=x['guard'].get('商机阶段'))
        data['items'].append(entry)
    template = (Path(__file__).resolve().parents[1]/'assets'/'review.html').read_text(encoding='utf-8')
    html = template.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    with open(path,'x',encoding='utf-8') as f:
        f.write(html)
    print(data['batch'],len(data['items']),sum(len(x['fields']) for x in data['items']))

def previous_writes(plan, status):
    """Only trust locally recorded readbacks for this exact plan."""
    history = {}
    if status is None:
        return history
    require(status.get('batch') == version(plan) and not status.get('supersededBy')
            and '替代' not in status.get('status',''), '批次不匹配或已被替代')
    for entry in status.get('verified', []):
        number = entry['row']
        require(type(number) is int and 1 <= number <= len(plan['items']), '回读记录序号错误')
        item = plan['items'][number-1]
        ref = entry['id']
        require(ref and (not item['id'] or item['id']==ref), '回读记录身份不符')
        record = history.setdefault(str(number), {'id':ref, 'fields':set(), 'values':{}})
        require(record['id']==ref, '同一条目出现多个回读目标')
        record['fields'].update(entry['verified'])
        for field, value in entry.get('values',{}).items():
            require(field in entry['verified'], '不能用未回读的值更新基准')
            if field in item['guard']:
                record['values'][field] = value
    return history

def check(plan, reply, live, status=None):
    require(reply.get('batch')==version(plan) and reply.get('action')=='确认写入所选', '版本不匹配或仅为反馈')
    require(live['tables']==plan['tables'] and live['app']==plan['app'], '台账不一致')
    history = previous_writes(plan, status)
    result, seen = [],set()
    require(reply.get('tables') and set(reply['tables'])<=set(plan['tables']), '无效反馈分表')
    scope = reply.get('scope')
    require(scope in ('已核对','整批勾选'), '未明确核对范围')
    for table, block in reply['tables'].items():
        reviewed = block.get('reviewed',[])
        require(isinstance(reviewed,list) and all(type(i) is int and 1<=i<=len(plan['items'])
                and plan['items'][i-1]['table']==table for i in reviewed), '已核对范围与表不符')
        require(scope!='整批勾选' or not reviewed,'分次核对不能自动扩大到整批')
        require(not block.get('notes') and not block.get('edits'), '修改意见须另审')
    for table,key,changes in ((t,k,v) for t,b in reply['tables'].items() for k,v in b['selected'].items()):
        require(re.fullmatch('[1-9][0-9]*',key) and int(key)<=len(plan['items']) and changes, '未知序号或空选择')
        x=plan['items'][int(key)-1]
        require(key not in seen, '重复条目')
        seen.add(key)
        require(x['table']==table, '条目与反馈表不符')
        if reply.get('scope')=='已核对':
            require(int(key) in reply['tables'][table].get('reviewed',[]), '待核对条目不在本次范围内')
        if 'titles' in reply['tables'][table]:
            require(reply['tables'][table]['titles'].get(key)==x['title'], '反馈标题不符')
        fields={k:[v,v,False] for k,v in x.get('extra',{}).items()} | x['fields']
        ref=x['id']
        saved = history.get(key, {})
        if saved and not ref:
            continue  # A previous create already has a real ID. Never recreate it.
        guard = x['guard'] | saved.get('values',{})
        remaining = set(changes) - saved.get('fields',set())
        require(set(changes)<=set(fields), '未知字段')
        if not remaining:
            continue
        data=live['rows'][x['table']].get(ref) if ref else {}
        out={}
        for field, edit in changes.items():
            if field not in remaining:
                continue
            old, target, _=fields[field]
            value=target if edit is None else edit
            clearing = field==PROGRESS and x.get('clearProgress') and target==value==''
            require(isinstance(value,str) and (value.strip() or clearing),'空值须另审')
            choice(plan,x,field,value)
            if value==old:
                continue
            if data is not None and (data.get(field) or '')==value:
                continue
            out[field]=value
        if not out:
            continue
        needed=set(x.get('required',[]))
        if not ref:
            needed.add('商机名称' if table=='商机' else '客户/伙伴名称')
        if (not ref or needed.intersection(out)) and not needed.issubset(set(changes)|saved.get('fields',set())):
            result.append(dict(row=key,table=table,id=ref,status='缺少关联字段，暂缓'))
            continue
        protected = set(live.get('protected',{}).get(table,{}).get(ref,[]))
        held = protected.intersection(out)
        if held:
            if held.intersection(needed):
                held.update(needed.intersection(out))
            result.append(dict(row=key,table=table,id=ref,status='保留原引用，暂缓',held=sorted(held)))
            out={k:v for k,v in out.items() if k not in held}
            if not out:
                continue
        if table=='商机':
            stage=out.get('商机阶段',(data or {}).get('商机阶段',x['guard'].get('商机阶段')))
            progress=out.get(PROGRESS,(data or {}).get(PROGRESS) or '')
            if stage in CLOSED:
                require('[下一步]' not in progress or (PROGRESS not in out and '商机阶段' not in out),'关闭不写计划')
                if '商机阶段' in out:
                    require(out.get('备注') or (data or {}).get('备注'),'关闭须说明原因')
            elif PROGRESS in out or x['guard'].get('商机阶段') in CLOSED and '商机阶段' in out:
                require(progress.startswith('[下一步] ') and progress.count('[下一步]')==1,'在跟计划须唯一且置顶')
        status='新建前查重' if not ref else '复核后更新'
        if ref and (data is None or any(data.get(f)!=v for f,v in guard.items()) or any(data.get(f)!=fields[f][0] for f in out)):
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
        status_path = Path(src).with_name('status.json')
        status = load(status_path) if status_path.is_file() else None
        print(json.dumps(check(p,load(args[0]),load(args[1]),status),ensure_ascii=False,indent=2))
    else:
        raise ValueError('render PLAN HTML | check PLAN REPLY LIVE')
