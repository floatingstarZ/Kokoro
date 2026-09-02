from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .models import ActionMode, Decision, Event, InterventionContext, NeedHypothesis, Permission


@dataclass(frozen=True)
class GateConfig:
    intervention_threshold: float = 0.12
    clarification_confidence: float = 0.58
    auto_action_confidence: float = 0.90
    auto_action_utility: float = 0.42
    cooldown_seconds: float = 900.0
    urgency_override: float = 0.92
    self_trigger_penalty: float = 0.25


class ProactiveGate:
    """A deterministic, inspectable first gate for offline replay experiments."""

    def __init__(self, config: GateConfig | None = None) -> None:
        self.config = config or GateConfig()

    def decide(
        self,
        event: Event,
        hypothesis: NeedHypothesis,
        context: InterventionContext,
        *,
        now: datetime | None = None,
    ) -> Decision:
        now = now or event.ts
        if hypothesis.expires_at and now > hypothesis.expires_at:
            return Decision(ActionMode.SILENT, 0.0, "hypothesis-expired", hypothesis.evidence)
        if context.explicit_do_not_disturb and hypothesis.urgency < self.config.urgency_override:
            return Decision(ActionMode.SILENT, 0.0, "do-not-disturb", hypothesis.evidence)
        if (
            context.seconds_since_last_intervention is not None
            and context.seconds_since_last_intervention < self.config.cooldown_seconds
            and hypothesis.urgency < self.config.urgency_override
        ):
            return Decision(ActionMode.SILENT, 0.0, "cooldown-active", hypothesis.evidence)

        expected_help = hypothesis.confidence * hypothesis.task_value
        expected_error = (1.0 - hypothesis.confidence) * hypothesis.error_cost
        provenance_penalty = self.config.self_trigger_penalty if event.provenance == "agent" else 0.0
        utility = (
            expected_help
            - expected_error
            - context.interruption_cost
            - context.privacy_cost
            - context.irreversibility_cost
            - provenance_penalty
        )
        utility = round(utility, 6)
        if utility < self.config.intervention_threshold:
            return Decision(ActionMode.SILENT, utility, "utility-below-threshold", hypothesis.evidence)
        if context.permission is Permission.OBSERVE_ONLY:
            return Decision(ActionMode.PROPOSE, utility, "observe-only-permission", hypothesis.evidence)
        if hypothesis.confidence < self.config.clarification_confidence:
            return Decision(ActionMode.CLARIFY, utility, "uncertain-high-value-need", hypothesis.evidence)
        if (
            context.permission is Permission.AUTO_REVERSIBLE
            and context.reversible
            and hypothesis.confidence >= self.config.auto_action_confidence
            and utility >= self.config.auto_action_utility
        ):
            return Decision(ActionMode.ACT, utility, "authorized-reversible-action", hypothesis.evidence)
        return Decision(ActionMode.PROPOSE, utility, "confirmation-required", hypothesis.evidence)
