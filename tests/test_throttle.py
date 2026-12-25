from flighty.providers.throttle import FAILURES_BEFORE_BACKOFF, Throttle


def test_isolated_failures_do_not_block():
    throttle = Throttle(0.0)
    throttle.record_failure()
    throttle.record_success()
    throttle.record_failure()
    assert throttle.seconds_until_ready() == 0


def test_repeated_failures_back_off_and_double():
    throttle = Throttle(0.0)
    for _ in range(FAILURES_BEFORE_BACKOFF):
        throttle.record_failure()
    first_wait = throttle.seconds_until_ready()
    assert 50 < first_wait <= 60
    throttle.record_block()
    assert throttle.seconds_until_ready() > first_wait


def test_reserve_spaces_requests():
    throttle = Throttle(5.0)
    throttle.reserve()
    assert 4.9 < throttle.seconds_until_ready() <= 5.0 * 1.35
