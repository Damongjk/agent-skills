"""Check explicitly sourced ratios in Markdown. Never infer the denominator."""
import argparse
import json
from decimal import Decimal, localcontext, ROUND_HALF_UP
from pathlib import Path
import re

HEAD = ('核算项', '分子', '分母', '标示比例')
NUMBER = r'[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?'


def check(text):
    records = {}
    state = None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith('|'):
            if state in ('divider', 'first'):
                raise ValueError('核算表不完整')
            state = None
            continue
        row = tuple(s.strip() for s in line.strip('|').split('|'))
        if row == HEAD and state is None:
            state = 'divider'
            continue
        if not state:
            continue
        if len(row) != len(HEAD) or not line.endswith('|'):
            raise ValueError('核算表列数不符')
        if state == 'divider':
            if not all(re.fullmatch(r':?-{3,}:?', s) for s in row):
                raise ValueError('核算表分隔行不符')
            state = 'first'
            continue
        name, num, den, label = row
        if not name or name in records:
            raise ValueError('核算项缺失或重复')
        if not all(re.fullmatch(NUMBER, s) for s in (num, den)):
            raise ValueError('分子和分母须为数值 ' + name)
        match = re.fullmatch(r'([+-]?[0-9]+(?:\.[0-9]+)?)(%|个百分点)', label)
        if not match:
            raise ValueError('标示比例需使用 % 或百分点 ' + name)
        a, b = [Decimal(s.replace(',', '')) for s in (num, den)]
        if b <= 0:
            raise ValueError('分母必须大于零 ' + name)
        expected = Decimal(match[1])
        with localcontext() as ctx:
            ctx.prec = 32 + 2 * len(line)
            actual = (a * 100 / b).quantize(expected, rounding=ROUND_HALF_UP)
        records[name] = {'displayed': label, 'computed': str(actual) + match[2],
                         'matches': actual == expected}
        state = 'data'
    if not records or state in ('divider', 'first'):
        raise ValueError('缺少完整的核算表')
    return records


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    try:
        result = check(parser.parse_args().evidence.read_text(encoding='utf-8-sig'))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if any(not item['matches'] for item in result.values()):
            raise SystemExit(1)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
