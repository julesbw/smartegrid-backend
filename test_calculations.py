
import pandas as pd

from app.services.energy import calculate_energy_summary
from app.services.cost import calculate_cost_summary


df = pd.read_csv("data/energy_readings_7d.csv")

energy_summary = calculate_energy_summary(df)

print("\n--- SMART EGRID ENERGY SUMMARY ---\n")

for key, value in energy_summary.items():
    print(f"{key}: {value:.4f} kWh")


cost_summary = calculate_cost_summary(df)

print("\n--- SMART EGRID COST SUMMARY ---\n")


cost_summary = calculate_cost_summary(
    df,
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


variance_data = df.copy()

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
