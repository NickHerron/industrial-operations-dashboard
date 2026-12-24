"""Domain constants and enumerations for the Redcedar Valve Works demo plant.

These values are the vocabulary shared by the schema, simulator, KPI engine,
and API. They are not UI labels invented at render time.
"""

from __future__ import annotations

from enum import Enum


class MachineStatus(str, Enum):
    RUNNING = "running"
    IDLE = "idle"
    BLOCKED = "blocked"
    DOWN = "down"
    CHANGEOVER = "changeover"


class OrderStatus(str, Enum):
    PLANNED = "planned"
    RELEASED = "released"
    IN_PROCESS = "in_process"
    COMPLETE = "complete"
    HELD = "held"


class AndonSeverity(str, Enum):
    INFO = "info"
    WATCH = "watch"
    STOP = "stop"
    QUALITY = "quality"


class AndonKind(str, Enum):
    MACHINE_DOWN = "machine_down"
    CHANGEOVER = "changeover"
    BLOCKED = "blocked"
    QUALITY_HOLD = "quality_hold"
    MATERIAL_SHORT = "material_short"
    RESUMED = "resumed"


# Statuses that count as availability loss after clipping and union.
# Blocked and idle reduce output and feed bottleneck signals; they are not
# mixed into downtime minutes, so a blocked machine is not counted twice.
DOWNTIME_STATUSES = frozenset({MachineStatus.DOWN, MachineStatus.CHANGEOVER})

MACHINE_STATUSES = tuple(status.value for status in MachineStatus)

REASON_CODES: dict[str, str] = {
    "BRK-MECH": "Mechanical breakdown",
    "BRK-ELEC": "Electrical fault",
    "BRK-HYD": "Hydraulic or pneumatic fault",
    "TOOL-FAIL": "Tooling failure",
    "MAT-SHORT": "Material shortage",
    "QUAL-HOLD": "Quality hold",
    "NO-OPER": "No operator at station",
    "CHG-OVER": "Planned changeover",
    "UTIL": "Utilities interruption",
    "SET-ADJ": "Setup adjustment after first-piece fail",
}

DEFECT_CODES: dict[str, str] = {
    "DIM-OD": "Outside diameter out of tolerance",
    "DIM-THD": "Thread gauge reject",
    "SURF-FIN": "Surface finish reject",
    "LEAK": "Hydro test leak",
    "TORQUE": "Torque out of window",
    "ASSY-MISS": "Missing component",
    "COAT": "Coating defect",
    "MARK": "Marking or label error",
}

PLANT_TIMEZONE = "America/Chicago"
PLANT_CODE = "RCVW"
PLANT_NAME = "Redcedar Valve Works"

# Shift windows in plant local time. Night shift crosses midnight.
SHIFTS: tuple[dict[str, str], ...] = (
    {"code": "A", "name": "Day", "start": "06:00", "end": "14:00"},
    {"code": "B", "name": "Afternoon", "start": "14:00", "end": "22:00"},
    {"code": "C", "name": "Night", "start": "22:00", "end": "06:00"},
)

# Minutes excluded from planned production time in each shift (paid meal/break).
SHIFT_BREAK_MINUTES = 20
