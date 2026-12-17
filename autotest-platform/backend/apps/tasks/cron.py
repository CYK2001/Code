"""极简 5 段 Cron 解析：分 时 日 月 周（周：0-7，0/7 为周日）。

支持 *、*/n、a、a-b、a-b/n、逗号列表。
"""

FIELD_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def _parse_field(expr, lo, hi):
    expr = str(expr).strip()
    if not expr:
        return None
    values = set()
    for part in expr.split(','):
        part = part.strip()
        if not part:
            return None
        step = 1
        if '/' in part:
            base, step_str = part.split('/', 1)
            if not step_str.isdigit() or int(step_str) == 0:
                return None
            step = int(step_str)
        else:
            base = part
        if base == '*':
            start, end = lo, hi
        elif '-' in base:
            a, b = base.split('-', 1)
            if not (a.isdigit() and b.isdigit()):
                return None
            start, end = int(a), int(b)
            if start > end or start < lo or end > hi:
                return None
        elif base.isdigit():
            start = end = int(base)
            if start < lo or start > hi:
                return None
            if step > 1:
                end = hi
        else:
            return None
        values.update(range(start, end + 1, step))
    return values


def validate_cron(expr):
    parts = str(expr or '').split()
    if len(parts) != 5:
        return False
    for part, (lo, hi) in zip(parts, FIELD_RANGES):
        try:
            vals = _parse_field(part, lo, hi)
        except ValueError:
            return False
        if vals is None:
            return False
    return True


def cron_match(expr, dt):
    parts = str(expr or '').split()
    if len(parts) != 5:
        return False
    minute, hour, day, month, weekday = parts
    try:
        m = _parse_field(minute, 0, 59)
        h = _parse_field(hour, 0, 23)
        d = _parse_field(day, 1, 31)
        mo = _parse_field(month, 1, 12)
        w = _parse_field(weekday, 0, 7)
    except ValueError:
        return False
    if None in (m, h, d, mo, w):
        return False
    wd = dt.isoweekday() % 7  # Python: Mon=1..Sun=7 -> cron Sun=0..Sat=6
    w = {0 if x == 7 else x for x in w}
    day_ok = d.__contains__(dt.day)
    weekday_ok = wd in w
    # 日与周同时被指定时按标准 cron 取或
    if day != '*' and weekday != '*':
        day_match = day_ok or weekday_ok
    else:
        day_match = day_ok and weekday_ok
    return dt.minute in m and dt.hour in h and day_match and dt.month in mo
