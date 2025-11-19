from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional


@dataclass
class AnonymisationContext:
    # existing fields / __init__ / whatever you already have

    def map_entity(self, raw_text: str, tag: str) -> str:
        """
        Return the anonymisation token for a given raw text and entity tag.

        For now this keeps behaviour simple and aligned with tests:
        always return the tag (e.g. 'URL#', 'Name#', etc.), while
        storing the mapping in entity_map for possible future use.
        """
        # If you want to track consistent mappings, use entity_map.
        # Key can be (raw_text, tag) to disambiguate.
        if hasattr(self, "entity_map") and self.entity_map is not None:
            key = (raw_text, tag)
            if key not in self.entity_map:
                self.entity_map[key] = tag
        return tag
    document_path: Optional[Path] = None
    applicant_seen: bool = False
    entity_map: Dict[str, str] = field(default_factory=dict)