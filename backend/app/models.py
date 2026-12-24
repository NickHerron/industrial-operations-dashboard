"""SQLAlchemy models for lines, stations, machines, orders, events, and defects.

Time is stored as timezone-aware UTC. Display conversion happens at the API
boundary using the documented plant timezone.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.domain import MACHINE_STATUSES
from app.timeutil import ensure_utc


class UTCDateTime(TypeDecorator):
    """Store timezone-aware UTC values and return aware UTC values on every dialect."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        return ensure_utc(value)

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        return ensure_utc(value)


class Base(DeclarativeBase):
    pass


class Plant(Base):
    __tablename__ = "plants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    lines: Mapped[list["Line"]] = relationship(back_populates="plant")


class Line(Base):
    __tablename__ = "lines"
    __table_args__ = (UniqueConstraint("plant_id", "code", name="uq_line_plant_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    process: Mapped[str] = mapped_column(String(80), nullable=False)
    takt_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    ideal_cycle_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)

    plant: Mapped[Plant] = relationship(back_populates="lines")
    stations: Mapped[list["Station"]] = relationship(back_populates="line")
    orders: Mapped[list["ProductionOrder"]] = relationship(back_populates="line")


class Station(Base):
    __tablename__ = "stations"
    __table_args__ = (
        UniqueConstraint("line_id", "code", name="uq_station_line_code"),
        UniqueConstraint("line_id", "sequence", name="uq_station_line_sequence"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    ideal_cycle_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    buffer_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=8)

    line: Mapped[Line] = relationship(back_populates="stations")
    machines: Mapped[list["Machine"]] = relationship(back_populates="station")


class Machine(Base):
    __tablename__ = "machines"
    __table_args__ = (
        UniqueConstraint("station_id", "code", name="uq_machine_station_code"),
        CheckConstraint(
            "current_status IN ('running','idle','blocked','down','changeover')",
            name="ck_machine_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    current_status: Mapped[str] = mapped_column(String(16), nullable=False, default="idle")
    current_reason_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    station: Mapped[Station] = relationship(back_populates="machines")
    state_intervals: Mapped[list["MachineStateInterval"]] = relationship(back_populates="machine")


class ProductionOrder(Base):
    __tablename__ = "production_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), nullable=False)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    sku: Mapped[str] = mapped_column(String(32), nullable=False)
    product_name: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity_planned: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="planned")
    planned_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    planned_end: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    actual_start: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    actual_end: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    line: Mapped[Line] = relationship(back_populates="orders")

    __table_args__ = (
        CheckConstraint("quantity_planned > 0", name="ck_order_qty_planned"),
        CheckConstraint("quantity_completed >= 0", name="ck_order_qty_completed"),
        CheckConstraint(
            "status IN ('planned','released','in_process','complete','held')",
            name="ck_order_status",
        ),
    )


class MachineStateInterval(Base):
    """Half-open interval [started_at, ended_at) of one machine status.

    An open interval has ended_at NULL and is treated as ending at query time.
    Downtime accounting unions overlapping downtime intervals per machine so a
    stop that spans two report buckets is never counted twice.
    """

    __tablename__ = "machine_state_intervals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running','idle','blocked','down','changeover')",
            name="ck_interval_status",
        ),
        CheckConstraint(
            "ended_at IS NULL OR ended_at > started_at",
            name="ck_interval_order",
        ),
        Index("ix_interval_machine_started", "machine_id", "started_at"),
        Index("ix_interval_status_started", "status", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("production_orders.id"), nullable=True)

    machine: Mapped[Machine] = relationship(back_populates="state_intervals")


class ProductionCycle(Base):
    """One completed piece at a station. Good cycles have is_good true."""

    __tablename__ = "production_cycles"
    __table_args__ = (
        Index("ix_cycle_station_completed", "station_id", "completed_at"),
        Index("ix_cycle_line_completed", "line_id", "completed_at"),
        CheckConstraint("cycle_seconds > 0", name="ck_cycle_seconds"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), nullable=False)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), nullable=False)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("production_orders.id"), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    cycle_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    is_good: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Defect(Base):
    __tablename__ = "defects"
    __table_args__ = (
        Index("ix_defect_station_detected", "station_id", "detected_at"),
        Index("ix_defect_line_detected", "line_id", "detected_at"),
        CheckConstraint("quantity > 0", name="ck_defect_qty"),
        CheckConstraint(
            "disposition IN ('scrap','rework','hold')",
            name="ck_defect_disposition",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), nullable=False)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), nullable=False)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False)
    cycle_id: Mapped[Optional[int]] = mapped_column(ForeignKey("production_cycles.id"), nullable=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("production_orders.id"), nullable=True)
    defect_code: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    disposition: Mapped[str] = mapped_column(String(16), nullable=False, default="scrap")


class QueueSample(Base):
    """Work-in-process waiting ahead of a station, sampled on a fixed cadence."""

    __tablename__ = "queue_samples"
    __table_args__ = (
        Index("ix_queue_station_sampled", "station_id", "sampled_at"),
        CheckConstraint("queue_length >= 0", name="ck_queue_length"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), nullable=False)
    sampled_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    queue_length: Mapped[int] = mapped_column(Integer, nullable=False)


class AndonEvent(Base):
    __tablename__ = "andon_events"
    __table_args__ = (
        Index("ix_andon_raised", "raised_at"),
        Index("ix_andon_line_raised", "line_id", "raised_at"),
        CheckConstraint(
            "severity IN ('info','watch','stop','quality')",
            name="ck_andon_severity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), nullable=False)
    station_id: Mapped[Optional[int]] = mapped_column(ForeignKey("stations.id"), nullable=True)
    machine_id: Mapped[Optional[int]] = mapped_column(ForeignKey("machines.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raised_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    cleared_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class SchemaMeta(Base):
    """Seed and schema bookkeeping so a restart does not duplicate history."""

    __tablename__ = "schema_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


# Imported for documentation of the allowed status vocabulary.
assert MACHINE_STATUSES == ("running", "idle", "blocked", "down", "changeover")
