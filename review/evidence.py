from dataclasses import asdict, dataclass, replace

from operations.contract import Problem
from operations.cutoff import get_cutoff
from roster.entries import RosterEntry
from roster.freeze import get_frozen_roster
from timing.candidates import CandidateSet, validate_candidates
from timing.observations import Observation, get_observation
from timing.receipts import read_candidate_revisions


@dataclass(frozen=True)
class ReviewEvidence:
    group_id: str
    members: tuple[RosterEntry, ...]
    observations: tuple[Observation, ...]
    candidates: dict[str, CandidateSet]

    @property
    def runner_ids(self):
        return tuple(member.runner_id for member in self.members)

    def original_payload(self, *, include_candidate_snapshot=True):
        payload = {
            'group_id': self.group_id,
            'members': [asdict(member) for member in self.members],
            'observations': [asdict(observation) for observation in self.observations],
        }
        if include_candidate_snapshot:
            payload['candidate_snapshot'] = self.candidates
        return payload

    @classmethod
    def from_payload(cls, payload):
        members = tuple(RosterEntry(**member) for member in payload['members'])
        observations = tuple(
            Observation(item['group_id'], item['observation_id'], item['seconds'],
                        tuple(item['candidates']))
            for item in payload['observations']
        )
        evidence = _assemble(payload['group_id'], members, observations)
        snapshot = payload.get('candidate_snapshot')
        if snapshot is None:
            return evidence
        if not isinstance(snapshot, dict) or snapshot.keys() != evidence.candidates.keys():
            raise Problem(409, 'evidence_inconsistent')
        return replace(evidence, candidates={
            oid: validate_candidates(candidates, evidence.runner_ids)
            for oid, candidates in snapshot.items()
        })


def _assemble(group_id, members, observations):
    runner_ids = {member.runner_id for member in members}
    observation_ids = {observation.observation_id for observation in observations}
    if (not members or len(runner_ids) != len(members)
            or len(observation_ids) != len(observations)
            or len(observations) != len(members)
            or any(item.group_id != group_id for item in observations)):
        raise Problem(409, 'evidence_inconsistent')
    candidates = {
        item.observation_id: validate_candidates(item.candidates, runner_ids)
        for item in observations
    }
    return ReviewEvidence(group_id, members, observations, candidates)


def assemble_review_evidence(database, group_id):
    cutoff = get_cutoff(database, group_id)
    if cutoff is None:
        raise Problem(409, 'cutoff_required', state='not_ready')
    roster = get_frozen_roster(database, group_id)
    observations = tuple(get_observation(database, group_id, oid) for oid in cutoff.observation_ids)
    if roster is None or any(observation is None for observation in observations):
        raise Problem(409, 'evidence_inconsistent')
    evidence = _assemble(group_id, roster.members, observations)
    revisions = read_candidate_revisions(database, group_id)
    return replace(evidence, candidates={**evidence.candidates, **revisions})
