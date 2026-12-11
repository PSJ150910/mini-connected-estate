"""The DATABASE DESIGN: one Python class = one table.

SQLModel turns these classes into real database tables for us.
Field(primary_key=True)  -> the unique ID of each row (like a roll number)
Field(foreign_key=...)   -> a link to a row in another table
"""

from datetime import datetime

from sqlmodel import Field, SQLModel


class Site(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "GFA"
    name: str


class Building(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "B1"
    name: str
    site_id: str = Field(foreign_key="site.id")


class Room(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "B1-101"
    name: str
    building_id: str = Field(foreign_key="building.id")


class Asset(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "AHU-02"
    name: str
    asset_type: str  # "AHU"
    room_id: str = Field(foreign_key="room.id")
    building_id: str = Field(foreign_key="building.id")


class Sensor(SQLModel, table=True):
    """One BMS 'point': one thing that is measured, e.g. Classroom 1 temperature."""

    id: str = Field(primary_key=True)  # the BMS column name, "BLKA_GF_CLS01_ZoneTemp"
    measure: str  # "ZoneTemp", "CO2", "Occ", "SAT", "FanStatus", "kWh"
    room_id: str | None = Field(default=None, foreign_key="room.id")
    asset_id: str | None = Field(default=None, foreign_key="asset.id")


class Reading(SQLModel, table=True):
    """One value from one sensor at one time. This table is BIG (about 1 million rows)."""

    sensor_id: str = Field(foreign_key="sensor.id", primary_key=True)
    timestamp: datetime = Field(primary_key=True)
    value: float


class WorkOrder(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "WO-26001"
    raised: datetime | None
    completed: datetime | None
    date_warning: str  # e.g. "day and month may be swapped"
    asset_id: str | None = Field(default=None, foreign_key="asset.id")
    room_id: str | None = Field(default=None, foreign_key="room.id")
    raw_asset_name: str  # what the CAFM user typed, kept for checking
    raw_location: str
    problem: str
    priority: str
    status: str
    contractor: str
    cost: float | None


class Document(SQLModel, table=True):
    id: str = Field(primary_key=True)  # the file name
    doc_type: str  # "Gas Safety Certificate"
    area_text: str  # what the document calls the asset or area
    inspected: datetime | None
    next_due: datetime | None  # empty = never expires (manuals)


class DocumentLink(SQLModel, table=True):
    """Which asset or building each document is about.
    One document can cover two assets (the AHU 1 & 2 manual), so this is its own table."""

    document_id: str = Field(foreign_key="document.id", primary_key=True)
    entity_id: str = Field(primary_key=True)  # "AHU-01" or "B2"
    entity_kind: str  # "asset" or "building"


class Alias(SQLModel, table=True):
    """Every messy name we have seen, and the official ID it means (from match_ids.py)."""

    source: str = Field(primary_key=True)
    raw_name: str = Field(primary_key=True)
    official_id: str
    confidence: int
    method: str


# ---------------------------------------------------------------
# MODULE 5: early warning
# ---------------------------------------------------------------
class LiveReading(SQLModel, table=True):
    """A reading that arrived through the live MQTT stream (Module 5).
    Kept apart from the historical Reading table so a replay never overwrites history."""

    sensor_id: str = Field(foreign_key="sensor.id", primary_key=True)
    received_at: datetime = Field(primary_key=True)  # when OUR twin received it
    timestamp: datetime  # the time the sensor says it measured
    value: float
    # (sensor + received time) is the key, so in PostgreSQL this table can become a
    #  TimescaleDB "hypertable", which is built for exactly this kind of time data)


class Alert(SQLModel, table=True):
    """Something unusual that a person should look at."""

    id: int | None = Field(default=None, primary_key=True)
    rule: str  # "TEMP-HIGH", "ENERGY-HIGH", "FLATLINE", "SILENT", "DRIFT", "ML-ODD"
    source: str  # "history" (batch job) or "live" (MQTT stream)
    status: str = "open"  # "open" or "closed"
    severity: str  # "high", "medium", "low"
    building_id: str | None = Field(default=None, foreign_key="building.id")
    room_id: str | None = Field(default=None, foreign_key="room.id")
    asset_id: str | None = Field(default=None, foreign_key="asset.id")
    sensor_id: str | None = None
    started: datetime
    ended: datetime | None = None
    raised_at: datetime  # when the twin raised it
    readings: int  # how many readings were unusual
    worst_value: float | None = None
    expected_value: float | None = None
    message: str
    extra_kwh: float | None = None  # wasted energy
    extra_cost_gbp: float | None = None
    extra_co2_kg: float | None = None


# ---------------------------------------------------------------
# MODULE 6: compliance register (the golden thread)
# ---------------------------------------------------------------
class ComplianceType(SQLModel, table=True):
    """One kind of check the law requires, and how often (from data/reference)."""

    code: str = Field(primary_key=True)  # "GAS"
    name: str  # "Gas safety check"
    applies_to: str  # an asset type ("BLR") or "building"
    frequency_months: int  # 12
    document_pattern: str  # words that identify the certificate, "gas safety"
    legislation: str
    why_it_matters: str


class Certificate(SQLModel, table=True):
    """One compliance certificate, with the facts READ OUT OF the PDF.
    Rows are never deleted: an old certificate becomes 'superseded', a wrong one
    'withdrawn'. That history is what makes the thread traceable."""

    id: str = Field(primary_key=True)  # the PDF file name
    compliance_type: str = Field(foreign_key="compliancetype.code")
    entity_id: str  # "BLR-02" or "B2": the ONE ID from Module 2
    entity_kind: str  # "asset" or "building"
    building_id: str = Field(foreign_key="building.id")
    cert_no: str
    issuer: str
    engineer: str
    result: str  # "Satisfactory", "Satisfactory with observations", ...
    area_text: str  # what the certificate calls the asset
    issued: datetime  # date of inspection
    expires_printed: datetime | None  # "Next inspection due" as printed
    expires_by_rule: datetime  # issued + the legal frequency
    state: str = "current"  # "current", "superseded" or "withdrawn"
    superseded_by: str | None = None
    file_sha256: str  # fingerprint of the PDF: proves the file was not changed
    warnings: str = ""  # anything odd found while reading the PDF
