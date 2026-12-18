
import hashlib
import json
from app.services.validation import finite_number

import pandas as pd


def generate_alert_id(alert: dict) -> str:

    return _identity(alert, _utc(alert["timestamp"]))


def _utc(value):
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise ValueError("Invalid alert timestamp")
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def _identity(alert, timestamp):
    identity = [
        str(alert["meter_id"]),
        timestamp.isoformat(),
        str(alert["metric"])
    ]

    encoded_identity = json.dumps(
        identity,
        separators=(",", ":")
    ).encode("utf-8")

    return hashlib.sha256(
        encoded_identity
    ).hexdigest()


class AlertManager:

    def __init__(
        self,
        cooldown_minutes: float = 30
    ):

        if (
            not finite_number(cooldown_minutes)
            or cooldown_minutes < 0
        ):
            raise ValueError("Invalid cooldown period")

        self.cooldown = pd.Timedelta(
            minutes=cooldown_minutes
        )

        self.seen_alerts = set()

        self.last_notifications = {}

        self.alerts = {}


    def process_alert(
        self,
        alert: dict
    ) -> dict | None:

        timestamp = _utc(alert["timestamp"])
        alert_id = _identity(alert, timestamp)

        # Ignore exact duplicate events
        if alert_id in self.seen_alerts:
            return None

        key = (
            alert["meter_id"],
            alert["metric"]
        )

        last_notification = (
            self.last_notifications.get(key)
        )

        # Store unique alert event
        result = alert.copy()

        result["alert_id"] = alert_id
        result["timestamp"] = timestamp.isoformat()

        self.seen_alerts.add(alert_id)

        # Decide whether a notification should be sent
        if last_notification is None:

            notify = True

        else:

            elapsed = timestamp - last_notification

            notify = elapsed >= self.cooldown

        result["notification_sent"] = False
        result["notification_required"] = bool(notify)

        if notify:

            self.last_notifications[key] = timestamp

        self.alerts[alert_id] = result.copy()

        return result


    def process_alerts(
        self,
        alerts: list
    ) -> list:

        sorted_alerts = sorted(
            alerts,
            key=lambda alert: _utc(alert["timestamp"])
        )

        results = []

        for alert in sorted_alerts:

            result = self.process_alert(alert)

            if result is not None:

                results.append(result)

        return results


    def get_alerts(self) -> list:

        return [
            alert.copy()
            for alert in self.alerts.values()
        ]


    def get_notifications(self) -> list:

        return [
            alert.copy()
            for alert in self.alerts.values()
            if alert["notification_required"]
        ]


    def get_summary(self) -> dict:

        total = len(self.alerts)

        notifications = len(
            self.get_notifications()
        )

        return {
            "unique_alerts": total,
            "notifications_required": notifications,
            "suppressed_notifications": (
                total - notifications
            )
        }
