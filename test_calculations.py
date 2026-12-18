if __name__ == "__main__":
    import pandas as pd

    from app.services.energy import calculate_energy_summary
    from app.services.cost import calculate_cost_summary

    df = pd.read_csv("data/energy_readings_7d.csv")

    from app.services.validation import prepare_readings

    required_columns = [
        "meter_id",
        "timestamp",
        "tariff_band",
        "energy_kwh",
        "power_w",
        "grid_import_kwh",
        "grid_export_kwh",
        "solar_generation_kwh",
        "battery_charge_kwh",
        "battery_discharge_kwh",
        "tariff_rate_eur_per_kwh",
        "grid_emissions_kg_co2e"
    ]

    numeric_columns = [
        "energy_kwh",
        "power_w",
        "grid_import_kwh",
        "grid_export_kwh",
        "solar_generation_kwh",
        "battery_charge_kwh",
        "battery_discharge_kwh",
        "tariff_rate_eur_per_kwh",
        "grid_emissions_kg_co2e"
    ]

    validated_data = prepare_readings(
        data=df,
        required_columns=required_columns,
        numeric_columns=numeric_columns,
        require_validation=False
    )

    energy_summary = calculate_energy_summary(validated_data)

    print("\n--- SMART EGRID ENERGY SUMMARY ---\n")

    for key, value in energy_summary.items():
        print(f"{key}: {value:.4f} kWh")

    cost_summary = calculate_cost_summary(
        validated_data,
        use_dataset_tariffs=True
    )

    print("\n--- SMART EGRID COST SUMMARY ---\n")

    for key, value in cost_summary.items():

        if key.endswith("_kwh"):
            print(f"{key}: {value:.4f} kWh")

        elif key.endswith("_percentage"):
            print(f"{key}: {value:.2f} %")

        else:
            print(f"{key}: {value:.2f} EUR")

    from app.services.variance import compare_periods

    variance_data = validated_data.copy()

    variance_data["timestamp"] = pd.to_datetime(
        variance_data["timestamp"]
    )

    # Select previous period
    previous_data = variance_data[
        (variance_data["timestamp"] >= "2026-01-05") &
        (variance_data["timestamp"] < "2026-01-06")
    ]

    # Select current period
    current_data = variance_data[
        (variance_data["timestamp"] >= "2026-01-06") &
        (variance_data["timestamp"] < "2026-01-07")
    ]

    print("\n--- PERIOD COMPARISON ---")

    print(f"Previous readings: {len(previous_data)}")
    print(f"Current readings: {len(current_data)}")

    variance_summary = compare_periods(
        current_data,
        previous_data
    )

    print("\n--- SMART EGRID VARIANCE SUMMARY ---")

    for metric, result in variance_summary.items():

        print(f"\n{metric.upper()}")

        print(
            f"Previous value: "
            f"{result['previous_value']:.4f}"
        )

        print(
            f"Current value: "
            f"{result['current_value']:.4f}"
        )

        print(
            f"Absolute variance: "
            f"{result['absolute_variance']:.4f}"
        )

        percentage = result["percentage_variance"]

        if percentage is None:
            print("Percentage variance: N/A")
        else:
            print(f"Percentage variance: {percentage:.2f}%")

        print(f"Trend: {result['trend']}")

    print("\n--- DATA VALIDATION SUMMARY ---\n")

    print(f"Original readings: {len(df)}")

    print(f"Validated readings: {len(validated_data)}")

    print(
        f"Excluded readings: "
        f"{len(df) - len(validated_data)}"
    )

    print("Data validation successful")

    from app.services.alert_manager import AlertManager

    from app.services.alerts import detect_alerts

    alert_data = validated_data.copy()

    alert_data["grid_cost_eur"] = (
        alert_data["grid_import_kwh"] *
        alert_data["tariff_rate_eur_per_kwh"]
    )

    thresholds = {
        "energy_kwh": 2.0,
        "power_w": 5000,
        "grid_cost_eur": 0.50,
        "grid_emissions_kg_co2e": 0.10
    }

    alerts = detect_alerts(
        alert_data,
        thresholds
    )

    manager = AlertManager(
        cooldown_minutes=30
    )

    # Process historical alerts
    processed_alerts = manager.process_alerts(
        alerts
    )

    print("\n--- ALERT MANAGEMENT SUMMARY ---")

    print(f"Original alerts: {len(alerts)}")

    for key, value in manager.get_summary().items():

        print(f"{key}: {value}")

    # Simulate duplicate MQTT messages
    duplicate_results = manager.process_alerts(
        alerts
    )

    print("\n--- DUPLICATE DETECTION TEST ---")

    print(
        f"New alerts after repeated data: "
        f"{len(duplicate_results)}"
    )

    print("\n--- FIRST NOTIFICATION ---")

    notifications = manager.get_notifications()

    if notifications:

        print(notifications[0])
