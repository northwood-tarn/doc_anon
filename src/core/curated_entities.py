from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

from .types import EntityType  # PERSON, ORG, etc.


@dataclass(frozen=True)
class CuratedEntity:
    id: str
    phrase: str
    entity_type: EntityType
    relation: str
    canonical: str


# You can either keep this list in code ...
_CURATED_FALLBACK: list[CuratedEntity] = [
    CuratedEntity("aurora_marketing_company", "Aurora Marketing", "ORG", "aurora_company", "Aurora Marketing Pty Ltd"),
    CuratedEntity("aurora_marketing_pty_ltd", "Aurora Marketing Pty Ltd", "ORG", "aurora_company", "Aurora Marketing Pty Ltd"),
    CuratedEntity("leann_webb", "Leann Webb", "PERSON", "aurora_staff", "Leann Webb"),
    CuratedEntity("helen_pace", "Helen Pace", "PERSON", "aurora_staff", "Helen Pace"),
    CuratedEntity("natalie_arad", "Natalie Arad", "PERSON", "aurora_staff", "Natalie Arad"),
    CuratedEntity("apmp_anz", "APMP ANZ", "ORG", "partner", "APMP ANZ"),
    CuratedEntity("qmca", "Queensland Major Contractors Association", "ORG", "partner", "QMCA"),
    CuratedEntity("qmca_short", "QMCA", "ORG", "partner", "QMCA"),
    CuratedEntity("jon_davies", "Jon Davies", "PERSON", "partner", "Jon Davies"),
    CuratedEntity("bae_systems_aus", "BAE Systems Australia", "ORG", "client", "BAE Systems Australia"),
    CuratedEntity("cpb_contractors", "CPB Contractors", "ORG", "client", "CPB Contractors"),
    CuratedEntity("brendan_sowry", "Brendan Sowry", "PERSON", "client", "Brendan Sowry"),
    CuratedEntity("downer_group", "Downer", "ORG", "client", "Downer Group"),
    CuratedEntity("john_holland", "John Holland", "ORG", "client", "John Holland"),
    CuratedEntity("lendlease", "Lendlease", "ORG", "client", "Lendlease"),
    CuratedEntity("alstom", "Alstom", "ORG", "client", "Alstom"),
    CuratedEntity("team_downer_msp", "Team Downer MSP", "ORG", "client", "Team Downer MSP"),
    CuratedEntity("andrew_harmer", "Andrew Harmer", "PERSON", "client", "Andrew Harmer"),
    CuratedEntity("mcr_defence", "McR Defence", "ORG", "client", "McR Defence"),
    CuratedEntity("martin_de_domenico", "Martin De Domenico", "PERSON", "client", "Martin De Domenico"),
    CuratedEntity("chc_helicopter", "CHC Helicopter", "ORG", "client", "CHC Helicopter"),
    CuratedEntity("sarah_conley", "Sarah Conley", "PERSON", "client", "Sarah Conley"),
    CuratedEntity("behind_closed_doors", "Behind Closed Doors", "ORG", "publication", "Behind Closed Doors"),
]


def load_curated_entities(csv_path: Path | None = None) -> List[CuratedEntity]:
    """
    Load curated entities from CSV if available, otherwise fall back to the
    built-in list above. This keeps the app offline and deterministic.
    """
    if csv_path is None:
        # Default location under project root, adjust if needed.
        csv_path = Path(__file__).parent.parent / "data" / "aurora_entities.csv"

    if not csv_path.exists():
        return list(_CURATED_FALLBACK)

    import csv

    result: list[CuratedEntity] = []
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                result.append(
                    CuratedEntity(
                        id=row["id"].strip(),
                        phrase=row["phrase"].strip(),
                        entity_type=row["entity_type"].strip(),  # type: ignore[arg-type]
                        relation=row.get("relation", "").strip(),
                        canonical=row.get("canonical", "").strip() or row["phrase"].strip(),
                    )
                )
            except Exception:
                # If a row is malformed, skip it rather than breaking anonymisation.
                continue

    return result