
import pandas as pd
import pytest

from app.services.alerts import (
    check_threshold,
    calculate_exceedance,
    classify_severity,
    create_alert,
    detect_alerts,
    calculate_alert_summary
)


@pytest.fixture
def sample_data():
    return pd.DataFrame({
        "meter_id": [
            "M001", "M002", "M003",
            "M004", "M005", "M006"
        ],
        "timestamp": [
            "2026-01-01T10:00:00Z"
        ] * 6,
        "power_w": [
            3000, 5000, 5500,
            6500, 8000, 10000
        ],
        "is_valid": [
            True, True, True,
            True, True, False
        ]
    })


def test_below_threshold():
    assert check_threshold(3000, 5000) is False


def test_equal_threshold():
    assert check_threshold(5000, 5000) is False


def test_above_threshold():
    assert check_threshold(6000, 5000) is True


def test_zero_threshold():
    with pytest.raises(ValueError):
        check_threshold(5000, 0)


def test_negative_threshold():
    with pytest.raises(ValueError):
        check_threshold(5000, -100)


def test_invalid_measured_value():
    with pytest.raises(ValueError):
        check_threshold(float("nan"), 5000)


def test_calculate_exceedance():
    result = calculate_exceedance(6500, 5000)

    assert result == pytest.approx(30)


def test_no_exceedance():
    assert calculate_exceedance(3000, 5000) == 0


def test_low_severity():
    assert classify_severity(10) == "low"


def test_medium_severity():
    assert classify_severity(30) == "medium"


def test_high_severity():
    assert classify_severity(60) == "high"


def test_medium_severity_boundary():
    assert classify_severity(20) == "medium"


def test_high_severity_boundary():
    assert classify_severity(50) == "high"


def test_create_alert():
    alert = create_alert(
        meter_id="M001",
        timestamp="2026-01-01T10:00:00Z",
        metric="power_w",
        value=8000,
        threshold=5000
    )

    assert alert["meter_id"] == "M001"
    assert alert["metric"] == "power_w"
    assert alert["alert_type"] == "high_power_w"
    assert alert["severity"] == "high"
    assert alert["status"] == "unread"
    assert alert["measured_value"] == 8000
    assert alert["threshold"] == 5000

    assert alert["exceedance_percentage"] == (
        pytest.approx(60)
    )


def test_create_no_alert():
    alert = create_alert(
        meter_id="M001",
        timestamp="2026-01-01T10:00:00Z",
        metric="power_w",
        value=3000,
        threshold=5000
    )

    assert alert is None


def test_detect_alerts(sample_data):
    thresholds = {"power_w": 5000}

    alerts = detect_alerts(
        sample_data,
        thresholds
    )

    assert len(alerts) == 3


def test_invalid_readings(sample_data):
    alerts = detect_alerts(
        sample_data,
        {"power_w": 5000}
    )

    meter_ids = [
        alert["meter_id"]
        for alert in alerts
    ]

    assert "M006" not in meter_ids


def test_unknown_metric(sample_data):
    with pytest.raises(ValueError):
        detect_alerts(
            sample_data,
            {"unknown_metric": 5000}
        )


def test_alert_summary(sample_data):
    alerts = detect_alerts(
        sample_data,
        {"power_w": 5000}
    )

    result = calculate_alert_summary(alerts)

    expected = {
        "total_alerts": 3,
        "low_severity": 1,
        "medium_severity": 1,
        "high_severity": 1
    }

    assert result == expected


def test_empty_alert_summary():
    result = calculate_alert_summary([])

    assert result == {
        "total_alerts": 0,
        "low_severity": 0,
        "medium_severity": 0,
        "high_severity": 0
    }
