"""Merge the two 0005 branches: identity/orgs/acknowledgements (TEN-02/03/08, Aya 1) and the
outbox relay + job metrics chain (PLT-04/PLT-06, Wassim). Both revise 0004_decisions and touch
disjoint tables, functions and grants, so the merge has no schema of its own. Whichever of the two
pull requests reaches `develop` second carries this revision.
"""

from __future__ import annotations

revision = "0007_merge_identity_outbox"
down_revision = ("0006_job_metrics", "0005_identity_orgs_acks")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
