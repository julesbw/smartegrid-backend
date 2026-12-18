from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime


class MeterRecord(Base):
    __tablename__ = "meters"
    __table_args__ = (
        UniqueConstraint(
            "meter_id", "building_id", name="uq_meters_meter_building"
        ),
        CheckConstraint("length(meter_id) > 0", name="ck_meters_meter_id"),
        CheckConstraint("length(building_id) > 0", name="ck_meters_building_id"),
        CheckConstraint("length(site_id) > 0", name="ck_meters_site_id"),
        CheckConstraint("length(building_type) > 0", name="ck_meters_building_type"),
        CheckConstraint(
            "floor_area_m2 > 0 AND floor_area_m2 <= 1.7976931348623157e308",
            name="ck_meters_floor_area_positive",
        ),
        CheckConstraint("year_built >= 0", name="ck_meters_year_built_nonnegative"),
        CheckConstraint("floor_count > 0", name="ck_meters_floor_count_positive"),
    )

    meter_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    building_id: Mapped[str] = mapped_column(String(128), nullable=False)
    site_id: Mapped[str] = mapped_column(String(128), nullable=False)
    building_type: Mapped[str] = mapped_column(String(128), nullable=False)
    floor_area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    year_built: Mapped[int] = mapped_column(Integer, nullable=False)
    floor_count: Mapped[int] = mapped_column(Integer, nullable=False)
    has_solar: Mapped[bool] = mapped_column(Boolean, nullable=False)
    has_battery: Mapped[bool] = mapped_column(Boolean, nullable=False)
    name: Mapped[str | None] = mapped_column(String(256), nullable=True)


class TelemetryRecord(Base):
    __tablename__ = "telemetry_readings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["meter_id", "building_id"],
            ["meters.meter_id", "meters.building_id"],
            name="fk_telemetry_meter_building",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "meter_id", "timestamp", name="uq_telemetry_meter_timestamp"
        ),
        CheckConstraint("schema_version = '1.0'", name="ck_telemetry_schema_version"),
        CheckConstraint("length(meter_id) > 0", name="ck_telemetry_meter_id"),
        CheckConstraint("length(building_id) > 0", name="ck_telemetry_building_id"),
        CheckConstraint("interval_seconds > 0", name="ck_telemetry_interval_positive"),
        CheckConstraint(
            "voltage_v >= 0 AND voltage_v <= 1.7976931348623157e308",
            name="ck_telemetry_voltage_nonnegative",
        ),
        CheckConstraint(
            "current_a >= 0 AND current_a <= 1.7976931348623157e308",
            name="ck_telemetry_current_nonnegative",
        ),
        CheckConstraint(
            "temperature_c >= -1.7976931348623157e308 "
            "AND temperature_c <= 1.7976931348623157e308",
            name="ck_telemetry_temperature_finite",
        ),
        CheckConstraint(
            "power_factor >= 0 AND power_factor <= 1",
            name="ck_telemetry_power_factor_range",
        ),
        CheckConstraint(
            "power_w >= 0 AND power_w <= 1.7976931348623157e308",
            name="ck_telemetry_power_nonnegative",
        ),
        CheckConstraint(
            "energy_kwh >= 0 AND energy_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_energy_nonnegative",
        ),
        CheckConstraint("occupancy >= 0", name="ck_telemetry_occupancy_nonnegative"),
        CheckConstraint(
            "solar_generation_kwh >= 0 AND solar_generation_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_solar_nonnegative",
        ),
        CheckConstraint(
            "battery_charge_kwh >= 0 AND battery_charge_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_charge_nonnegative",
        ),
        CheckConstraint(
            "battery_discharge_kwh >= 0 AND battery_discharge_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_discharge_nonnegative",
        ),
        CheckConstraint(
            "battery_soc_kwh >= 0 AND battery_soc_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_battery_soc_nonnegative",
        ),
        CheckConstraint(
            "grid_import_kwh >= 0 AND grid_import_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_grid_import_nonnegative",
        ),
        CheckConstraint(
            "grid_export_kwh >= 0 AND grid_export_kwh <= 1.7976931348623157e308",
            name="ck_telemetry_grid_export_nonnegative",
        ),
        Index("ix_telemetry_timestamp_meter", "timestamp", "meter_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    schema_version: Mapped[str] = mapped_column(String(8), nullable=False)
    meter_id: Mapped[str] = mapped_column(String(128), nullable=False)
    building_id: Mapped[str] = mapped_column(String(128), nullable=False)
    # Dataset timezone has not been confirmed. Measurement timestamps remain naive.
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    # Publisher and backend ingestion instants are normalized and returned as UTC.
    published_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    voltage_v: Mapped[float] = mapped_column(Float, nullable=False)
    current_a: Mapped[float] = mapped_column(Float, nullable=False)
    power_factor: Mapped[float] = mapped_column(Float, nullable=False)
    power_w: Mapped[float] = mapped_column(Float, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    occupancy: Mapped[int] = mapped_column(Integer, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    solar_generation_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    battery_charge_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    battery_discharge_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    battery_soc_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    grid_import_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    grid_export_kwh: Mapped[float] = mapped_column(Float, nullable=False)
