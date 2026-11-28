from operations.contract import Problem, require_text


CandidateSet = tuple[str, ...]


def normalize_candidates(values) -> CandidateSet:
    if not isinstance(values, (list, tuple)) or not values:
        raise Problem(400, 'candidates_required')
    return tuple(sorted({require_text(value, 'candidates') for value in values}))


def validate_candidates(values, runner_ids) -> CandidateSet:
    candidates = normalize_candidates(values)
    outside = sorted(set(candidates).difference(runner_ids))
    if outside:
        raise Problem(400, 'foreign_candidates', runners=outside)
    return candidates
