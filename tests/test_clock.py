import time
from datetime import date

from flighty import clock
from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR

T_FROZEN = 4_070_995_200.75
LONGEST_LOCAL_DAY_S = SECONDS_PER_DAY + SECONDS_PER_HOUR


class NewYearsEve(date):
    @classmethod
    def today(cls) -> date:
        return date(2099, 12, 31)


def test_now_is_the_whole_seconds_of_the_system_time(monkeypatch):
    def t_frozen() -> float:
        return T_FROZEN

    monkeypatch.setattr(clock.time, "time", t_frozen)
    assert clock.now() == 4_070_995_200


def test_days_are_counted_from_today_across_the_year_end(monkeypatch):
    monkeypatch.setattr(clock, "date", NewYearsEve)
    assert clock.today() == date(2099, 12, 31)
    assert clock.days_from_today(1) == date(2100, 1, 1)
    assert clock.days_from_today(-31) == date(2099, 11, 30)
    assert clock.days_from_today(0) == clock.today()


def test_the_local_day_starts_at_the_last_midnight():
    t_start = clock.start_of_local_day()
    midnight = time.localtime(t_start)
    current = time.localtime()
    assert (midnight.tm_hour, midnight.tm_min, midnight.tm_sec) == (0, 0, 0)
    assert (midnight.tm_year, midnight.tm_yday) == (current.tm_year, current.tm_yday)
    assert 0 <= clock.now() - t_start < LONGEST_LOCAL_DAY_S


def test_nights_between_two_dates_cross_a_leap_day():
    assert clock.nights_between("2096-02-27", "2096-03-02") == 4
    assert clock.nights_between("2099-02-27", "2099-03-02") == 3
    assert clock.nights_between("2099-03-01", "2099-03-01") == 0


def test_a_day_some_days_later_is_given_as_a_date_string():
    assert clock.days_later("2099-12-30", 3) == "2100-01-02"
    assert clock.days_later("2099-03-01", 0) == "2099-03-01"
    assert clock.days_later("2099-03-01", -1) == "2099-02-28"


def test_a_date_pair_has_an_empty_return_for_a_one_way():
    depart = date(2099, 3, 1)
    assert clock.date_pair(depart, None) == ("2099-03-01", "")
    assert clock.date_pair(depart, 7) == ("2099-03-01", "2099-03-08")
    assert clock.date_pair(depart, 0) == ("2099-03-01", "2099-03-01")
