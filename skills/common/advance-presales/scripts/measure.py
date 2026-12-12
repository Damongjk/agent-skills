"""Summarize comparable personal effort samples. Ignore incomplete results."""
import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
from statistics import median
from portfolio import table

HEAD=('日期','可比任务','阶段','样本','本人分钟','返工轮次','首审','重大缺陷')


def measure(path):
    rows=table(path.read_text(encoding='utf-8-sig').splitlines(),HEAD)
    groups=defaultdict(lambda:defaultdict(list))
    ids=set()
    for day,kind,phase,key,minutes,rounds,review,defects in rows:
        date.fromisoformat(day)
        if phase not in ('基线','优化后') or review not in ('通过','退回','待核'):
            raise ValueError('检查阶段与评审字段')
        if (kind,key) in ids:
            raise ValueError('样本编号重复')
        ids.add((kind,key))
        if not minutes.isdecimal() or int(minutes)<1 or not rounds.isdecimal():
            raise ValueError('工时须为正整数，轮次须为非负整数')
        if defects!='待核' and not defects.isdecimal():
            raise ValueError('重大缺陷须为非负整数或待核')
        groups[kind][phase].append((int(minutes),int(rounds),review,defects))
    out={}
    for task,g in groups.items():
        stats=out[task]={}
        for phase,data in g.items():
            reviews=[r[2] for r in data if r[2]!='待核']
            defects=[int(r[3]) for r in data if r[3]!='待核']
            stats[phase]={'样本数':len(data),'本人分钟中位数':median(r[0] for r in data),
                          '返工轮次中位数':median(r[1] for r in data),'已首审':len(reviews),
                          '首审通过率':round(reviews.count('通过')/len(reviews),4) if reviews else None,
                          '重大缺陷已核样本':len(defects),'已知重大缺陷':sum(defects) if defects else None}
        if len(g)==2:
            old,new=stats['基线'],stats['优化后']
            stats['工时比_不代表质量']=round(old['本人分钟中位数']/new['本人分钟中位数'],2)
            if any(min(r['已首审'],r['重大缺陷已核样本'])<r['样本数'] for r in [old,new]):
                stats['注意']='有未核质量'
            elif new['已知重大缺陷'] or new['首审通过率']<old['首审通过率']:
                stats['注意']='复核质量后再考虑扩大使用'
        else:
            stats['注意']='缺少同类对照'
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path)
    try:
        print(json.dumps(measure(parser.parse_args().file),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as exc:
        parser.error(str(exc))
