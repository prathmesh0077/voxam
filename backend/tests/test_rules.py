from voxam.exam import next_phase
from voxam.providers import retry_after_ms


def test_passing_before_checkpoint_does_not_end_initial_window():
    assert next_phase("IN_PROGRESS", 419000, 80, 50, 420, 720) == "IN_PROGRESS"


def test_deadlines_and_extension_threshold():
    assert next_phase("IN_PROGRESS", 420000, 50, 50, 420, 720) == "EVALUATED"
    assert next_phase("IN_PROGRESS", 420000, 42, 50, 420, 720) == "EXTENDED"
    assert next_phase("EXTENDED", 450000, 50, 50, 420, 720) == "EVALUATED"
    assert next_phase("EXTENDED", 720000, 42, 50, 420, 720) == "EVALUATED"


def test_provider_retry_after():
    assert retry_after_ms(None) == 15000
    assert retry_after_ms("0") == 1000
    assert retry_after_ms("2.5001") == 2501
    assert retry_after_ms("999999") == 86400000
