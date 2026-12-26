"""Weekly boundaries are always defined in Beijing time, including queued jobs."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

BEIJING = ZoneInfo("Asia/Shanghai")


def previous_week(now=None):
    local = timezone.localtime(now or timezone.now(), BEIJING)
    end = (local - timedelta(days=local.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return end - timedelta(days=7), end


def issue_period(week_start=None, now=None, *, allow_current=False):
    if week_start is None:
        return previous_week(now)
    try:
        day = date.fromisoformat(str(week_start))
    except (ValueError, TypeError):
        raise ValueError("周刊开始日期须为 YYYY-MM-DD。") from None
    if day.weekday() != 0:
        raise ValueError("请选择星期一作为周刊开始日期。")
    start = datetime.combine(day, time.min, tzinfo=BEIJING)
    end = start + timedelta(days=7)
    current_start = previous_week(now)[1]
    if end > current_start and not (allow_current and start == current_start):
        raise ValueError("只能汇总已经结束的自然周，不能生成本周或未来周刊。")
    return start, end


def run_period(run):
    """Freeze the editorial cutoff at enqueue time, even when execution is delayed."""
    start, end = issue_period(
        run.params.get("week_start"), now=run.created_at,
        allow_current=run.params.get("allow_current_week", False),
    )
    return start, end, min(end, run.created_at)
