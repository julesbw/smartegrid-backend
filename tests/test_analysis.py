import asyncio

import httpx
import pandas as pd
import pytest

from app.api.dependencies import get_telemetry_repository, get_meter_repository
from app.main import app
from app.repositories.telemetry_repository import InMemoryTelemetryRepository
from app.schemas.telemetry import TelemetryReading
from app.services.alerts import detect_alerts
from app.services.analysis import analyze
from app.services.carbon import calculate_carbon_emissions
from app.services.cost import calculate_cost_summary
from app.services.energy import calculate_total_energy
from app.services.reports import generate_report_summary
from app.services.telemetry_service import TelemetryService
from app.services.variance import calculate_percentage_variance
from simulator.meter import VirtualMeter


@pytest.fixture
def rows():
    return pd.read_csv("data/energy_readings_7d.csv", parse_dates=["timestamp"])


def test_reconstructed_six_kwh():
    data = pd.DataFrame({
        "timestamp": ["2026-01-05T16:00Z", "2026-01-05T20:00+01:00", "bad"],
        "meter_id": ["M001"] * 3,
        "energy_kwh": [4, 2, 99], "grid_import_kwh": [4, 2, 99],
        "grid_export_kwh": [0, 0, 0], "is_valid": [True, True, False],
    })
    total = calculate_total_energy(data)
    costs = calculate_cost_summary(data, use_dataset_tariffs=False, peak_rate=.30,
                                   off_peak_rate=.20, peak_start=17, peak_end=20)
    assert total == 6
    assert costs["peak_energy_kwh"] == 4
    assert costs["total_cost_eur"] == pytest.approx(1.60)
    assert calculate_carbon_emissions(data, .20) == pytest.approx(1.20)
    assert calculate_percentage_variance(total, 5) == 20
    assert [a["measured_value"] for a in detect_alerts(data, {"energy_kwh": 2})] == [4]


def test_meter_identity_and_reports(rows):
    sample = rows.groupby("meter_id").head(1)
    repeated = pd.concat([sample, sample])
    result = analyze(repeated)
    assert result["reading_count"] == 10
    assert sum(result["energy_by_meter_kwh"].values()) == pytest.approx(sample.energy_kwh.sum())
    assert result["recommendations"] == []
    report = generate_report_summary(repeated, "2026-01-01", "2026-01-01")
    assert report["metadata"]["total_readings"] == 10
    repeated.iloc[0, repeated.columns.get_loc("energy_kwh")] = 10
    with pytest.raises(ValueError, match="Conflicting"):
        analyze(repeated)


@pytest.mark.parametrize("value", [float("inf"), float("nan"), -1])
def test_bad_energy(rows, value):
    with pytest.raises(ValueError):
        calculate_total_energy(rows.head(1).assign(energy_kwh=value))


def test_empty(rows):
    with pytest.raises(ValueError, match="No readings"):
        analyze(rows.head(0))


def test_api(rows):
    async def exercise():
        repo = InMemoryTelemetryRepository()
        service = TelemetryService(repo, get_meter_repository())
        app.dependency_overrides[get_telemetry_repository] = lambda: repo
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test") as client:
            url = "/api/v1/analysis"
            assert (await client.get(url)).status_code == 404
            assert (await client.get(url + "?meter_id=unknown")).status_code == 404
            assert (await client.get(url + "?start=2026-01-01T00:00Z")).status_code == 400
            assert (await client.get(url + "?source=unknown")).status_code == 422
            demo = (await client.get(url + "?source=demo")).json()
            assert demo["reading_count"] == 6720
            assert demo["anomaly_count"] > 0
            assert demo["recommendations"]
            assert (await client.get("/api/v1/dashboard")).status_code == 200
            row = rows[rows.power_w > 5000].head(1)
            meter = row.meter_id.iloc[0]
            payload = VirtualMeter(meter, row).next_reading()
            reading = TelemetryReading.model_validate(payload)
            await service.ingest(reading)
            assert await service.ingest(reading) is None
            live = (await client.get(url, params={"meter_id": meter})).json()
            assert live["reading_count"] == live["anomaly_count"] == 1
            assert live["alerts"][0]["notification_sent"] is False
            assert live["carbon"]["carbon_emissions_kg_co2e"] == pytest.approx(
                reading.grid_import_kwh * .074
            )
            assert (await client.get(url, params={"end": payload["timestamp"]})).status_code == 404

    try:
        asyncio.run(exercise())
    finally:
        app.dependency_overrides.pop(get_telemetry_repository, None)


def test_decimal_threshold_boundaries(rows):
    sample = rows.head(3).assign(grid_cost_eur=[.10, .12, .15])
    events = detect_alerts(sample, {"grid_cost_eur": .10})
    assert [a["severity"] for a in events] == ["medium", "high"]


@pytest.mark.parametrize("threshold", [None, True, "5000"])
def test_non_numeric_limits(rows, threshold):
    with pytest.raises(ValueError):
        detect_alerts(rows.head(1), {"power_w": threshold})


def test_summer_time_and_unknown_zone(rows):
    data = rows.head(2).assign(timestamp=["2026-07-06T15:00Z", "2026-07-06T18:00Z"])
    costs = calculate_cost_summary(data, use_dataset_tariffs=False, peak_start=17, peak_end=20)
    assert costs["peak_energy_kwh"] == data.grid_import_kwh.iloc[0]
    with pytest.raises(ValueError):
        calculate_cost_summary(data, use_dataset_tariffs=False, timezone="Unknown/Zone")
