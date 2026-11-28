from dataclasses import dataclass

from operations.contract import Problem
from operations.cutoff import get_cutoff
from review.decisions import Decision
from roster.freeze import get_frozen_roster


@dataclass(frozen=True)
class PublicationReadiness:
    ready: bool
    missing_observations: tuple[str, ...]
    missing_runners: tuple[str, ...]
    decisions: tuple[Decision, ...]


def check_publication_readiness(database, group_id, decisions):
    roster = get_frozen_roster(database, group_id)
    cutoff = get_cutoff(database, group_id)
    if roster is None or cutoff is None:
        raise Problem(409, 'cutoff_required', state='not_ready')
    expected_observations = set(cutoff.observation_ids)
    expected_runners = set(roster.runner_ids)
    observations = {item.observation_id for item in decisions}
    runners = {item.runner_id for item in decisions}
    if (any(item.group_id != group_id for item in decisions)
            or not observations <= expected_observations or not runners <= expected_runners
            or len(decisions) != len(observations) or len(decisions) != len(runners)
            or len({item.request_id for item in decisions}) != len(decisions)):
        raise Problem(409, 'decisions_inconsistent')
    missing_obs = tuple(sorted(expected_observations - observations))
    missing_runners = tuple(sorted(expected_runners - runners))
    return PublicationReadiness(not missing_obs and not missing_runners, missing_obs,
                                missing_runners, tuple(decisions))
