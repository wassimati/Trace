"""v2 contracts (multi-tenant platform). Frozen contract IDs: docs/contracts/FREEZE.md.

v1 contracts in app/domain/*.py stay the engine-v1 and demo API source of truth. v2 reuses v1
models where the concept is identical (RecoveryPlan, RecoveryAction, ClarificationRequest,
ScenarioDetail, ResultOrigin) and never introduces a second name for an existing concept.
"""

from app.domain.v2.analysis import (
    ActionAttribution,
    ContrastiveExplanation,
    ParetoResult,
    RecoveryAction,
    RecoveryPlan,
    RobustnessReport,
    SafetyEnvelope,
    ScenarioDetail,
    ScenarioMetricsV2,
    SearchCoverage,
    VulnerabilityReport,
)
from app.domain.v2.decisions import DecisionApprovalRequest, DecisionRecord
from app.domain.v2.incident import ClarificationRequest, IncidentDraft
from app.domain.v2.integrations import FuelPriceObservation, ImportValidationReport, ProviderStatus
from app.domain.v2.jobs import JobEvent, JobRequest, JobView
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.v2.tenancy import TenantContext

FROZEN_CONTRACTS = {
    "TenantContext": TenantContext,
    "WorldSnapshotV2": WorldSnapshotV2,
    "IncidentDraft": IncidentDraft,
    "ClarificationRequest": ClarificationRequest,
    "RecoveryAction": RecoveryAction,
    "RecoveryPlan": RecoveryPlan,
    "ScenarioMetricsV2": ScenarioMetricsV2,
    "ScenarioDetail": ScenarioDetail,
    "VulnerabilityReport": VulnerabilityReport,
    "RobustnessReport": RobustnessReport,
    "ParetoResult": ParetoResult,
    "SafetyEnvelope": SafetyEnvelope,
    "ContrastiveExplanation": ContrastiveExplanation,
    "ActionAttribution": ActionAttribution,
    "SearchCoverage": SearchCoverage,
    "JobRequest": JobRequest,
    "JobView": JobView,
    "JobEvent": JobEvent,
    "ImportValidationReport": ImportValidationReport,
    "DecisionApprovalRequest": DecisionApprovalRequest,
    "DecisionRecord": DecisionRecord,
    "FuelPriceObservation": FuelPriceObservation,
    "ProviderStatus": ProviderStatus,
}

__all__ = sorted(FROZEN_CONTRACTS)
