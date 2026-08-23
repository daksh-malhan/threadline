import random
import pytest
from igdc.core.pacing import Pacer, AdaptiveSchedule, Backoff, SendCap

class FakeClock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def advance(self, seconds): self.t += seconds

def test_pacer_sleeps_the_remaining_gap():
    clock, slept = FakeClock(), []
    p = Pacer(min_gap=1.2, jitter=0.0, rng=random.Random(0), clock=clock, sleep=slept.append)
    p.wait()                      # first call never waits
    assert slept == []
    clock.advance(0.2)
    p.wait()
    assert slept and 0.9 < slept[-1] <= 1.0

def test_pacer_does_not_sleep_when_gap_already_elapsed():
    clock, slept = FakeClock(), []
    p = Pacer(min_gap=1.2, jitter=0.0, rng=random.Random(0), clock=clock, sleep=slept.append)
    p.wait()
    clock.advance(5.0)
    p.wait()
    assert slept == []

def test_adaptive_schedule_is_fast_inside_the_active_window():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(0))
    assert 8 <= s.next_delay(now=1000, last_activity=900) <= 12

def test_adaptive_schedule_is_slow_when_idle():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(0))
    assert 90 <= s.next_delay(now=2000, last_activity=900) <= 150

def test_adaptive_schedule_never_returns_the_same_value_twice():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(1))
    delays = {s.next_delay(now=1000, last_activity=990) for _ in range(20)}
    assert len(delays) > 1, "fixed-interval polling is a bot signal — must be jittered"

def test_backoff_grows_then_caps_then_resets():
    b = Backoff(base=60, factor=2, cap=300)
    assert [b.next_delay() for _ in range(5)] == [60, 120, 240, 300, 300]
    b.reset()
    assert b.next_delay() == 60

def test_send_cap_blocks_after_the_hourly_limit():
    clock = FakeClock()
    cap = SendCap(per_hour=2, new_convos_per_day=1, clock=clock)
    for _ in range(2):
        assert cap.allow_send() is True
        cap.record_send()
    assert cap.allow_send() is False
    clock.advance(3601)
    assert cap.allow_send() is True

def test_new_conversation_cap_is_daily():
    clock = FakeClock()
    cap = SendCap(per_hour=100, new_convos_per_day=1, clock=clock)
    assert cap.allow_new_convo() is True
    cap.record_new_convo()
    assert cap.allow_new_convo() is False
    clock.advance(86401)
    assert cap.allow_new_convo() is True
