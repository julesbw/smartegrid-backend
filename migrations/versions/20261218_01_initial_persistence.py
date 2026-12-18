"""Initial persistent meter and telemetry schema.

Revision ID: 20261218_01
Revises:
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261218_01"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "meters",
        sa.Column("meter_id", sa.String(length=128), nullable=False),
        sa.Column("building_id", sa.String(length=128), nullable=False),
        sa.Column("site_id", sa.String(length=128), nullable=False),
        sa.Column("building_type", sa.String(length=128), nullable=False),
        sa.Column("floor_area_m2", sa.Float(), nullable=False),
        sa.Column("year_built", sa.Integer(), nullable=False),
        sa.Column("floor_count", sa.Integer(), nullable=False),
        sa.Column("has_solar", sa.Boolean(), nullable=False),
        sa.Column("has_battery", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=True),
        sa.CheckConstraint("length(meter_id) > 0", name="ck_meters_meter_id"),
        sa.CheckConstraint("length(building_id) > 0", name="ck_meters_building_id"),
        sa.CheckConstraint("length(site_id) > 0", name="ck_meters_site_id"),
        sa.CheckConstraint(
            "length(building_type) > 0", name="ck_meters_building_type"
        ),
        sa.CheckConstraint(
            "floor_area_m2 > 0 AND floor_area_m2 <= 1.7976931348623157e308",
            name="ck_meters_floor_area_positive",
        ),
        sa.CheckConstraint(
            "year_built >= 0", name="ck_meters_year_built_nonnegative"
        ),
        sa.CheckConstraint(
            "floor_count > 0", name="ck_meters_floor_count_positive"
        ),
        sa.PrimaryKeyConstraint("meter_id"),
        sa.UniqueConstraint(
            "meter_id", "building_id", name="uq_meters_meter_building"
        ),
    )
    op.create_table(
        "telemetry_readings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("schema_version", sa.String(length=8), nullable=False),
        sa.Column("meter_id", sa.String(length=128), nullable=False),
        sa.Column("building_id", sa.String(length=128), nullable=False),
        # Measurement timezone remains intentionally unassigned.
        sa.Column("timestamp", sa.DateTime(timezone=False), nullable=False),
        # Publisher and ingestion instants use UTC-aware semantics in the ORM.
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("voltage_v", sa.Float(), nullable=False),
        sa.Column("current_a", sa.Float(), nullable=False),
        sa.Column("power_factor", sa.Float(), nullable=False),
        sa.Column("power_w", sa.Float(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=False),
        sa.Column("occupancy", sa.Integer(), nullable=False),
        sa.Column("temperature_c", sa.Float(), nullable=False),
        sa.Column("solar_generation_kwh", sa.Float(), nullable=False),
        sa.Column("battery_charge_kwh", sa.Float(), nullable=False),
        sa.Column("battery_discharge_kwh", sa.Float(), nullable=False),
        sa.Column("battery_soc_kwh", sa.Float(), nullable=False),
        sa.Column("grid_import_kwh", sa.Float(), nullable=False),
        sa.Column("grid_export_kwh", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "schema_version = '1.0'", name="ck_telemetry_schema_version"
        ),
        sa.CheckConstraint("length(meter_id) > 0", name="ck_telemetry_meter_id"),
        sa.CheckConstraint(
            "length(building_id) > 0", name="ck_telemetry_building_id"
        ),
        sa.CheckConstraint(
            "interval_seconds > 0", name="ck_telemetry_interval_positive"
        ),
        sa.CheckConstraint(
            "voltage_v >= 0 AND voltage_v <= 1.7976931348623157e308",
            name="ck_telemetry_voltage_nonnegative",
        ),
        sa.CheckConstraint(
            "current_a >= 0 AND current_a <= 1.7976931348623157e308",
            name="ck_telemetry_current_nonnegative",
        ),
        sa.CheckConstraint(
            "temperature_c >= -1.7976931348623157e308 "
            "AND temperature_c <= 1.7976931348623157e308",
            name="ck_telemetry_temperature_finite",
        ),
        sa.CheckConstraint(
            "power_factor >= 0 AND power_factor <= 1",
            name="ck_telemetry_power_factor_range",
        ),
        sa.CheckConstraint(
            "power_w >= 0 AND power_w <= 1.7976931348623157e308",
            name="ck_telemetry_power_nonnegative",
        ),
        sa.CheckConstraint(
            "energy_kwh >= 0 AND energy_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_energy_nonnegative",
        ),
        sa.CheckConstraint(
            "occupancy >= 0", name="ck_telemetry_occupancy_nonnegative"
        ),
        sa.CheckConstraint(
            "solar_generation_kwh >= 0 AND solar_generation_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_solar_nonnegative",
        ),
        sa.CheckConstraint(
            "battery_charge_kwh >= 0 AND battery_charge_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_charge_nonnegative",
        ),
        sa.CheckConstraint(
            "battery_discharge_kwh >= 0 AND battery_discharge_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_discharge_nonnegative",
        ),
        sa.CheckConstraint(
            "battery_soc_kwh >= 0 AND battery_soc_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_soc_nonnegative",
        ),
        sa.CheckConstraint(
            "grid_import_kwh >= 0 AND grid_import_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_grid_import_nonnegative",
        ),
        sa.CheckConstraint(
            "grid_export_kwh >= 0 AND grid_export_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_grid_export_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["meter_id", "building_id"],
            ["meters.meter_id", "meters.building_id"],
            name="fk_telemetry_meter_building",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "meter_id", "timestamp", name="uq_telemetry_meter_timestamp"
        ),
    )
    op.create_index(
        "ix_telemetry_timestamp_meter",
        "telemetry_readings",
        ["timestamp", "meter_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_telemetry_timestamp_meter", table_name="telemetry_readings")
    op.drop_table("telemetry_readings")
    op.drop_table("meters")
