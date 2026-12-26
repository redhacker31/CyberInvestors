"""Optional local NSE trading-holiday calendar. Weekends are always treated as closed."""

import csv
from datetime import date
from threading import RLock


class TradingCalendar:
    """Thread-safe calendar backed by an optional user-maintained holidays.csv file."""

    def __init__(self, path=None):
        self.path = path
        self._lock = RLock()
        self._sig = None
        self._holidays = frozenset()
        self._special_open = frozenset()
        self.issue = ""

    def load(self, path=None):
        target = path or self.path
        if target is None:
            return
        with self._lock:
            self.path = target
            try:
                stat = target.stat()
                sig = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
            except OSError:
                self._sig = None
                self._holidays = frozenset()
                self._special_open = frozenset()
                self.issue = ""
                return
            if sig == self._sig and not self.issue:
                return
            holidays = set()
            special = set()
            try:
                if stat.st_size > 256 * 1024:
                    raise ValueError("holidays.csv exceeds 256 KiB")
                with target.open(encoding="utf-8-sig", newline="") as stream:
                    rows = csv.reader(stream, strict=True)
                    header = [h.strip().lower() for h in (next(rows, None) or [])]
                    if not header or header[0] != "date":
                        raise ValueError("holidays.csv requires a leading date column")
                    for row in rows:
                        if not row or not row[0].strip():
                            continue
                        day = date.fromisoformat(row[0].strip())
                        kind = row[1].strip().lower() if len(row) > 1 else "closed"
                        if kind in ("open", "special"):
                            special.add(day)
                        else:
                            holidays.add(day)
                if holidays & special:
                    raise ValueError("Conflicting holiday and special-session dates")
                self._holidays = frozenset(holidays)
                self._special_open = frozenset(special)
                self._sig = sig
                self.issue = ""
            except (OSError, ValueError, csv.Error):
                self._holidays = frozenset()
                self._special_open = frozenset()
                self._sig = None
                self.issue = "Check holidays.csv format (date,status where status is closed or open)."

    def is_trading_day(self, day):
        if not isinstance(day, date):
            raise TypeError("Expected date")
        with self._lock:
            if day in self._special_open:
                return True
            if day in self._holidays:
                return False
        return day.weekday() < 5

    def holiday_reason(self, day):
        with self._lock:
            if day in self._holidays:
                return "Exchange holiday (from holidays.csv)"
        if day.weekday() >= 5:
            return "Weekend"
        return ""


_DEFAULT = TradingCalendar()


def load_calendar(path):
    _DEFAULT.load(path)
    return _DEFAULT


def is_trading_day(day):
    return _DEFAULT.is_trading_day(day)


def holiday_reason(day):
    return _DEFAULT.holiday_reason(day)
