from contextlib import closing

from operations.close import initialize_closures
from operations.cutoff import initialize_cutoffs
from operations.start import initialize_timing_windows
from operations.storage import open_database, write_transaction
from publication.receipts import initialize_publication_receipts
from publication.results import initialize_results
from review.decisions import initialize_decisions
from review.receipts import initialize_review_receipts
from review.worksets import initialize_worksets
from roster.entries import initialize_entries
from roster.freeze import initialize_frozen_rosters
from roster.groups import initialize_groups
from timing.amendments import initialize_amendments
from timing.observations import initialize_observations
from timing.receipts import initialize_timing_receipts


def initialize_event_database(path):
    with closing(open_database(path)) as database, write_transaction(database):
        initialize_groups(database)
        initialize_entries(database)
        initialize_frozen_rosters(database)
        initialize_timing_windows(database)
        initialize_observations(database)
        initialize_cutoffs(database)
        initialize_amendments(database)
        initialize_timing_receipts(database)
        initialize_results(database)
        initialize_publication_receipts(database)
        initialize_closures(database)


def initialize_review_database(path):
    with closing(open_database(path)) as database, write_transaction(database):
        initialize_worksets(database)
        initialize_review_receipts(database)
        initialize_decisions(database)
