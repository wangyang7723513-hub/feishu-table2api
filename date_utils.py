"""
日期工具函数模块
处理各种日期计算：昨日、日环比、周环比、同比、月同比、年同比
"""

from datetime import datetime, timedelta, date, timezone
import calendar

# 中国标准时间 UTC+8
CST = timezone(timedelta(hours=8))


def get_today() -> date:
    """获取今日日期（中国时区）"""
    return datetime.now(CST).date()


def get_yesterday(base_date: date = None) -> date:
    """获取昨日日期"""
    if base_date is None:
        base_date = get_today()
    return base_date - timedelta(days=1)


def get_dod_date(yesterday: date) -> date:
    """日环比：前天（昨日 - 1天）"""
    return yesterday - timedelta(days=1)


def get_wow_date(yesterday: date) -> date:
    """周环比：上周同日（昨日 - 7天）"""
    return yesterday - timedelta(days=7)


def get_yoy_date(yesterday: date, offset: int = -364) -> date:
    """
    同比日期：基于偏移量计算
    默认 -364天 = 52周，确保同星期几比较
    例：2026-03-23(周一) → offset=-364 → 2025-03-24(周一)
    """
    return yesterday + timedelta(days=offset)


def get_mom_periods(yesterday: date) -> dict:
    """
    月同比日期区间
    当期：本月1日 ~ 昨日
    同比：去年同月1日 ~ 保持天数一致（天数不足则取整月）

    示例：昨日=2026-03-23
      当期: 2026-03-01 ~ 2026-03-23 (23天)
      同比: 2025-03-01 ~ 2025-03-23 (23天)
    """
    current_start = yesterday.replace(day=1)
    current_end = yesterday
    current_days = (current_end - current_start).days + 1

    compare_year = yesterday.year - 1
    compare_month = yesterday.month
    compare_start = date(compare_year, compare_month, 1)

    # 去年该月最后一天
    last_day = calendar.monthrange(compare_year, compare_month)[1]

    # 同比结束日 = 同比起始日 + 相同天数，不超过月末
    compare_end_candidate = compare_start + timedelta(days=current_days - 1)
    compare_end = min(
        compare_end_candidate,
        date(compare_year, compare_month, last_day)
    )

    return {
        "current": {"start": current_start, "end": current_end},
        "comparison": {"start": compare_start, "end": compare_end}
    }


def get_ytd_periods(yesterday: date) -> dict:
    """
    年累计同比日期区间
    当期：本年1月1日 ~ 昨日
    同比：去年1月1日 ~ 去年的昨日对应日期

    示例：昨日=2026-03-23
      当期: 2026-01-01 ~ 2026-03-23
      同比: 2025-01-01 ~ 2025-03-23
    """
    current_start = date(yesterday.year, 1, 1)
    current_end = yesterday

    compare_start = date(yesterday.year - 1, 1, 1)
    # 处理闰年2月29日边界
    try:
        compare_end = date(yesterday.year - 1, yesterday.month, yesterday.day)
    except ValueError:
        # 当前是闰年2月29日，去年2月只有28天
        compare_end = date(yesterday.year - 1, yesterday.month, 28)

    return {
        "current": {"start": current_start, "end": current_end},
        "comparison": {"start": compare_start, "end": compare_end}
    }


def date_to_timestamp_ms(d: date, end_of_day: bool = False) -> int:
    """
    日期转毫秒时间戳（中国时区）
    end_of_day=True 时返回当天 23:59:59.999 的时间戳
    """
    if end_of_day:
        dt = datetime(d.year, d.month, d.day, 23, 59, 59, 999000, tzinfo=CST)
    else:
        dt = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=CST)
    return int(dt.timestamp() * 1000)
