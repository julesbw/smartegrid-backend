import pytest

from app.services.alerts import create_alert

from app.services.alert_manager import (
    AlertManager,
    generate_alert_id
)


def sample_alert(
    meter="M001",
    timestamp="2026-01-01T10:00:00Z",
    metric="power_w"
):

    return create_alert(
        meter_id=meter,
        timestamp=timestamp,
        metric=metric,
        value=8000,
        threshold=5000
    )


def test_deterministic_alert_id():

    alert = sample_alert()

    assert generate_alert_id(alert) == (
        generate_alert_id(alert.copy())
    )


def test_different_meters():

    first = sample_alert(meter="M001")

    second = sample_alert(meter="M002")

    assert generate_alert_id(first) != (
        generate_alert_id(second)
    )


def test_duplicate_alert():

    manager = AlertManager()

    alert = sample_alert()

    assert manager.process_alert(alert) is not None

    assert manager.process_alert(alert) is None


def test_first_notification():

    manager = AlertManager()

    result = manager.process_alert(
        sample_alert()
    )

    assert result["notification_required"] is True


def test_cooldown():

    manager = AlertManager(
        cooldown_minutes=30
    )

    manager.process_alert(sample_alert())

    second = sample_alert(
        timestamp="2026-01-01T10:15:00Z"
    )

    result = manager.process_alert(second)

    assert result["notification_required"] is False


def test_cooldown_expired():

    manager = AlertManager(
        cooldown_minutes=30
    )

    manager.process_alert(sample_alert())

    second = sample_alert(
        timestamp="2026-01-01T10:30:00Z"
    )

    result = manager.process_alert(second)

    assert result["notification_required"] is True


def test_independent_meters():

    manager = AlertManager()

    manager.process_alert(
        sample_alert(meter="M001")
    )

    result = manager.process_alert(
        sample_alert(meter="M002")
    )

    assert result["notification_required"] is True


def test_independent_metrics():

    manager = AlertManager()

    manager.process_alert(
        sample_alert(metric="power_w")
    )

    result = manager.process_alert(
        sample_alert(metric="energy_kwh")
    )

    assert result["notification_required"] is True


def test_invalid_cooldown():

    with pytest.raises(ValueError):

        AlertManager(cooldown_minutes=-1)


def test_alert_management_summary():

    manager = AlertManager(
        cooldown_minutes=30
    )

    alerts = [
        sample_alert(),
        sample_alert(
            timestamp="2026-01-01T10:15:00Z"
        ),
        sample_alert(
            timestamp="2026-01-01T10:30:00Z"
        )
    ]

    manager.process_alerts(alerts)

    assert manager.get_summary() == {
        "unique_alerts": 3,
        "notifications_required": 2,
        "suppressed_notifications": 1
    }
