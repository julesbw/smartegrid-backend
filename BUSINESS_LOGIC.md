
# SmartEGrid — Business Logic

## 1. Project Information

- Project: SmartEGrid
- Stage: 3B — Business Logic
- Developer: Daniela Minely Pozos Angel
- Branch: feature/business-logic
- Language: Python

## 2. Overview

The Business Logic layer processes energy readings and
provides financial, environmental and operational
indicators for the SmartEGrid platform.

The modules are designed independently from the database
and API layers to facilitate testing and integration.

## 3. Module Architecture

| Module | Responsibility |
|---|---|
| analysis.py | Per-meter aggregation, threshold anomalies and advice |
| energy.py | Energy calculations |
| cost.py | Electricity costs and dynamic tariffs |
| carbon.py | Carbon emission calculations |
| variance.py | Period comparisons |
| alerts.py | Threshold detection |
| alert_manager.py | Duplicate prevention and notification cooldown |
| validation.py | Data validation |
| reports.py | PDF and CSV generation |
| report_worker.py | Asynchronous report processing |

## 4. Energy Calculations

All energy flows are expressed in kWh.

Total consumption is calculated by summing interval
energy readings.

Net grid energy:

E_net = E_import - E_export

Energy balance:

E_solar + E_import + E_discharge =
E_consumption + E_export + E_charge

Main function:

calculate_energy_summary(data)

Battery state of charge is a storage state and must
not be aggregated as an energy flow.

## 5. Financial Cost Logic

The system supports recorded and configurable tariffs.

Default simulation tariffs:

| Band | Schedule | EUR/kWh |
|---|---|---|
| Peak | Weekdays 07:00–22:00 | 0.25 |
| Off-peak | Weekdays 22:00–07:00 | 0.18 |
| Weekend | Saturday and Sunday | 0.20 |

Theoretical cost:

C_theoretical = sum(consumption_kwh * tariff_rate)

Grid electricity cost:

C_grid = sum(grid_import_kwh * tariff_rate)

Estimated savings:

Savings = C_theoretical - C_grid

Export revenue:

Revenue = grid_export_kwh * export_rate

Net electricity cost:

C_net = C_grid - Revenue

Main function:

calculate_cost_summary(data)

The default export compensation rate is zero until
a compensation policy is confirmed.

Fixed charges and taxes are not included.

## 6. Carbon Emissions

The carbon module supports constant and dynamic
emission factors.

Constant factor:

CO2e = total_grid_import * emission_factor

Dynamic factor:

CO2e = sum(grid_import_i * emission_factor_i)

The provisional constant emission factor is:

0.074 kg CO2e/kWh

Main functions:

- calculate_carbon_summary(data, emission_factor)
- calculate_dynamic_carbon_emissions(data)
- calculate_reference_emissions(data)
- calculate_weighted_emission_factor(data)

The dynamic calculation requires an emission factor
for each reading.

The simulation reference emissions are available in
grid_emissions_kg_co2e.

## 7. Period Comparison

Percentage variation:

Variation = (current - previous) / previous * 100

Main function:

compare_periods(current_data, previous_data)

Supported indicators:

- Energy consumption
- Grid electricity import
- Electricity cost
- Carbon emissions

Percentage variation is undefined when the previous
value is zero. The current implementation also
returns None for negative baseline values.

## 8. Threshold Monitoring

The alert detection module evaluates configurable
thresholds.

Example configuration:

- energy_kwh: 2.0
- power_w: 5000
- grid_cost_eur: 0.50
- grid_emissions_kg_co2e: 0.10

These thresholds are provisional.

Alert severity:

- Low: exceedance below 20%
- Medium: exceedance from 20% to below 50%
- High: exceedance of at least 50%

Main function:

detect_alerts(data, thresholds)

Threshold-based alerts are separate from AI-based
anomaly detection.

## 9. Alert Management

AlertManager provides:

- Deterministic SHA-256 alert identifiers.
- Duplicate event prevention.
- Notification cooldown.
- Independent monitoring by meter and metric.

The default notification cooldown is 30 minutes.

Unique alerts remain available even when repeated
notifications are suppressed.

The current implementation stores state in memory.

Database persistence and notification delivery must
be implemented during backend integration.

## 10. Data Validation

The validation module checks:

- Required columns
- Boolean validation flags
- Missing values
- Non-finite numerical values
- Negative values in non-negative metrics
- Invalid timestamps
- Duplicate readings
- Conflicting duplicate readings
- Empty datasets

Main function:

prepare_readings(
    data,
    required_columns,
    numeric_columns,
    require_validation=True
)

Simulation mode permits datasets without is_valid.

Production integration must explicitly require validated
records before calling the business services.

Reading identity currently uses meter_id and timestamp.

## 11. Report Generation

Supported formats:

- CSV: detailed energy readings and financial calculations.
- PDF: formatted energy performance report.

PDF sections:

1. Executive Summary
2. Energy Performance
3. Financial Performance
4. Environmental Impact
5. Threshold Alerts
6. Period Comparison (optional)
7. Methodology

Reports support:

- Individual meters
- All meters
- Date range selection
- Automatic period comparison
- Custom period comparison

Main functions:

- generate_csv_report()
- generate_pdf_report()
- generate_report_summary()
- generate_comparison_summary()

Reporting dates are currently interpreted in UTC.

## 12. Asynchronous Report Worker

ReportWorker uses asyncio and asyncio.to_thread
to execute report generation outside the main
event-loop thread.

Supported report statuses:

- pending
- processing
- completed
- failed

Each report receives a unique UUID.

The default concurrency limit is two reports.

Main methods:

- submit_report()
- get_report_status()
- wait_for_report()
- list_reports()

Report metadata is currently stored in memory.

## 13. Installation

Install application dependencies:

    python -m pip install -r requirements.txt

Install development dependencies:

    python -m pip install -r requirements-dev.txt

## 14. Testing

Run the test suite:

    python -m pytest tests/ -v

Run performance and accuracy benchmarks:

    python benchmark_business_logic.py

The branch initially collected 131 tests. The integrated suite collected
and passed 199 on 18 December 2026. See [the validation record](docs/stage-3b.md)
for test scope, measured benchmarks, API examples and integration gaps.

## 15. Analysis rules

`analyze(data, recorded=True)` expects the energy flow columns, meter ID,
timestamp and power in watts. Recorded data also needs tariff band and rate.
Simulation rows can omit is_valid. False and nullable missing flags are
excluded before validating values. Malformed remaining data fails the batch.
Timestamps with offsets are normalized to UTC. Naive times are treated as UTC.
Equal rows for a meter and instant collapse, while conflicting rows raise
ValueError. Individual scalar calculations can also accept reduced frames
without identity columns, where duplicate detection is impossible.

Configured tariffs use Europe/Paris local time, including daylight saving.
Peak starts inclusively and ends exclusively. Weekends override peak hours.
Recorded rates take precedence in the CSV demo. The MQTT payload lacks rates,
so live analysis uses the configured schedule. Grid import determines cost
and carbon, even when consumption differs because of solar or storage.

A threshold breach requires value > limit. Exceedance is
100 × (value − limit) / limit. The dashboard counts distinct meter and UTC
instant pairs exceeding 2 kWh or 5,000 W per interval. A single interval may
produce two alerts. Each analysis request recomputes cooldown decisions over
its selected window. No delivery is attempted. The most exceeded limit
identifies equipment to investigate. Peak grid imports prompt a scheduling
suggestion when an off-peak discount exists. For recorded data the highest
observed off-peak rate must be below the lowest peak rate. These are rule-based
recommendations with no claim of realized savings or AI classification.
