# Analytical API and frontend integration contract

## Supported HTTP operations

| Endpoint | Purpose | Completeness behavior |
| --- | --- | --- |
| `GET /api/v1/summary` | Existing aggregate energy summary for one optional meter or all meters in a range. Cost and emissions are nullable; `anomaly_count` remains null. | Returns the bounded query result; cost/emissions remain null if context is missing or incomplete. |
| `POST /api/v1/analysis` | Typed, read-only Business Logic analysis and optional AI analysis for explicitly selected meters and a half-open range. | Returns per-meter status and coverage metadata. It never silently truncates input. |
| `POST /api/v1/reports` | On-demand PDF or CSV download for explicitly selected meters and a half-open range. | Uses the same bounded persistent analysis service; requests over 10,000 readings are rejected. No report file is retained. |

Notification delivery is not implemented. AI anomalies, spikes, wastage,
profiles, recommendations, and AI alerts are exposed through
`POST /api/v1/analysis` when an `ai_analysis_mode` is selected; they are not
included in the initial downloadable report formats. Business Logic threshold
alerts remain separate and must not be presented as AI findings.

## Report download contract

`POST /api/v1/reports` accepts JSON and returns a binary download. The request
requires 1–10 distinct meter IDs, a naive ISO 8601 half-open `[start, end)`
range, and `format` set to `pdf` or `csv`:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-02T00:00:00",
  "format": "pdf"
}
~~~

Dates support microseconds. Offset-bearing or `Z` timestamps are rejected;
historical measurements are not assigned a timezone. The API rejects unknown
meters and requests matching more than 10,000 readings across the complete
meter selection. It does not silently truncate input.

Success is `200` with `Content-Type: application/pdf` or `text/csv` and a
server-generated `Content-Disposition: attachment` filename. The filename
contains the requested start and end timestamps. The endpoint accepts no
filesystem path. Generation uses a temporary directory, returns the bytes,
then removes that directory; reports are not persisted.

The PDF summarizes selected meters, the requested period, reading count,
energy, solar generation, grid imports and exports, duration-weighted average
power, highest observed meter power, persisted measurement intervals, and
Business Logic threshold-alert count. The power values are calculated from
persisted source readings: average power is weighted by each stored
`interval_seconds`; peak power is the highest individual observed `power_w`,
not a simultaneous site peak. The CSV contains the bounded selected telemetry
rows and explicit row-level context columns. Cost and carbon values are blank
in CSV and displayed as unavailable in PDF while providers are not configured;
no values are inferred from precomputed dataset fields.

The download endpoint returns `422` for malformed scope or no matching
readings, `404` for an unknown meter, `409` if a paged repository detects a
change during the read, and `413` when the request exceeds 10,000 readings.
The `413` response is:

~~~json
{
  "detail": {
    "code": "analysis_reading_limit_exceeded",
    "message": "Analysis matched 10001 readings; limit is 10000",
    "max_readings": 10000,
    "requested_readings": 10001
  }
}
~~~

Frontend clients should POST JSON, check for a successful status, and save the
response as a Blob using the filename from `Content-Disposition`. Existing
summary, analysis, telemetry, and WebSocket contracts are unchanged. The
backend exposes `Content-Disposition` through CORS for configured frontend
origins.

Unknown meters return `404` with a string `detail`. Snapshot changes return
`409` with `{"detail":{"code":"analysis_snapshot_changed","message":"..."}}`.
Request validation returns `422` with FastAPI validation details; a valid
request with no readings returns `422` with
`{"detail":"No readings match this report scope"}`. Unexpected rendering or
server failures return `500` without a report download.

## Request

`POST /api/v1/analysis` requires explicit meter selection and a valid range:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": null
}
~~~

| Field | Type | Rules |
| --- | --- | --- |
| `meter_ids` | string array | Required; 1–10 distinct, non-empty, known IDs. |
| `start` | naive ISO 8601 datetime | Required; inclusive lower boundary. |
| `end` | naive ISO 8601 datetime | Required; exclusive upper boundary, later than `start`. |
| `aggregation_interval_seconds` | positive integer | Required target Business Logic window size in seconds. |
| `incomplete_window_policy` | `exclude` or `include_partial` | Required; controls whether incomplete aligned windows contribute energy results. |
| `analysis_mode` | `business_logic` | Optional; remains the Business Logic analysis mode for compatibility. |
| `ai_analysis_mode` | `null`, `retrospective_batch`, or `live_causal` | Optional; null skips AI analysis. Selecting an AI mode requires `aggregation_interval_seconds: 3600`. |

Time filters accept up to microsecond precision, matching Python datetime and
the persisted timestamp precision. The range is always `[start, end)`. For
adjacent rolling windows, use the previous end as the next start; do not
subtract a millisecond or microsecond. A timestamp exactly equal to `end` is
excluded. Offset-bearing or `Z` timestamps are rejected because no verified
timezone for these historical source measurements is available. The response
preserves naive timestamps; clients must not label them UTC or local time.

Analysis windows align to a fixed naive epoch. A source observation is selected
by its persisted start timestamp and its persisted `interval_seconds`. It must
fit wholly inside the requested range and one analytical window. The backend
does not prorate, split, or infer measurement intervals from timestamp spacing.

## Response fields and states

The response contains one result per selected meter, in request order. The
root `analysis_interval_seconds` and legacy-compatible
`aggregation_interval_seconds` carry the same target window size. Each meter
result has a stable `result_id` for identical input and output; threshold
alerts carry stable `alert_id` values and their `meter_id`. IDs are content
identities, not database records. They can change when source data, provider
context, thresholds, or response content changes.

When requested, `ai_analysis_mode` is echoed at the root and each meter's
`ai_analysis` object includes that same mode. AI output is calculated from the
same bounded persistent reading snapshot as Business Logic. The request keeps
`analysis_mode: "business_logic"`; retrospective and causal selection is
represented independently by `ai_analysis_mode`.

| Field | Meaning |
| --- | --- |
| `analysis_status` (root) | `complete` when every requested meter is complete, `partial` when results are mixed or any meter is incomplete/has insufficient history, and `empty` when every meter has no matching readings. |
| `analysis_status` (meter) | `complete`, `incomplete`, `insufficient_history`, or `empty`. These distinguish complete observations, partial window/coverage, no full analytical window, and no matching readings. |
| `source_reading_count` | Persisted readings selected for the meter before applying the incomplete-window policy. |
| `analyzed_reading_count` | Readings included in emitted aggregation windows. |
| `measurement_interval_seconds` | The single persisted interval when all selected records agree; null for mixed intervals or no readings. |
| `measurement_intervals_seconds` | Sorted distinct persisted intervals for selected records, in seconds. |
| `source_coverage_seconds` | Sum of persisted observation durations for selected readings, in seconds. Observations must be non-overlapping for aggregation. |
| `source_coverage_ratio` | `source_coverage_seconds / requested range duration`, capped at 1.0, for this meter. This is duration coverage, not a timestamp-spacing estimate. |
| `analyzed_coverage_seconds` | Sum of durations included by the chosen incomplete-window policy, in seconds. |
| `window_count`, `complete_window_count`, `incomplete_window_count` | Included windows and the complete/incomplete aligned windows found before policy filtering. |
| `energy` | Totals over analyzed observations, in kWh. Incomplete results can contain partial energy values; use `analysis_status` and coverage fields to qualify them. |
| `cost`, `carbon` | Complete per-meter totals only; otherwise null. See the separate status fields. |
| `cost_status`, `carbon_status` | `available`, `unavailable_context` (no provider configured), `insufficient_context` (provider does not cover every observation), `incomplete_coverage`, `insufficient_history`, or `empty`. |
| `ai_status` | `not_requested`, `complete`, `incomplete_coverage`, `insufficient_history`, `empty`, or `unavailable_context`. `ai_status_reason` gives a stable context code when AI input cannot be mapped. |
| `ai_analysis` | Null when not requested, empty, or required AI context is unavailable. For selected readings it contains typed summary, hourly peak profile, daily trends, per-hour consumption trends/findings, optional load shifting, recommendations, and AI alerts. |
| `alerts` | Business Logic threshold alerts only. Each item includes stable `alert_id`, `meter_id`, and `alert_source: "business_logic_threshold"`. It is `[]` when no thresholds fire; thresholds are empty by default. |

AI summary and trend energy use kWh. AI profile values are hourly kWh; profile
hours are 0–23. Every AI profile, trend, finding, recommendation, and alert
has a stable identity and explicit `meter_id`. AI alerts have
`alert_source: "ai_engine"`; their type uses the `ai_` prefix. AI findings use
`anomaly`, `spike`, or `wastage` types. They are separate from
Business Logic threshold alerts.

`retrospective_batch` includes full-history peak profiles, sustained
unoccupied wastage, load-shifting scenarios, and recommendations.
`live_causal` retains chronological anomaly and spike results but returns an
empty peak profile and recommendations, null load shifting, and no wastage
episode classification. Both modes are requested on demand; the API does not
run analysis in MQTT callbacks or publish AI results over WebSocket.

AI accepts source intervals of 900 or 3600 seconds, with one consistent
interval per meter. It maps only complete 3600-second windows and preserves
missing hours as gaps. A baseline requires three earlier observations in the
same hour and occupancy group. Until any baseline is established,
`ai_status` is `insufficient_history`; the response does not imply normal
classifications. Once enough history exists, partial requested-range coverage
sets `ai_status: "incomplete_coverage"`. The AI summary then describes only
complete hourly observations selected from the range; it is not a full-range
total. Unsupported or mixed source intervals, or missing occupancy context,
produce `ai_status: "unavailable_context"` with a reason and a null
`ai_analysis`; the Business Logic result for that meter remains available.

Cost fields use EUR and kWh. `total_cost_eur` is gross grid import cost;
`export_revenue_eur` is explicit export compensation; `net_cost_eur` is import
cost less export revenue. Cost is null if tariff/export policy is unavailable,
provider coverage is incomplete, or the selected readings do not cover the
requested range completely. Carbon fields use kg or tonnes CO2e and factors in
kg CO2e/kWh; the entire carbon result is null without complete explicit factor
coverage. Partial known values are never presented as complete totals.

The default providers are absent. The published data repository contains a
synthetic [`tariff_schedule.csv`](https://github.com/Ayeesha002/smartegrid-data/blob/48c5eeaa99bb311ad4d74d159f2ceab257345d7d/reference_data/tariff_schedule.csv)
and [`carbon_emission_factors_7d.csv`](https://github.com/Ayeesha002/smartegrid-data/blob/48c5eeaa99bb311ad4d74d159f2ceab257345d7d/reference_data/carbon_emission_factors_7d.csv).
The tariff timezone and export compensation policy, and the meter-to-region
carbon mapping, remain unspecified. The factors are marked synthetic and cover
only a seven-day period. No fallback rate, timezone, export rate, or carbon
factor is inferred. Provider interfaces allow an operator with verified
context to supply explicit values.

An empty range is HTTP 200 with root and per-meter status `empty`, zero counts,
null measurement interval, empty interval list, zero energy totals, null cost
and carbon, and empty alerts. An insufficient-history result is also HTTP 200,
but reports the selected reading counts, observed interval and incomplete
window count while marking status `insufficient_history`. These states are
distinct from unavailable provider context on an otherwise complete result.

## Complete response examples

### Successful analysis with verified providers

This example assumes configured tariff and carbon providers cover the reading,
and a threshold is explicitly configured. The default runtime has no such
providers or thresholds.

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "analysis_mode": "business_logic"
}
~~~

Response (`200`):

~~~json
{
      "analysis_id": "2dd61a3ea299c48e0c29b9ca6c32a3f40c0e3fde162fffa46885046edc950cbc",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": null,
  "analysis_status": "complete",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 1,
  "analyzed_reading_count": 1,
  "results": [
    {
      "result_id": "530a4e60e8d083538aa0b642fca8ca48d67ccd6c5700fc9ce2ce29d687581eca",
      "meter_id": "M001",
      "analysis_status": "complete",
      "source_reading_count": 1,
      "analyzed_reading_count": 1,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 1.0,
      "analyzed_coverage_seconds": 900,
      "window_count": 1,
      "complete_window_count": 1,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0786175,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0786175,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0786175
      },
      "cost": {
        "peak_energy_kwh": 0.0786175,
        "off_peak_energy_kwh": 0.0,
        "weekend_energy_kwh": 0.0,
        "peak_cost_eur": 0.0157235,
        "off_peak_cost_eur": 0.0,
        "weekend_cost_eur": 0.0,
        "total_cost_eur": 0.0157235,
        "theoretical_cost_eur": 0.0157235,
        "energy_savings_eur": 0.0,
        "savings_percentage": 0.0,
        "export_revenue_eur": 0.0,
        "net_cost_eur": 0.0157235
      },
      "cost_status": "available",
      "carbon": {
        "grid_import_kwh": 0.0786175,
        "emission_factor_kg_co2e_per_kwh": 0.4,
        "carbon_emissions_kg_co2e": 0.031447,
        "carbon_emissions_tonnes_co2e": 3.1447000000000006e-05,
        "method": "explicit"
      },
      "carbon_status": "available",
      "ai_status": "not_requested",
      "ai_status_reason": null,
      "ai_analysis": null,
      "alerts": [
        {
          "alert_id": "17ac88ee004f5341da0983ee4c84d0281b2e9f3f77d235791469f9d50f7c2927",
          "meter_id": "M001",
          "alert_source": "business_logic_threshold",
          "alert_type": "threshold_power_w",
          "severity": "high",
          "timestamp": "2026-01-01T00:00:00",
          "message": "power_w exceeded the configured threshold: 314.4700 > 100.0000",
          "action": null
        }
      ]
    }
  ]
}
~~~

### Retrospective AI result with partial source coverage

This exact response uses four hourly records at 00:00 on consecutive days,
with energy values `1, 1, 1, 10 kWh` and `occupancy: 1`. The selected
range is 96 hours, while the records cover four hours. The established
same-hour baseline supports an anomaly finding, but the per-meter status and
null financial/carbon totals qualify the incomplete range coverage.

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-05T00:00:00",
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "include_partial",
  "ai_analysis_mode": "retrospective_batch"
}
~~~

Response (`200`):

~~~json
{
  "analysis_id": "a758780a17ac0ab76e458dba987b4df905f27f8751fcfa8d5cf15eae5b6a064e",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": "retrospective_batch",
  "analysis_status": "partial",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-05T00:00:00",
  "analysis_interval_seconds": 3600,
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 4,
  "analyzed_reading_count": 4,
  "results": [
    {
      "result_id": "41068ff793974cc6fceab58a266843c94587bcce360558e5957e7d9f47d75b45",
      "meter_id": "M001",
      "analysis_status": "incomplete",
      "source_reading_count": 4,
      "analyzed_reading_count": 4,
      "measurement_interval_seconds": 3600,
      "measurement_intervals_seconds": [3600],
      "source_coverage_seconds": 14400,
      "source_coverage_ratio": 0.041666666666666664,
      "analyzed_coverage_seconds": 14400,
      "window_count": 4,
      "complete_window_count": 4,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 13.0,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 13.0,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 13.0
      },
      "cost": null,
      "cost_status": "incomplete_coverage",
      "carbon": null,
      "carbon_status": "incomplete_coverage",
      "ai_status": "incomplete_coverage",
      "ai_status_reason": null,
      "ai_analysis": {
        "result_id": "9a7187b158f4e7f652e7dd58c9daae815dd7d60fc69c892d240fed6361695db5",
        "meter_id": "M001",
        "ai_analysis_mode": "retrospective_batch",
        "source_interval_seconds": 3600,
        "analysis_interval_seconds": 3600,
        "source_reading_count": 4,
        "complete_window_count": 4,
        "incomplete_window_count": 0,
        "insufficient_history": false,
        "summary": {
          "total_readings": 4,
          "total_energy_kwh": 13.0,
          "total_anomalies": 1,
          "total_spikes": 0,
          "abnormal_spikes": 0,
          "normal_peaks": 0,
          "wastage_events": 0,
          "wastage_hours": 0,
          "potential_wasted_kwh": 0.0,
          "wastage_percentage": 0.0,
          "total_alerts": 1,
          "total_recommendations": 1
        },
        "hourly_profile": [
          {
            "profile_id": "f08bdedaad006f6588f3ee12343c2fe8aa3cab5d49b21c0207a3070bf25eb83e",
            "meter_id": "M001",
            "hour": 0,
            "average_kwh": 1.0,
            "median_kwh": 1.0,
            "observations": 3,
            "classification": "NORMAL"
          }
        ],
        "daily_trends": [
          {
            "trend_id": "ba6aa24cdd66aa845bb4fd3ed9ec3a8c09edbc75f90431bb62a8299ff3ee3af5",
            "meter_id": "M001",
            "date": "2026-01-01",
            "energy_kwh": 1.0
          },
          {
            "trend_id": "e498491d8d0375cfe2c60ea711f55688d48611648c0ec6b925594cdcd1d43652",
            "meter_id": "M001",
            "date": "2026-01-02",
            "energy_kwh": 1.0
          },
          {
            "trend_id": "f92a07a0e3f9d080ae35ac3d7ce577466d46975dc36aa8b84be79e2a97d04013",
            "meter_id": "M001",
            "date": "2026-01-03",
            "energy_kwh": 1.0
          },
          {
            "trend_id": "51961ebdb35b5520aab4d4801640b2bec2d30ae284a19b16721b15971ad862fb",
            "meter_id": "M001",
            "date": "2026-01-04",
            "energy_kwh": 10.0
          }
        ],
        "consumption_trends": [
          {
            "trend_id": "c2f51320a92186cf8b7e42f1c5d1f794683b1794e98137eb2a77b23c9a771c7c",
            "meter_id": "M001",
            "timestamp": "2026-01-01T00:00:00",
            "energy_kwh": 1.0,
            "occupied": true,
            "baseline_kwh": null,
            "anomaly": false,
            "spike": false,
            "abnormal_spike": false,
            "wastage": false,
            "findings": []
          },
          {
            "trend_id": "c4892052918de1c031ebf4cd92bfcb4a0daf47c17c5b35e3866b1abac748fd15",
            "meter_id": "M001",
            "timestamp": "2026-01-02T00:00:00",
            "energy_kwh": 1.0,
            "occupied": true,
            "baseline_kwh": null,
            "anomaly": false,
            "spike": false,
            "abnormal_spike": false,
            "wastage": false,
            "findings": []
          },
          {
            "trend_id": "e71066e6a894a46315f4f186d793e27e49450f33d0abc1fde2a8379e431c1ef5",
            "meter_id": "M001",
            "timestamp": "2026-01-03T00:00:00",
            "energy_kwh": 1.0,
            "occupied": true,
            "baseline_kwh": null,
            "anomaly": false,
            "spike": false,
            "abnormal_spike": false,
            "wastage": false,
            "findings": []
          },
          {
            "trend_id": "2ad14f06792966a5517dc245fc6958be1307d3eeac2610264370878bf8bee743",
            "meter_id": "M001",
            "timestamp": "2026-01-04T00:00:00",
            "energy_kwh": 10.0,
            "occupied": true,
            "baseline_kwh": 1.0,
            "anomaly": true,
            "spike": false,
            "abnormal_spike": false,
            "wastage": false,
            "findings": [
              {
                "finding_id": "c59d946510949fc193298e9d2707a7f3b0b8d47fdf541550a65583d1bf9183bb",
                "meter_id": "M001",
                "finding_type": "anomaly",
                "timestamp": "2026-01-04T00:00:00",
                "energy_kwh": 10.0
              }
            ]
          }
        ],
        "load_shifting": null,
        "recommendations": [
          {
            "recommendation_id": "b43b54de2fc3accc4246e3b2d4674e2ef3cb0905c795189deec063b20629d8ee",
            "meter_id": "M001",
            "category": "Unusual Consumption",
            "priority": "MEDIUM",
            "message": "Found 1 additional unusual energy readings. Review the corresponding equipment activity.",
            "potential_savings_kwh": null,
            "peak_reduction_percentage": null
          }
        ],
        "alerts": [
          {
            "alert_id": "ab46980f00f5676bc407aaf392071a2b982aba24bafb7f09d2659fd29369bcdf",
            "meter_id": "M001",
            "alert_source": "ai_engine",
            "ai_analysis_mode": "retrospective_batch",
            "alert_type": "ai_unusual_consumption",
            "severity": "LOW",
            "timestamp": "2026-01-04T00:00:00",
            "message": "Consumption of 10.00 kWh exceeded the expected baseline of 1.00 kWh.",
            "action": "Review energy usage during this period."
          }
        ]
      },
      "alerts": []
    }
  ]
}
~~~

The same request can use `"ai_analysis_mode": "live_causal"`. That mode
retains the chronological anomaly/spike fields and AI alerts, while omitting
the retrospective profile, wastage classification, load shifting, and
recommendations. The analysis range, persisted source coverage, and status
rules do not change.

### Insufficient history

One 900-second reading cannot complete a 3,600-second window. With
`incomplete_window_policy: "exclude"`, neither Business Logic energy nor AI
hourly analysis treats the partial window as a complete observation.

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T01:00:00",
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "exclude",
  "ai_analysis_mode": "retrospective_batch"
}
~~~

Response (`200`):

~~~json
{
  "analysis_id": "30f658be21c597189d6d4736b00781d44c4bbded90e78fb6eaa08734c7ada4b0",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": "retrospective_batch",
  "analysis_status": "partial",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T01:00:00",
  "analysis_interval_seconds": 3600,
  "aggregation_interval_seconds": 3600,
  "incomplete_window_policy": "exclude",
  "source_reading_count": 1,
  "analyzed_reading_count": 0,
  "results": [
    {
      "result_id": "0ffa1d83b412d9a7d798edf4124526a9c56cd4814e78455873937498abb8c26e",
      "meter_id": "M001",
      "analysis_status": "insufficient_history",
      "source_reading_count": 1,
      "analyzed_reading_count": 0,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 0.25,
      "analyzed_coverage_seconds": 0,
      "window_count": 0,
      "complete_window_count": 0,
      "incomplete_window_count": 1,
      "energy": {
        "total_energy_kwh": 0.0,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0
      },
      "cost": null,
      "cost_status": "insufficient_history",
      "carbon": null,
      "carbon_status": "insufficient_history",
      "ai_status": "insufficient_history",
      "ai_status_reason": null,
      "ai_analysis": {
        "result_id": "068c57d9ca321bdeaec149ee0174c5d517b6f5ab54c37fd47e458cd7c53feb7b",
        "meter_id": "M001",
        "ai_analysis_mode": "retrospective_batch",
        "source_interval_seconds": 900,
        "analysis_interval_seconds": 3600,
        "source_reading_count": 1,
        "complete_window_count": 0,
        "incomplete_window_count": 1,
        "insufficient_history": true,
        "summary": {
          "total_readings": 0,
          "total_energy_kwh": 0.0,
          "total_anomalies": 0,
          "total_spikes": 0,
          "abnormal_spikes": 0,
          "normal_peaks": 0,
          "wastage_events": 0,
          "wastage_hours": 0,
          "potential_wasted_kwh": 0.0,
          "wastage_percentage": 0.0,
          "total_alerts": 0,
          "total_recommendations": 1
        },
        "hourly_profile": [],
        "daily_trends": [],
        "consumption_trends": [],
        "load_shifting": null,
        "recommendations": [
          {
            "recommendation_id": "928a83a5dac32b163c598c884a2770cf0b40b8d268c82fcfb6ef69da4f4f5865",
            "meter_id": "M001",
            "category": "Insufficient Data",
            "priority": "LOW",
            "message": "No complete hourly history is available for AI analysis. No readings were classified as normal.",
            "potential_savings_kwh": null,
            "peak_reduction_percentage": null
          }
        ],
        "alerts": []
      },
      "alerts": []
    }
  ]
}
~~~

### Complete energy analysis with unavailable cost/carbon context

This is the default runtime behavior when raw telemetry forms a complete
window but no verified providers are configured:

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial"
}
~~~

Response (`200`):

~~~json
{
  "analysis_id": "adeb309194e8c5f741112b992dbae7a5aeb7ca0908deebca96e2a1097bd90b86",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": null,
  "analysis_status": "complete",
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T00:15:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 1,
  "analyzed_reading_count": 1,
  "results": [
    {
      "result_id": "033ecf3d07de99df95130b8af6b273a54fd46efdc6f9ed98c2d1c1f609de545e",
      "meter_id": "M001",
      "analysis_status": "complete",
      "source_reading_count": 1,
      "analyzed_reading_count": 1,
      "measurement_interval_seconds": 900,
      "measurement_intervals_seconds": [900],
      "source_coverage_seconds": 900,
      "source_coverage_ratio": 1.0,
      "analyzed_coverage_seconds": 900,
      "window_count": 1,
      "complete_window_count": 1,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0786175,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0786175,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0786175
      },
      "cost": null,
      "cost_status": "unavailable_context",
      "carbon": null,
      "carbon_status": "unavailable_context",
      "ai_status": "not_requested",
      "ai_status_reason": null,
      "ai_analysis": null,
      "alerts": []
    }
  ]
}
~~~

### Actual empty result

A known meter with no readings in the selected range is a successful empty
result, not a missing-meter error:

Request:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2027-01-01T00:00:00",
  "end": "2027-01-01T01:00:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial"
}
~~~

Response (`200`):

~~~json
{
  "analysis_id": "518998d3988d371b0b0b9f95f778ab9ced4b6ec9166cfe9a4be5906336fe953e",
  "analysis_mode": "business_logic",
  "ai_analysis_mode": null,
  "analysis_status": "empty",
  "meter_ids": ["M001"],
  "start": "2027-01-01T00:00:00",
  "end": "2027-01-01T01:00:00",
  "analysis_interval_seconds": 900,
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "source_reading_count": 0,
  "analyzed_reading_count": 0,
  "results": [
    {
      "result_id": "1de71810832306a097544f975813f00303ee7ea1ba0653faa5391d185b130aa8",
      "meter_id": "M001",
      "analysis_status": "empty",
      "source_reading_count": 0,
      "analyzed_reading_count": 0,
      "measurement_interval_seconds": null,
      "measurement_intervals_seconds": [],
      "source_coverage_seconds": 0,
      "source_coverage_ratio": 0.0,
      "analyzed_coverage_seconds": 0,
      "window_count": 0,
      "complete_window_count": 0,
      "incomplete_window_count": 0,
      "energy": {
        "total_energy_kwh": 0.0,
        "solar_generation_kwh": 0.0,
        "grid_import_kwh": 0.0,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "net_grid_energy_kwh": 0.0
      },
      "cost": null,
      "cost_status": "empty",
      "carbon": null,
      "carbon_status": "empty",
      "ai_status": "not_requested",
      "ai_status_reason": null,
      "ai_analysis": null,
      "alerts": []
    }
  ]
}
~~~

## Limits, paging, and consistency

The analysis request accepts at most 10 meters and 10,000 readings across the
entire request. At 10,001 or more it returns HTTP 413 with the observed count;
no partial analytical output is returned. Analysis input is ordered by
`(timestamp, meter_id)` and read with bounded pages of at most 1,000 records.
The analysis response itself is not paginated: a 200 response represents the
complete selected result, while an oversized request is an error.

The SQLAlchemy SQLite path reads count and pages in one explicit transaction;
the PostgreSQL path uses `REPEATABLE READ`, so each analysis reads one database
snapshot. The fallback repository interface pages with counts before and
after. It returns 409 if the count changes, but cannot detect same-count
replacement or every possible page shift. No stronger snapshot guarantee is
claimed for fallback repositories. Analysis output is on-demand and is not a
durable historical snapshot.

`GET /api/v1/readings` remains offset-paginated with `limit` up to 1,000 and
deterministic `(timestamp, meter_id)` ordering. `count` is the current page
length, not a total, and the response has no `complete` flag. For a stable
dataset, keep requesting pages with `offset += limit` while `count == limit`;
if the total is an exact multiple of `limit`, request the next empty page to
know there are no more rows. Separate page requests do not share a snapshot:
concurrent inserts or backfills can shift offsets, so this is best-effort
pagination, not a consistent export. Deduplicate by `(meter_id, timestamp)`.

## Errors

| HTTP | Meaning | Example body |
| --- | --- | --- |
| 404 | At least one selected meter is unknown. | `{"detail":"Unknown meter: M999"}` |
| 409 | A fallback repository detects a changed page count during the read. | `{"detail":{"code":"analysis_snapshot_changed","message":"Telemetry changed while the analysis was being read; retry"}}` |
| 413 | The request-wide reading limit was exceeded; the whole request is rejected. | `{"detail":{"code":"analysis_reading_limit_exceeded","message":"Analysis matched 10001 readings; limit is 10000","max_readings":10000,"requested_readings":10001}}` |
| 422 | Invalid body/range or an unsupported analytical window. | `{"detail":"Analysis start must be before end"}` |

Duplicate/empty meter IDs, more than 10 meter IDs, invalid/aware timestamps,
unsupported `analysis_mode`, and malformed request values are also rejected
with HTTP 422. Selecting AI with an aggregation interval other than 3600
seconds is a 422 validation error. Unknown meter IDs return 404, and a known
meter with no readings returns the `empty` 200 response shown above.

Example invalid AI request and validation response:

~~~json
{
  "meter_ids": ["M001"],
  "start": "2026-01-01T00:00:00",
  "end": "2026-01-01T01:00:00",
  "aggregation_interval_seconds": 900,
  "incomplete_window_policy": "include_partial",
  "ai_analysis_mode": "live_causal"
}
~~~

~~~json
{
  "detail": [
    {
      "type": "value_error",
      "loc": ["body"],
      "msg": "Value error, AI analysis requires aggregation_interval_seconds=3600",
      "input": {
        "meter_ids": ["M001"],
        "start": "2026-01-01T00:00:00",
        "end": "2026-01-01T01:00:00",
        "aggregation_interval_seconds": 900,
        "incomplete_window_policy": "include_partial",
        "ai_analysis_mode": "live_causal"
      },
      "ctx": {"error": {}}
    }
  ]
}
~~~

## Telemetry interval metadata and WebSocket compatibility

`ProcessedReading.interval_seconds` is copied exactly from the persisted
`TelemetryReading.interval_seconds`. It is additive to the existing REST and
WebSocket processed-reading fields. It describes the source observation
duration in seconds; no timestamp spacing is used to infer it. Mixed source
intervals remain visible in analysis through `measurement_intervals_seconds`.
The WebSocket envelope stays `type`, `version`, and `data`; consumers may
ignore the additive field if they do not need it.

## Read-only execution and remaining features

Analysis reads raw persistent telemetry and runs synchronous Business Logic
and AI work outside the event loop. MQTT callbacks only validate, persist, and
publish the existing WebSocket event; they do not invoke analysis or report
generation. Analysis never changes raw telemetry. AI results are on-demand
response data; there is no persistence or lifecycle for derived AI results.
The API does not expose report downloads, durable report jobs, notification
delivery, or authentication. The academic prototype has no authentication and
must be kept on a private development network rather than exposed publicly.
The existing processed telemetry anomaly fields and summary `anomaly_count`
remain null; threshold alerts are separate from typed AI findings and alerts.

## OpenAPI

`contracts/openapi.json` is generated from the runtime FastAPI application and
contains the additive processed-reading interval field, typed analysis
request/response models, and documented status codes. WebSocket routes do not
appear in OpenAPI; their event contract is in
[`contracts/websocket.md`](../contracts/websocket.md).

~~~bash
.venv/bin/python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))' \
  > contracts/openapi.json
~~~
