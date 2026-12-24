"""Static definition of the fictional Redcedar Valve Works demo plant.

The plant is simulated. Names, rates, and reason codes are teaching fixtures,
not a connection to a real factory.
"""

from __future__ import annotations

from app.domain import PLANT_CODE, PLANT_NAME, PLANT_TIMEZONE

PLANT = {
    "code": PLANT_CODE,
    "name": PLANT_NAME,
    "timezone": PLANT_TIMEZONE,
    "simulated": True,
}

# ideal_cycle_seconds is the engineered cycle at the constraint-capable rate.
# takt_seconds is the customer takt used for output vs demand comparisons.
LINES: list[dict] = [
    {
        "code": "MC-1",
        "name": "Body machining",
        "process": "Cut, turn, mill, inspect valve bodies",
        "takt_seconds": 48.0,
        "ideal_cycle_seconds": 42.0,
        "sequence": 1,
        "stations": [
            {"code": "MC-1-CUT", "name": "Cut-off", "sequence": 1, "ideal_cycle_seconds": 36.0, "buffer_capacity": 10},
            {"code": "MC-1-TRN", "name": "Turning", "sequence": 2, "ideal_cycle_seconds": 42.0, "buffer_capacity": 8},
            {"code": "MC-1-MIL", "name": "Milling", "sequence": 3, "ideal_cycle_seconds": 40.0, "buffer_capacity": 8},
            {"code": "MC-1-INS", "name": "In-process inspect", "sequence": 4, "ideal_cycle_seconds": 28.0, "buffer_capacity": 6},
        ],
    },
    {
        "code": "AS-2",
        "name": "Valve assembly",
        "process": "Kit, assemble, torque, hydro test",
        "takt_seconds": 55.0,
        "ideal_cycle_seconds": 50.0,
        "sequence": 2,
        "stations": [
            {"code": "AS-2-KIT", "name": "Kitting", "sequence": 1, "ideal_cycle_seconds": 38.0, "buffer_capacity": 12},
            {"code": "AS-2-ASM", "name": "Assembly", "sequence": 2, "ideal_cycle_seconds": 50.0, "buffer_capacity": 8},
            {"code": "AS-2-TRQ", "name": "Torque", "sequence": 3, "ideal_cycle_seconds": 34.0, "buffer_capacity": 6},
            {"code": "AS-2-HYD", "name": "Hydro test", "sequence": 4, "ideal_cycle_seconds": 46.0, "buffer_capacity": 6},
        ],
    },
    {
        "code": "PK-3",
        "name": "Finish and pack-out",
        "process": "Wash, coat, mark, pack",
        "takt_seconds": 40.0,
        "ideal_cycle_seconds": 36.0,
        "sequence": 3,
        "stations": [
            {"code": "PK-3-WSH", "name": "Wash", "sequence": 1, "ideal_cycle_seconds": 30.0, "buffer_capacity": 10},
            {"code": "PK-3-COT", "name": "Coat", "sequence": 2, "ideal_cycle_seconds": 36.0, "buffer_capacity": 8},
            {"code": "PK-3-MRK", "name": "Mark and label", "sequence": 3, "ideal_cycle_seconds": 22.0, "buffer_capacity": 8},
            {"code": "PK-3-PCK", "name": "Pack", "sequence": 4, "ideal_cycle_seconds": 32.0, "buffer_capacity": 10},
        ],
    },
]

SKUS = (
    {"sku": "BV-200-CS", "name": "2 in carbon steel ball valve"},
    {"sku": "BV-200-SS", "name": "2 in stainless ball valve"},
    {"sku": "BV-300-CS", "name": "3 in carbon steel ball valve"},
)
