"""Which entries the lists set aside behind the more important ones.

The extraction stores everyday objects and unnamed places although the prompt asks it not
to, and code cannot tell them apart by name. How much the notes say about an entry can.
Nothing is deleted, and lookup finds the entries as before. Callers pass only notes
visible at the reading position, so an entry's rank never hints at later content.
"""

from app.extraction_schemas import EntityType

MINOR_ENTRY_TYPES = frozenset({EntityType.OBJECT, EntityType.PLACE})
MINOR_ENTRY_MAX_FACTS = 1


def is_minor_entry(entity_type: str, *, fact_count: int, has_relationship: bool) -> bool:
    return (
        entity_type in MINOR_ENTRY_TYPES
        and fact_count <= MINOR_ENTRY_MAX_FACTS
        and not has_relationship
    )
