"""Task 2.1: 时区工具单元测试（含 DST 切换日期）。"""
from datetime import datetime

import pytest

from src.sync.time_utils import from_utc, is_utc, to_utc


class TestToUtc:
    def test_naive_datetime_treated_as_source_tz(self):
        """naive datetime 视为 Asia/Shanghai 本地时间转 UTC（东八区 -8h）。"""
        dt = datetime(2024, 1, 15, 9, 30)  # naive
        utc = to_utc(dt, "Asia/Shanghai")
        assert utc.tzinfo is not None
        assert utc.hour == 1  # 09:30 - 8h = 01:30
        assert utc.utcoffset().total_seconds() == 0

    def test_aware_datetime_converted(self):
        """带时区 datetime 正确转换。"""
        from datetime import timezone

        dt = datetime(2024, 1, 15, 9, 30, tzinfo=timezone.utc)
        utc = to_utc(dt, "Asia/Shanghai")
        assert utc == datetime(2024, 1, 15, 9, 30, tzinfo=timezone.utc)

    def test_new_york_winter_to_utc(self):
        """纽约冬令时（UTC-5）：16:30 EST = 21:30 UTC。"""
        dt = datetime(2024, 1, 15, 16, 30)  # EST
        utc = to_utc(dt, "America/New_York")
        assert utc.hour == 21

    def test_new_york_summer_to_utc(self):
        """纽约夏令时（UTC-4）：16:30 EDT = 20:30 UTC。"""
        dt = datetime(2024, 7, 15, 16, 30)  # EDT
        utc = to_utc(dt, "America/New_York")
        assert utc.hour == 20


class TestDstBoundaries:
    """DST 切换日期的转换测试（developPlan Task 2.1 验收标准）。"""

    def test_dst_start_spring_forward(self):
        """2024-03-10 02:00 EST -> EDT（时钟前拨 1 小时）。

        切换日当天 03:00 EDT = 07:00 UTC（UTC-4）。
        """
        dt = datetime(2024, 3, 10, 3, 0)  # 已处于 EDT
        utc = to_utc(dt, "America/New_York")
        assert utc.hour == 7  # 03:00 - (-4) = 07:00 UTC

    def test_dst_end_fall_back(self):
        """2024-11-03 02:00 EDT -> EST（时钟后拨 1 小时）。

        切换日当天 01:30 是 EST（重复小时的第一遍）：01:30 EST = 06:30 UTC。
        """
        dt = datetime(2024, 11, 3, 1, 30)  # EST（fall back 后的第一遍 01:30）
        utc = to_utc(dt, "America/New_York")
        assert utc.hour == 6  # 01:30 - (-5) = 06:30 UTC

    def test_round_trip_across_dst(self):
        """跨 DST 边界的往返转换一致（比较 localize 后的本地时间）。"""
        import pytz

        ny = pytz.timezone("America/New_York")
        for local in [
            datetime(2024, 3, 9, 12, 0),   # DST 前
            datetime(2024, 3, 11, 12, 0),  # DST 后
            datetime(2024, 11, 2, 12, 0),  # fall back 前
            datetime(2024, 11, 4, 12, 0),  # fall back 后
        ]:
            utc = to_utc(local, "America/New_York")
            back = from_utc(utc, "America/New_York")
            assert back == ny.localize(local), f"round trip failed for {local}"


class TestFromUtc:
    def test_utc_to_shanghai(self):
        """UTC -> Asia/Shanghai（+8h）。"""
        from datetime import timezone

        utc = datetime(2024, 1, 15, 1, 30, tzinfo=timezone.utc)
        local = from_utc(utc, "Asia/Shanghai")
        assert local.hour == 9

    def test_naive_input_treated_as_utc(self):
        """naive 输入视为 UTC（数据层约定）。"""
        local = from_utc(datetime(2024, 1, 15, 1, 30), "Asia/Shanghai")
        assert local.hour == 9

    def test_does_not_modify_input(self):
        """转换不修改输入对象。"""
        from datetime import timezone

        utc = datetime(2024, 1, 15, 1, 30, tzinfo=timezone.utc)
        original = utc
        from_utc(utc, "Asia/Shanghai")
        assert utc == original


class TestIsUtc:
    def test_utc_aware_true(self):
        from datetime import timezone

        assert is_utc(datetime(2024, 1, 1, tzinfo=timezone.utc)) is True

    def test_other_tz_false(self):
        """非 UTC 时区返回 False。"""
        import pytz

        dt = datetime(2024, 1, 1, tzinfo=pytz.timezone("Asia/Shanghai"))
        assert is_utc(dt) is False

    def test_converted_to_utc_is_true(self):
        """to_utc 的结果就是 UTC，is_utc 应为 True。"""
        assert is_utc(to_utc(datetime(2024, 1, 1), "Asia/Shanghai")) is True

    def test_naive_false(self):
        assert is_utc(datetime(2024, 1, 1)) is False
