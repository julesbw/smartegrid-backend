
import pandas as pd

df = pd.read_csv("data/energy_readings_7d.csv")

print("\n--- DATASET DIMENSIONS ---")
print(df.shape)

print("\n--- COLUMN NAMES ---")
print(df.columns.tolist())

print("\n--- FIRST 5 READINGS ---")
print(df.head())

print("\n--- DATA TYPES ---")
print(df.dtypes)

print("\n--- MISSING VALUES ---")
print(df.isnull().sum())

print("\n--- STATISTICAL SUMMARY ---")
print(df.describe())


print("\n--- CARBON EMISSION FACTOR ---")

carbon_data = df[df["grid_import_kwh"] > 0].copy()

carbon_data["emission_factor"] = (
    carbon_data["grid_emissions_kg_co2e"] /
    carbon_data["grid_import_kwh"]
)

print(carbon_data["emission_factor"].describe())

print("\n--- MOST COMMON EMISSION FACTORS ---")

print(
    carbon_data["emission_factor"]
    .round(3)
    .value_counts()
    .head(10)
)

print("\n--- TOTAL REFERENCE EMISSIONS ---")

print(df["grid_emissions_kg_co2e"].sum())


print("\n--- TARIFF BANDS ---")

print(df["tariff_band"].value_counts())


print("\n--- TARIFF RATES ---")

print(
    df.groupby("tariff_band")[
        "tariff_rate_eur_per_kwh"
    ].unique()
)


print("\n--- TARIFF SCHEDULE ---")

tariff_data = df.copy()

tariff_data["hour"] = pd.to_datetime(
    tariff_data["timestamp"]
).dt.hour

print(
    pd.crosstab(
        tariff_data["hour"],
        tariff_data["tariff_band"]
    )
)


print("\n--- REFERENCE COST ---")

print(df["estimated_cost_eur"].sum())


print("\n--- COST BASED ON GRID IMPORT ---")

print(
    (
        df["grid_import_kwh"] *
        df["tariff_rate_eur_per_kwh"]
    ).sum()
)


print("\n--- COST BASED ON TOTAL CONSUMPTION ---")

print(
    (
        df["energy_kwh"] *
        df["tariff_rate_eur_per_kwh"]
    ).sum()
)
