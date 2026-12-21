"""Compare one verified report with the preceding three reporting weeks."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MODES = ("手动提交", "修改后代交", "原样代交", "未知")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def period(data):
    start, end = (dt.date.fromisoformat(data[k]) for k in ("start", "end"))
    require(start <= end, "起止日期有误")
    return start, end


def measure(data):
    start, end = period(data)
    mode = data["mode"]
    require(mode in MODES, "请标明提交方式")
    issues = data.get("issues", [])
    require(isinstance(issues, list) and all(isinstance(x, str) and 0 < len(x.strip()) <= 24
                                             for x in issues), "只传简短问题标签")
    first = data["first"]
    last = data.get("last", first)
    for version in (first, last):
        require(isinstance(version, list) and len(version) == 2, "按总结、计划传入两栏")
        for section in version:
            for key in ("draft", "final", "match"):
                require(isinstance(section[key], list), "分栏数据有误")
            require(all(type(x) is int for x in section["match"]), "行号必须为整数")
        require(any(s["draft"] for s in version) and any(s["final"] for s in version),
                "缺少草稿或提交原文")
    require(all(a["final"] == b["final"] for a, b in zip(first, last)), "两版的提交原文不同")
    same = all(a["draft"] == b["draft"] for a, b in zip(first, last))
    require(not same or first == last, "同一草稿出现不同配对")
    source = json.dumps(first + ([] if same else last), ensure_ascii=False, sort_keys=True)
    result = subprocess.run(["swift", str(Path(__file__).with_name("adoption.swift"))],
                            input=source, text=True, stdout=subprocess.PIPE, check=True)
    counts = json.loads(result.stdout)
    require(len(counts) == (2 if same else 4), "统计结果不完整")
    if mode == "原样代交":
        require(same and all(c["exact"] == c["draft"] == c["final"] for c in counts),
                "首稿有改动，请核实提交方式")
    record = dict(start=start.isoformat(), end=end.isoformat(), mode=mode,
                  fingerprint=hashlib.sha256(source.encode()).hexdigest(),
                  first=counts[:2], issues=sorted(set(issues)))
    if not same:
        record["last"] = counts[2:]
    return record


def rates(parts):
    def ratio(a, b):
        return f"{a}/{b} ({100*a/b:.1f}%)" if b else "—"
    d, f, r, exact, kept, total = (sum(x[k] for x in parts) for k in
                                  ("draft", "final", "retained", "exact", "kept", "total"))
    return [ratio(r, d), ratio(exact, d), ratio(kept, total), ratio(r, f)]


def compare(rows):
    print("| 周期或分栏 | 提交方式 | 事项保留 | 整行沿用 | 原文沿用 | 提交稿覆盖 |")
    print("|---|---|---|---|---|---|")
    def show(label, mode, parts):
        print("| " + " | ".join([label, mode] + rates(parts)) + " |")
    recurring = {}
    for row in rows:
        if "first" not in row:
            print(f"| {row['start']} 所在周 | 缺记录 | — | — | — | — |")
            continue
        show(row["start"] + " 至 " + row["end"], row["mode"], row["first"])
        for tag in row["issues"]:
            recurring.setdefault(tag, []).append(row["start"])
    for mode in MODES[:2]:
        for label, group in (("前两周", rows[:2]), ("后两周", rows[2:])):
            if all(r.get("mode") == mode for r in group):
                show(label, mode, [s for r in group for s in r["first"]])
    current = rows[-1]
    for label, part in zip(("本期总结", "本期计划"), current["first"]):
        show(label, current["mode"], [part])
    if "last" in current:
        show("本期末稿", current["mode"], current["last"])
    for tag, dates in recurring.items():
        if len(dates) > 1:
            print(tag, "、".join(dates))


def monday(day):
    return day - dt.timedelta(days=day.weekday())


def run(folder, record, save):
    start, end = period(record)
    weeks = {}
    for path in sorted(folder.glob("????-??-??.json")):
        old = json.loads(path.read_text(encoding="utf-8"))
        a, b = period(old)
        require(path.stem == a.isoformat(), "文件名与周期不符")
        if a <= end and start <= b:
            require(record == old, "相同或重叠周期已有不同记录，未覆盖，请核对")
        key = monday(a)
        require(key not in weeks, "同周有多条记录，请先核对")
        weeks[key] = old
    this = monday(start)
    already = this in weeks
    require(not already or weeks[this] == record, "本周已有其他日期记录")
    weeks[this] = record
    keys = [this - dt.timedelta(weeks=i) for i in (3, 2, 1, 0)]
    compare([weeks.get(k, {"start": k.isoformat()}) for k in keys])
    if already:
        print("已复盘，无需重复登记或推送")
    elif save:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = folder / (start.isoformat() + ".json")
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8") as temp:
            json.dump(record, temp, ensure_ascii=False, indent=2)
            temp.flush()
            os.link(temp.name, target)
        print("已登记", start)
    else:
        print("预览，未写入")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    try:
        run(args.folder.expanduser(), measure(json.load(sys.stdin)), args.save)
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"未登记，请检查输入和运行环境。{exc}")
