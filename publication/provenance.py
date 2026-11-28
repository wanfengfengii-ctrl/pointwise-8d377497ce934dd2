from dataclasses import dataclass

from operations.contract import Problem
from timing.observations import get_observation


@dataclass(frozen=True)
class ResultRow:
    runner_id: str
    observation_id: str
    seconds: int
    decision_id: str


def build_result_row(database, group_id, decision):
    if decision.group_id != group_id:
        raise Problem(409, 'decision_group_mismatch')
    observation = get_observation(database, group_id, decision.observation_id)
    if observation is None:
        raise Problem(409, 'provenance_missing')
    return ResultRow(decision.runner_id, observation.observation_id, observation.seconds,
                     decision.request_id)
