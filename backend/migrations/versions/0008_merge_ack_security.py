"""Merge Aya 1's TEN-08 security migration (0005b) with the integrated head (0007).

0005b and 0007 both descend from 0005_identity_orgs_acks: TEN-08 security was branched before
the identity/outbox merge. No schema change. A new merge revision (rather than editing 0007)
keeps databases already at 0007 upgradable: they get 0005b, then this.

Revision ID: 0008_merge_ack_security
Revises: 0007_merge_identity_outbox, 0005b_ack_links_security
"""

revision = "0008_merge_ack_security"
down_revision = ("0007_merge_identity_outbox", "0005b_ack_links_security")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
