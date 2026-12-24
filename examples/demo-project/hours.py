"""跨日工时核算工具，合成演示项目。只按本地钟表时间计算。"""
import argparse
import re
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP


def local_time(text):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", text):
        raise argparse.ArgumentTypeError("时间格式应为 YYYY-MM-DD HH:MM")
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise argparse.ArgumentTypeError("日期或时间不存在") from exc


def split_days(start, finish):
    if finish <= start:
        raise ValueError("结束时间须晚于开始时间")
    if finish - start > timedelta(days=31):
        raise ValueError("单次核算不能超过 31 天")
    cursor = start
    while cursor < finish:
        if cursor.date() == finish.date():
            end = finish
        else:
            tomorrow = cursor.date() + timedelta(days=1)
            end = datetime.combine(tomorrow, time.min)
        minutes = int((end - cursor).total_seconds()) // 60
        yield cursor.date(), minutes
        cursor = end


def hours(minutes):
    number = Decimal(minutes) / Decimal(60)
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def report(start, finish, only_total=False):
    total = 0
    rows = []
    for day, minutes in split_days(start, finish):
        total += minutes
        if not only_total:
            rows.append(f"{day}  {minutes} 分钟  {hours(minutes)} 小时")
    rows.append(f"合计  {total} 分钟  {hours(total)} 小时")
    return rows


def main():
    parser = argparse.ArgumentParser(description="按自然日核算工时")
    parser.add_argument("start", type=local_time, help="开始时间")
    parser.add_argument("finish", type=local_time, help="结束时间")
    parser.add_argument("--total", action="store_true", help="仅显示合计")
    args = parser.parse_args()
    try:
        rows = report(args.start, args.finish, args.total)
    except ValueError as exc:
        parser.error(str(exc))
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
