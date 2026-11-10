"""精度验证数据处理：读取上位机导出的 CSV，统计各通道读数并与参考温度比较。

用法（PowerShell）：
  # 冰水混合物（0.00 °C），取最后 120 秒稳定段
  python -m tempmon.accuracy log.csv --ref 0 --last 120
  # 与参考温度计比对（参考读数 36.42 °C），指定时间段
  python -m tempmon.accuracy log.csv --ref 36.42 --start "2026-11-20 10:05:00" --end "2026-11-20 10:07:00"
  # 没有参考温度计：只看 8 路之间的一致性（同温环境）
  python -m tempmon.accuracy log.csv --last 300

判定：|平均值 − 参考| + 参考不确定度 ≤ 允差（默认 0.5 °C，即 DS18B20 手册 -10~85 °C 的误差限），且最大单点误差也给出供参考。
"""

from __future__ import annotations

import argparse
import csv
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

CH_NUM = 8
TIME_FMT = "%Y-%m-%d %H:%M:%S"


@dataclass
class ChannelStats:
    ch: int
    n: int
    mean: float
    std: float
    vmin: float
    vmax: float
    err_mean: float | None = None       # 平均值 − 参考
    err_max: float | None = None        # 最大 |读数 − 参考|
    passed: bool | None = None


def load_csv(path: str) -> list[tuple[datetime, list[float | None]]]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = next(r)
        if not header or header[0] != "时间":
            raise ValueError("不是上位机导出的 CSV（第一列应为“时间”）")
        for line in r:
            if not line:
                continue
            ts = datetime.strptime(line[0], TIME_FMT)
            temps = [float(x) if x.strip() else None for x in line[1:1 + CH_NUM]]
            rows.append((ts, temps))
    return rows


def select(rows, start: datetime | None = None, end: datetime | None = None, last_s: float | None = None):
    if last_s is not None and rows:
        start = rows[-1][0] - timedelta(seconds=last_s)
    return [row for row in rows if (start is None or row[0] >= start) and (end is None or row[0] <= end)]


def analyze(rows, ref: float | None = None, ref_unc: float = 0.0, limit: float = 0.5,
            channels: list[int] | None = None) -> list[ChannelStats]:
    out = []
    for ch in channels or range(1, CH_NUM + 1):
        vals = [t[ch - 1] for _, t in rows if t[ch - 1] is not None]
        if not vals:
            continue
        n = len(vals)
        mean = sum(vals) / n
        std = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
        s = ChannelStats(ch, n, mean, std, min(vals), max(vals))
        if ref is not None:
            s.err_mean = mean - ref
            s.err_max = max(abs(v - ref) for v in vals)
            s.passed = abs(s.err_mean) + ref_unc <= limit
        out.append(s)
    return out


def report(stats: list[ChannelStats], ref: float | None, ref_unc: float, limit: float) -> str:
    lines = []
    head = f"{'通道':<4}{'样本':>6}{'平均(°C)':>10}{'标准差':>8}{'最小':>9}{'最大':>9}"
    if ref is not None:
        head += f"{'平均误差':>10}{'最大误差':>10}  判定"
    lines.append(head)
    for s in stats:
        line = f"CH{s.ch:<2}{s.n:>6}{s.mean:>10.3f}{s.std:>8.3f}{s.vmin:>9.2f}{s.vmax:>9.2f}"
        if ref is not None:
            line += f"{s.err_mean:>+10.3f}{s.err_max:>10.3f}  {'合格' if s.passed else '不合格'}"
        lines.append(line)
    if len(stats) > 1:
        means = [s.mean for s in stats]
        lines.append(f"通道间一致性：平均值极差 {max(means) - min(means):.3f} °C"
                     f"（最高 CH{stats[means.index(max(means))].ch}，最低 CH{stats[means.index(min(means))].ch}）")
    if ref is not None:
        lines.append(f"参考温度 {ref:.3f} °C，参考不确定度 {ref_unc:.3f} °C，允差 ±{limit:.2f} °C；"
                     f"判定条件 |平均误差| + 参考不确定度 ≤ 允差")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="温度精度验证数据处理")
    ap.add_argument("csv", help="上位机导出的 CSV 文件")
    ap.add_argument("--ref", type=float, help="参考温度 °C（冰水混合物填 0）")
    ap.add_argument("--ref-unc", type=float, default=0.0, help="参考温度的不确定度 °C，例如参考温度计 ±0.1 填 0.1")
    ap.add_argument("--limit", type=float, default=0.5, help="允差 °C（默认 0.5，DS18B20 手册 -10~85 °C）")
    ap.add_argument("--start", help="起始时间 \"YYYY-MM-DD HH:MM:SS\"")
    ap.add_argument("--end", help="结束时间 \"YYYY-MM-DD HH:MM:SS\"")
    ap.add_argument("--last", type=float, help="只取最后 N 秒")
    ap.add_argument("--channels", help="只统计这些通道，例如 1,2,5")
    args = ap.parse_args(argv)

    rows = load_csv(args.csv)
    rows = select(rows, datetime.strptime(args.start, TIME_FMT) if args.start else None,
                  datetime.strptime(args.end, TIME_FMT) if args.end else None, args.last)
    if not rows:
        raise SystemExit("所选时间段内没有数据")
    chs = [int(x) for x in args.channels.split(",")] if args.channels else None
    stats = analyze(rows, args.ref, args.ref_unc, args.limit, chs)
    print(f"时间段：{rows[0][0]:%Y-%m-%d %H:%M:%S} ~ {rows[-1][0]:%H:%M:%S}，共 {len(rows)} 条记录")
    print(report(stats, args.ref, args.ref_unc, args.limit))


if __name__ == "__main__":
    main()
