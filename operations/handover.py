from dataclasses import dataclass

from operations.contract import Problem
from operations.storage import read_transaction
from roster.groups import get_group
from timing.amendments import list_known_amendments, list_pending_amendments


@dataclass(frozen=True)
class Handover:
    group_id: str
    review_status: str
    pending: list[dict]
    known_amendments: list[dict]
    unresolved: list[str] | None
    decisions: list[dict] | None


def build_handover(database, group_id, read_sheet):
    if get_group(database, group_id) is None:
        raise Problem(404, 'group_unknown')
    sheet = read_sheet(group_id)
    with read_transaction(database):
        pending = list_pending_amendments(database, group_id)
        known = list_known_amendments(database, group_id)
    return Handover(group_id, sheet['status'], pending, known,
                    sheet.get('unresolved'), sheet.get('decisions'))
