# =============================================================================
# Global Market Relay Pulse - 时区工具 (Task 2.1)
# =============================================================================
"""时区转换工具。

规范（technologyArchitecture.md 第 5 节）：
- 全局强制使用 pytz；任何 datetime.now() 裸调用视为 bug
- Provider 层负责把源头时区转换为 UTC 后再写入统一 Schema
- 展示层负责把 UTC 转换为本地时区（仅 viz 层允许）

约定：
- naive datetime 视为 source_tz 的本地时间（如 akshare 返回的日期字符串解析结果）
- 转换函数不修改输入对象，返回新 datetime
"""
from datetime import datetime

import pytz

_UTC = pytz.UTC


def to_utc(dt: datetime, source_tz: str = "Asia/Shanghai") -> datetime:
    """把任意 datetime 转换为 UTC。

    Args:
        dt: 带时区或 naive 的 datetime（naive 视为 source_tz 本地时间）
        source_tz: 源时区 IANA 名称，如 "Asia/Shanghai" / "America/New_York"

    Returns:
        UTC 时区的 datetime（tzinfo == pytz.UTC）
    """
    tz = pytz.timezone(source_tz)
    if dt.tzinfo is None:
        dt = tz.localize(dt)
    else:
        dt = dt.astimezone(tz)
    return dt.astimezone(_UTC)


def from_utc(dt: datetime, target_tz: str = "Asia/Shanghai") -> datetime:
    """把 UTC datetime 转换为指定时区的本地时间。

    Args:
        dt: 任意 datetime（内部统一先转 UTC 再转目标时区，幂等）
        target_tz: 目标时区 IANA 名称

    Returns:
        目标时区的 datetime
    """
    if dt.tzinfo is None:
        # naive 视为 UTC（数据层约定：无时区即 UTC）
        dt = _UTC.localize(dt)
    else:
        dt = dt.astimezone(_UTC)
    return dt.astimezone(pytz.timezone(target_tz))


def is_utc(dt: datetime) -> bool:
    """判断 datetime 是否为 UTC（时区偏移为 0 且 aware）。"""
    if dt.tzinfo is None:
        return False
    return dt.utcoffset().total_seconds() == 0
