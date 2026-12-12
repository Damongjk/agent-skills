"""Read local run state and list blocked rich-text targets. No network or writes."""
import argparse
import json
from pathlib import Path


def review(state):
    pending = state['pending_items']
    if not isinstance(pending, list):
        raise ValueError('待处理清单类型不明')
    held, unclear = [], []
    for item in pending:
        why = str(item.get('reason',''))
        status = str(item.get('status',''))
        if status.startswith(('resolved','verified_applied')):
            continue
        failure = '1254060' in why or 'TextFieldConvFail' in why
        if failure or status == 'deferred_same_unsupported_rich_text_format':
            keys = ['table_id','record_id','field']
            if not all(item.get(k) for k in keys):
                raise ValueError('历史失败项缺少目标标识，先核对原记录')
            target = {k:item[k] for k in keys}
            if status == 'write_failed_verified_unchanged' or status == 'deferred_same_unsupported_rich_text_format':
                held.append(target)
            else:
                unclear.append(target)
    write = state.get('write') or {}
    error = str(write.get('error',''))
    if ('1254060' in error or 'TextFieldConvFail' in error) and not (held or unclear):
        raise ValueError('本次错误无法关联待处理项，核对历史状态后再决策')
    return {'pending_count':len(pending), 'hold':held, 'read_back_first':unclear}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('state',type=Path)
    try:
        print(json.dumps(review(json.loads(p.parse_args().state.read_text(encoding='utf-8'))),ensure_ascii=False))
    except (ValueError,KeyError,OSError,AttributeError,TypeError) as exc:
        p.error(str(exc))
