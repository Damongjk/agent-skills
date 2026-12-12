"""Read explicit project notes. Print a review queue without writing any files."""
import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ACTIONS = ('投入','事项','责任角色','节点','完成依据')
EVENTS = ('日期','归属','状态','进展','依据','用途')
LEVELS = ('优先','跟进','等待','暂缓')
ROLES = ('本人','团队','客户','待核')
STATES = ('已完成','计划','待核','取消')


def table(lines, fields):
    header = tuple(fields)
    rows, opened, divider, seen = [], False, False, False
    for line in lines:
        line = line.strip()
        if not line.startswith('|'):
            opened = False
            continue
        cells = tuple(item.strip() for item in line.strip('|').split('|'))
        if cells == header:
            if seen:
                raise ValueError('重复表头 ' + header[0])
            seen = opened = True
        elif opened:
            if not divider:
                if len(cells) != len(header) or not all(re.fullmatch(r':?-{3,}:?', v) for v in cells):
                    raise ValueError('表格分隔行不完整')
                divider = True
                continue
            if not line.endswith('|') or len(cells) != len(header) or not all(cells):
                raise ValueError('表格字段不完整 ' + line[:40])
            if cells not in rows:
                rows.append(cells)
    if not seen or not divider:
        raise ValueError('缺少完整表格 ' + '/'.join(header))
    return rows


def project(path, base):
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    if not lines or not lines[0].startswith('# '):
        raise ValueError('缺少项目标题')
    name = lines[0][2:].split('｜')[0].strip()
    stamps = [s.split()[-1] for s in lines if s.startswith('核对日 ')]
    if not name or len(stamps) != 1:
        raise ValueError('项目名或核对日不明确')
    stamp = date.fromisoformat(stamps[0])
    rows = table(lines, ACTIONS)
    events = table(lines, EVENTS)
    for level, *_ in rows:
        if level not in LEVELS:
            raise ValueError('未知投入 ' + level)
    for day, role, state, *_ in events:
        if role not in ROLES or state not in STATES:
            raise ValueError('未知归属或状态')
        if date.fromisoformat(day) > stamp and state == '已完成':
            raise ValueError('成果发生在核对日之后')
    ref = quote(Path(os.path.relpath(path, base)).as_posix(), safe='/')
    return name, '[' + name + '](' + ref + ')', stamp, rows, events


def report(paths, base, start=None, end=None):
    if bool(start) != bool(end) or (start and start > end):
        raise ValueError('需要完整且有效的起止日')
    base = Path(base).resolve()
    actions, mine, others, versions, names = [], [], [], [], set()
    gaps = []
    for p in dict.fromkeys((Path(base) / p).resolve() for p in paths):
        try:
            name, link, stamp, rows, events = project(p, base)
        except ValueError as exc:
            raise ValueError(f'{p}: {exc}') from exc
        if name in names:
            raise ValueError('重名项目请先区分 ' + name)
        if end and stamp < end:
            gaps.append(f"{name} 核对至 {stamp}，之后待补")
        names.add(name)
        versions.append(f'{link}（{stamp}）')
        for level, what, owner, when, proof in rows:
            actions.append((level, link, what, owner, when, proof))
        for day, role, state, event, evidence, use in events:
            if start and not start <= date.fromisoformat(day) <= end:
                continue
            own = role == '本人' and state == '已完成' and not re.match(r'^(?:无$|暂无|无依据|未[核确提]|待[核补查确]|[-—]+$|未知|待定)',evidence)
            collection = mine if own else others
            collection.append((day, link, role, state, event, evidence, use))
    if not names:
        raise ValueError('未选择项目')
    result = ['## 项目与核对日', '', ' · '.join(versions), '', '## 建议投入与下一步', '',
              '| 投入 | 项目 | 事项 | 责任角色 | 节点 | 完成依据 |','|---|---|---|---|---|---|']
    for row in sorted(actions, key=lambda x: LEVELS.index(x[0])):
        result.append('| ' + ' | '.join(row) + ' |')
    if start:
        result += ['', f'进展取材区间为 {start} 至 {end}，行动表始终反映当前摘要。']
    if gaps:
        result += ['', '、'.join(gaps) + '。']
    for label, rows in [('本人已完成，供复核取材', mine), ('背景、计划和待核事项，勿直接归为个人成果', others)]:
        result += ['', '## ' + label, '']
        for day, link, role, state, event, evidence, use in sorted(rows, key=lambda r:r[0], reverse=True):
            result.append(f'- {day} · {link} · {role}{state} ｜ {event}（{evidence}） · {use}')
        if not rows:
            result.append('所选摘要内无匹配记录。')
    return '\n'.join(result) + '\n'


def linked_notes(board):
    text=board.read_text(encoding='utf-8-sig')
    start,end='<!-- portfolio:start -->','<!-- portfolio:end -->'
    if text.count(start)!=1 or text.count(end)!=1 or text.index(start)>=text.index(end):
        raise ValueError('无法唯一定位工作台汇总区')
    before,_,tail=text.partition(start)
    old,_,after=tail.partition(end)
    header=old.split('## 建议投入与下一步')[0]
    if '## 项目与核对日' not in header or '## 建议投入与下一步' not in old:
        raise ValueError('未识别项目导航')
    paths=[]
    for link in re.findall(r'\]\(([^)]+)\)',header):
        u=urlsplit(link)
        path=Path(unquote(u.path))
        if u.scheme or u.netloc or path.is_absolute() or path.name!='项目摘要.md':
            raise ValueError('导航中出现未知项目链接')
        loc=(board.parent/path).resolve()
        if loc in paths:
            raise ValueError('项目链接重复')
        paths.append(loc)
    if not paths or len(paths)!=header.count('](') or len(paths)!=len(re.findall(r'（[0-9]{4}-[0-9]{2}-[0-9]{2}）',header)):
        raise ValueError('项目导航不完整')
    return before+start,paths,end+after


def from_board(board,start=None,end=None):
    before,paths,after=linked_notes(board)
    generated=report(paths,board.parent,start,end)
    if start or end:
        return generated
    return before+'\n'+generated+after


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='*', type=Path)
    parser.add_argument('--board',type=Path)
    parser.add_argument('--base', type=Path, default=Path.cwd())
    parser.add_argument('--start', type=date.fromisoformat)
    parser.add_argument('--end', type=date.fromisoformat)
    args = parser.parse_args()
    try:
        if args.board:
            if args.paths:
                parser.error('指定工作台时不再传入项目路径')
            sys.stdout.write(from_board(args.board.resolve(),args.start,args.end))
        else:
            sys.stdout.write(report(args.paths, args.base, args.start, args.end))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
