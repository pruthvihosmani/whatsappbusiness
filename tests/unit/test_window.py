from datetime import UTC, datetime, timedelta

import pytest

from app.archive.window import WINDOW_DURATION, WindowState, compute_expiry, is_open, window_state

pytestmark = pytest.mark.unit

T0 = datetime(2026, 7, 8, 12, 0, 0, tzinfo=UTC)


def test_expiry_is_exactly_24h_after_inbound() -> None:
    assert compute_expiry(T0) == T0 + timedelta(hours=24)
    assert timedelta(hours=24) == WINDOW_DURATION


def test_no_inbound_ever_means_closed() -> None:
    assert window_state(None, now=T0) is WindowState.CLOSED
    assert not is_open(None, now=T0)


def test_open_strictly_before_expiry() -> None:
    expires = compute_expiry(T0)
    assert is_open(expires, now=expires - timedelta(seconds=1))
    assert is_open(expires, now=T0)


def test_closed_at_exact_expiry_boundary() -> None:
    """Fail closed: at expires_at the window is already CLOSED (no grace)."""
    expires = compute_expiry(T0)
    assert window_state(expires, now=expires) is WindowState.CLOSED
    assert window_state(expires, now=expires + timedelta(seconds=1)) is WindowState.CLOSED
