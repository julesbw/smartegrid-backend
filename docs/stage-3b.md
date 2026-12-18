# Stage 3B validation and team handoff

ECE Paris · Daniela Minely Pozos Angel · 18 December 2026

The [setup](../README.md) and [formulas](../BUSINESS_LOGIC.md) describe this
prototype. The working branch started at eb84a80. The newer team API,
repositories, contracts, metadata and tests came from origin/main at 01c364e.
No separate Project Charter, Solution Proposal, PostgreSQL implementation or
teammate frontend was found in the checkout. The acceptance criteria below
come from the project brief and repository documentation.

## Reproduce the results

Use the repository root and the activated Python 3.14 environment.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
python -m pytest -v tests/test_analysis.py
python benchmark_business_logic.py
python demo_async_reports.py
```

The initial 131 tests passed. Adding the 56 team backend tests produced 187.
The 12 new cases bring the total to 199 passing with zero failures, including
a fresh virtual environment. Both asynchronous demo jobs completed.
The alert manager tests moved out of the interactive calculation script.
The benchmark uses perf_counter on a single local run, excluding CSV loading.
It sums validation, energy, cost, carbon and comparison times. Alert time
combines detection and management. Report time spans submission through
completion of the 6 January comparison PDF and full-week CSV in parallel.

| Metric | Historical | Measured |
| --- | ---: | ---: |
| Data processing | 0.017872 s | 0.044066 s |
| Alert processing | 0.070791 s | 0.009927 s |
| Report generation | 0.071187 s | 0.117268 s |
| Theoretical cost error | 0.000069% | 0.000069% |
| Carbon error | 0.058303% | 0.058303% |

The services now check identities and numeric inputs at calculation boundaries.
The benchmark detected 181 breaches using all four documented thresholds,
including recorded grid emissions and calculated grid cost. Both errors meet
the 5% goal using 100 × absolute difference / absolute reference. Theoretical
cost was €393.766991 against the sum of estimated_cost_eur (€393.766720).
Carbon was 95.423770 kg against 95.479437 kg in grid_emissions_kg_co2e.
The factor was selected using the same dataset. Independent accuracy and
individual interval errors remain unverified.

### Six kWh regression

The original small fixture was unavailable in the checkout and searched Git
history. The reconstructed test uses Monday 5 January 2026. A valid 4 kWh
import at 17:00 Paris and 2 kWh at 20:00 give 4 × €0.30 + 2 × €0.20 = €1.60.
Consumption equals import in this example. Multiplying by 0.20 gives 1.20 kg
CO₂e. The 5 kWh reference gives +20%. A flagged-invalid 99 kWh row with a bad
timestamp is excluded. Only 4 exceeds the 2 kWh threshold. The custom peak
window is [17:00, 20:00). The production of this result does not establish
the identity of the original fixture.

## API contract for Julio and Michel

One Uvicorn worker owns the MQTT consumer, in-memory repository and WebSocket
connections. Start the server as in the README. No environment file is needed.
MQTT_HOST defaults to 127.0.0.1, MQTT_PORT to 1883, PUBLISH_INTERVAL to 5
seconds, ENVIRONMENT to development, and CORS_ORIGINS to localhost and
127.0.0.1 on port 5173 (comma-separated HTTP origins). Use a new server
process for a clean replay. Run the following in a second activated terminal.

```bash
PUBLISH_INTERVAL=0.01 python -m simulator.main
curl -fsS http://127.0.0.1:8000/health
curl -fsS 'http://127.0.0.1:8000/api/v1/summary?start=2026-01-01T00:00:00&end=2026-01-08T00:00:00'
curl -fsS 'http://127.0.0.1:8000/api/v1/analysis?source=live'
curl -fsS 'http://127.0.0.1:8000/api/v1/analysis?source=demo&meter_id=M001'
```

- Publish TelemetryReading v1.0 JSON to smartegrid/meters/{meter_id}/telemetry
  with QoS 1. The schema requires interval energy in kWh and power in W.
  The simulator sends 900-second intervals. The consumer checks meter and
  building identity. Keep published_at separate from measurement time.
- GET /api/v1/analysis defaults to live repository data. Demo reads the bundled
  CSV independently. Optional meter_id, start and end filter both sources.
  Use naive ISO timestamps interpreted as UTC, inclusive start and exclusive
  end. Report functions instead accept inclusive UTC calendar dates.
- HTTP 200 returns source, reading_count, energy, energy_by_meter_kwh, cost,
  carbon, anomaly_count, alerts, alert_summary and recommendations.
  Display energy.total_energy_kwh, cost.total_cost_eur and
  carbon.carbon_emissions_kg_co2e. Alerts include alert_id, meter_id,
  timestamp, metric, measured_value, threshold, severity and notification flags.
  Handle detail on 400 (aware or reversed range), 404 (unknown meter or no
  readings) and 422 (bad input or invalid data).
- GET /api/v1/summary and /ws/live retain the team's nullable analytics fields.
  Fetch analysis separately after telemetry.updated events or on refresh.
  The included dashboard uses manual refresh. See [OpenAPI](../contracts/openapi.json)
  and the [frontend guide](frontend-integration.md). The runtime /openapi.json
  takes precedence over draft contracts.
- Python report consumers use ReportWorker.submit_report and wait_for_report
  with a validated DataFrame including recorded tariffs. Live MQTT lacks tariff
  columns. Enrich live readings before generating recorded-rate reports.

## Integration results and limits

A single live MQTT test sent M001 at 7,417.29 W, received a WebSocket event
and returned a medium alert through HTTP. The full accelerated replay published
and stored 6,720 readings over 672 cycles. All ten meter totals matched.
Both paths returned 1,709.68762 kWh, 95.42377 kg CO₂e, 78 flagged meter
intervals and 109 energy/power breaches. Cooldown marked 105 notifications
required and suppressed four. None were sent externally.

Grid cost was €291.4019594 with recorded tariffs and €290.6737619 live.
Applying the weekday schedule directly to the unshifted CSV clock reproduced
the recorded total. Live pricing converts naive UTC to Europe/Paris because
MQTT omits tariffs. Confirm the dataset timezone and whether recorded tariffs
should travel with readings before asserting exact billing parity.

| Requirement | Local evidence | Further validation |
| --- | --- | --- |
| Dashboard ≤3 s and visualization ≤10 s | Chrome observed all ten meter bars at 83.2 ms from navigation, one demo run. Full live analysis HTTP took 128.2 ms separately. | Repeat with the team's UI, network, cold loads and concurrent users. DOM readiness is a proxy for rendering. |
| Alert generation and delivery ≤15 s | 9.927 ms for batch detection and management | Measure publication through recipient acknowledgement with a real delivery service. |
| Availability and delivery ≥99% | All 6,720 MQTT readings stored in one run | Track uptime, delivery receipts, failures, retries and outages over an agreed window. |

PostgreSQL compatibility remains untested. Implement the existing repository
protocol, preserve uniqueness on meter and measurement instant, and test
transactions, duplicate handling, UTC round trips, ordering, pagination and
restart recovery against the team schema. The in-memory repository ignores
repeated keys. Batch validation rejects conflicting payloads. Persist alert
and job state, authorize downloads and connect a notification provider before
production. Confirm period coverage before comparisons. No hardware, trained
anomaly model or automated load control is required for this demonstration.

## Pull request and academic evidence

Suggested commits, grouped by the changes they describe

1. `chore: align feature branch with backend contracts at 01c364e`
2. `feat: validate meter intervals and expose threshold analysis and recommendations`
3. `test: cover tariff boundaries, replay integration and report benchmarks`
4. `docs: record Stage 3B results, assumptions and handoff`

Check git status and diffs, including untracked files. Preserve the existing
demo scripts and alert manager. Stage reviewed files only. Exclude credentials,
virtual environments and generated reports. Review git diff --cached, commit
on feature/business-logic and run the tests again. Push with
`git push -u origin feature/business-logic`. Open a draft PR targeting main,
attach the test and benchmark logs and request review from Julio and Michel.
Because team files were brought over without merging history, check for
add/add conflicts in the API router and OpenAPI snapshot and differences in
README and requirements. Preserve both route sets and regenerate OpenAPI from
the combined app after any reconciliation. Leave merging to the team.

- [ ] Record the branch, reviewed commit hash, Python version and pip check.
- [ ] Capture pytest totals and the six kWh regression with inputs and formulas.
- [ ] Capture replay totals, /health, /summary and both /analysis sources.
- [ ] Show the ten-meter dashboard, flagged interval, severity and advice.
- [ ] Include the WebSocket telemetry event separately from notification status.
- [ ] Attach the generated PDF comparison and CSV plus completed worker status.
- [ ] Include benchmark output, hardware context, timing boundaries, tariff
      discrepancy and outstanding availability, delivery and database tests.
