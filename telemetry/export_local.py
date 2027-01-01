#!/usr/bin/env python3
"""Read only daily HL counters from D1. Never export request or account metadata."""
import csv
from datetime import date, datetime, timedelta, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

FIELDS = ("day", "batches", "first", "next4", "later", "cancel")
SQL = """SELECT clock.today, t.day, t.batches, t.first, t.next4, t.later, t.cancel
FROM (SELECT date('now') AS today) clock
LEFT JOIN totals t ON t.day BETWEEN date(clock.today,'-7 days') AND clock.today
ORDER BY t.day"""
MIN_BATCHES = 5
DAY = timedelta(days=1)


def fetch():
    result = subprocess.run(
        ["./node_modules/.bin/wrangler", "d1", "execute", "hl-linux-metrics",
         "-c", "local.jsonc", "--remote", "--command", SQL, "--json"],
        env=dict(os.environ, WRANGLER_SEND_METRICS="false", WRANGLER_HIDE_BANNER="true"),
        capture_output=True, timeout=90, check=True)
    response, = json.loads(result.stdout)
    if response.get("success") is not True:
        raise ValueError("D1 query failed")
    return response["results"]


def atomic(path, value):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def counts(row):
    values = tuple(row[k] for k in FIELDS[1:])
    if (any(type(n) is not int or n < 0 for n in values)
            or values[0] > 500 or sum(values[1:]) != 100 * values[0]):
        raise ValueError("bad aggregate")
    return values


def merge(days, rows):
    if not 1 <= len(rows) <= 8:
        raise ValueError("bad query result")
    today = date.fromisoformat(rows[0]["today"])
    incoming = {}
    for row in rows:
        if row["today"] != str(today) or set(row) != set(FIELDS) | {"today"}:
            raise ValueError("unexpected fields")
        if row["day"] is None and len(rows) == 1 and all(row[k] is None for k in FIELDS):
            continue
        d = date.fromisoformat(row["day"])
        if not today - 7 * DAY <= d <= today or d in incoming:
            raise ValueError("duplicate or invalid date")
        incoming[d] = counts(row)
    merged = dict(days)
    # Do not imply we observed days before the first known sample or synchronization.
    start = min([today, *incoming, *days])
    for i in range(8):
        d = today - i * DAY
        if d < start:
            break
        previous = days.get(d, (0,)*5)
        row = incoming.get(d, previous)
        if any(n < old for n, old in zip(row, previous)):
            raise ValueError("decreasing counters")
        merged[d] = row
    return today, merged


def window(days, end, length):
    rows = [days[end-i*DAY] for i in range(length) if end-i*DAY in days]
    totals = [sum(values) for values in zip(*rows)] if rows else [0]*5
    batches, first, next4, later, cancel = totals
    selected = first + next4 + later
    if batches < MIN_BATCHES or not selected or len(rows) != length:
        return len(rows), batches, None
    return len(rows), batches, (first/selected, (first+next4)/selected, later/selected,
                                cancel/(100*batches))


def report(days, today, timestamp):
    lines = ["# HL Linux 匿名选词分析", "", f"最近同步 {timestamp}。按 UTC 自然日统计。",
             f"未结束的 {today} 已收到 {days[today][0]} 批，不计入趋势。", "",
             "| 已结束时段 | 有记录天数 | 批次 | 操作 | 首位选择 | 前五选择 | 第六位及以后 | Esc 取消 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    windows = []
    for label, end, n in [("昨日", today-DAY, 1), ("近 7 天", today-DAY, 7),
                          ("前 7 天", today-8*DAY, 7), ("近 30 天", today-DAY, 30)]:
        covered, batches, rates = window(days, end, n)
        windows.append((covered, batches, rates))
        stats = " | ".join(f"{x:.2%}" for x in rates) if rates else "— | — | — | —"
        lines.append(f"| {label} | {covered}/{n} | {batches} | {batches*100} | {stats} |")
    lines += ["", "## 趋势", ""]
    current, prior = windows[1:3]
    if current[0] == prior[0] == 7 and current[2] and prior[2]:
        diff = [100*(a-b) for a,b in zip(current[2],prior[2])]
        for label, delta in zip(("首位选择", "前五选择", "第六位及以后", "Esc 取消"), diff):
            lines.append(f"- {label}较前一周变化 {delta:+.2f} 个百分点。")
        if diff[2] > 0:
            lines.append("- 后排选择占比上升，可优先复测候选排序。")
        if diff[3] > 0:
            lines.append("- Esc 取消占比上升，可优先复测纠错与组合输入。")
    else:
        lines.append("两个完整周需各有至少 5 批且有选词记录。当前样本或覆盖天数不足，暂不判断变化。")
    capped = sum(days.get(today-i*DAY,(0,))[0] == 500 for i in range(1,8))
    if capped:
        lines.append(f"近一周有 {capped} 天达到每日接收上限，样本可能截断。")
    lines += ["", "## 口径", "",
              "- 首位、前五和后排占比按显式选词次数加权。取消率为 Esc 次数除以选词和 Esc 次数之和。",
              "- 每批 100 次操作。少于 5 批或覆盖不全的时段隐藏比例。未同步的日期视为缺失，已查询且没有记录的日期计零批。",
              "- 批次数不等于人数。数据不含具体输入、版本或设备标识，无法推断考试准确率或版本因果关系。"]
    return "\n".join(lines)+"\n"


def update(folder, rows):
    days = {}
    path = folder/"daily.csv"
    if path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != list(FIELDS):
                raise ValueError("wrong CSV schema")
            for r in reader:
                day = date.fromisoformat(r["day"])
                if day in days:
                    raise ValueError("duplicate in archive")
                days[day] = counts({k:int(r[k]) for k in FIELDS[1:]})
    today, days = merge(days, rows)
    if max(days) > today:
        raise ValueError("stale snapshot")
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    for d in sorted(days):
        writer.writerow((d,*days[d]))
    analysis = report(days,today,timestamp)
    atomic(path,buf.getvalue())
    atomic(folder/"REPORT.md",analysis)
    atomic(folder/"sync.json",json.dumps(dict(synced_at=timestamp,through=str(today),
           days=len(days),batches=sum(v[0] for v in days.values())),indent=2)+"\n")


def main():
    os.umask(0o077)
    folder = Path.home()/"work/hl-ime-log"
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        sys.exit("Expected private export directory (mode 700)")
    with (folder/".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            update(folder,fetch())
        except Exception as exc:
            sys.exit(f"Daily export failed ({type(exc).__name__}). Check Wrangler login and D1 access.")
    print("HL daily counters and report synchronized.")


if __name__ == "__main__":
    main()
