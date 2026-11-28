from collections import deque

from review.evidence import ReviewEvidence


def find_complete_assignment(evidence: ReviewEvidence, bindings: dict[str, str]):
    candidates = evidence.candidates
    runners = set(evidence.runner_ids)
    if len(candidates) != len(runners) or len(set(bindings.values())) != len(bindings):
        return None
    if any(oid not in candidates or runner not in candidates[oid]
           for oid, runner in bindings.items()):
        return None

    available = runners - set(bindings.values())
    assigned = dict(bindings)
    owners = {runner: oid for oid, runner in bindings.items()}
    for start in sorted(candidates.keys() - bindings.keys()):
        queue = deque([start])
        seen_observations = {start}
        predecessor = {}
        free_runner = None
        while queue and free_runner is None:
            observation = queue.popleft()
            for runner in sorted(candidates[observation]):
                if runner not in available or runner in predecessor:
                    continue
                predecessor[runner] = observation
                if runner not in owners:
                    free_runner = runner
                    break
                occupant = owners[runner]
                if occupant not in seen_observations:
                    seen_observations.add(occupant)
                    queue.append(occupant)
        if free_runner is None:
            return None
        while free_runner is not None:
            observation = predecessor[free_runner]
            old_runner = assigned.get(observation)
            assigned[observation] = free_runner
            owners[free_runner] = observation
            free_runner = old_runner
    return assigned
