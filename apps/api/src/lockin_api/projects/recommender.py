"""FR-18: pure deterministic project recommender (project-recommend-lex-v1).

No ORM, database, network, LLM, embedding or runtime clock dependencies.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from uuid import UUID

from lockin_api.projects.contracts import (
    ALGORITHM,
    LIMITATIONS,
    MAX_CANDIDATES,
    MAX_MILESTONES,
    MAX_SKILLS,
    UNAVAILABLE_CAPABILITIES,
    CandidateClassification,
    EffortProjection,
    PrerequisiteCheck,
    PrerequisiteStatus,
    ProjectCandidate,
    ProjectError,
    ProjectEvaluation,
    RankingComponents,
    RecommendationInputs,
    RecommendationResult,
    RoleSkillTarget,
    SkillObservation,
)


def _check_decimal(value: Decimal, code: str, *, allow_zero: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ProjectError(code)
    if (value < 0) if allow_zero else (value <= 0):
        raise ProjectError(code)


def _validate_inputs(
    inputs: RecommendationInputs,
) -> tuple[dict[UUID, RoleSkillTarget], dict[UUID, SkillObservation]]:
    if len(inputs.candidates) > MAX_CANDIDATES:
        raise ProjectError("candidate_catalog_limit")
    if inputs.max_estimated_minutes is not None and (
        type(inputs.max_estimated_minutes) is not int
        or not 1 <= inputs.max_estimated_minutes <= 10080
    ):
        raise ProjectError("time_budget_invalid")
    targets: dict[UUID, RoleSkillTarget] = {}
    for target in inputs.role_targets:
        if target.skill_id in targets:
            raise ProjectError("duplicate_role_target")
        _check_decimal(target.weight, "role_weight_invalid")
        _check_decimal(target.target, "role_target_invalid")
        if target.target > Decimal(1):
            raise ProjectError("role_target_invalid")
        targets[target.skill_id] = target
    observations: dict[UUID, SkillObservation] = {}
    for obs in inputs.observations:
        if obs.skill_id in observations:
            raise ProjectError("duplicate_observation")
        if (obs.status == "observed") != (obs.probability is not None):
            raise ProjectError("observation_invalid")
        if obs.probability is not None:
            _check_decimal(obs.probability, "observation_invalid", allow_zero=True)
            if obs.probability > Decimal(1):
                raise ProjectError("observation_invalid")
        observations[obs.skill_id] = obs
    seen_versions: set[UUID] = set()
    for candidate in inputs.candidates:
        if candidate.content_version_id in seen_versions:
            raise ProjectError("duplicate_candidate")
        seen_versions.add(candidate.content_version_id)
        if (
            type(candidate.estimated_minutes) is not int
            or not 1 <= candidate.estimated_minutes <= 10080
        ):
            raise ProjectError("candidate_effort_invalid")
        if len(candidate.mapped_skill_ids) > MAX_SKILLS:
            raise ProjectError("project_skill_limit")
        if len(candidate.prerequisite_skill_ids) > MAX_SKILLS:
            raise ProjectError("project_skill_limit")
        if len(candidate.milestone_codes) > MAX_MILESTONES:
            raise ProjectError("project_milestone_limit")
    return targets, observations


def _evaluate_prerequisites(
    prereq_ids: tuple[UUID, ...],
    targets: dict[UUID, RoleSkillTarget],
    observations: dict[UUID, SkillObservation],
) -> tuple[PrerequisiteCheck, ...]:
    checks: list[PrerequisiteCheck] = []
    for skill_id in sorted(set(prereq_ids)):
        target = targets.get(skill_id)
        if target is None:
            checks.append(
                PrerequisiteCheck(
                    skill_id=skill_id,
                    status="prerequisite_threshold_unspecified",
                    observed_probability=None,
                    required_target=None,
                )
            )
            continue
        obs = observations.get(skill_id)
        if obs is None or obs.status in {"unknown", "excluded_only"}:
            status: PrerequisiteStatus = "unknown_mastery"
            prob = None
        elif obs.status == "pending_reconstruction":
            status = "pending_reconstruction"
            prob = None
        else:
            assert obs.probability is not None
            prob = obs.probability
            status = "met" if prob >= target.target else "below_target"
        checks.append(
            PrerequisiteCheck(
                skill_id=skill_id,
                status=status,
                observed_probability=prob,
                required_target=target.target,
            )
        )
    return tuple(checks)


def _evaluate_candidate(
    candidate: ProjectCandidate,
    inputs: RecommendationInputs,
    targets: dict[UUID, RoleSkillTarget],
    observations: dict[UUID, SkillObservation],
) -> ProjectEvaluation:
    # Deduplicate canonical skill UUIDs across objectives; intersect with content_skills.
    objective_skills = set(candidate.objective_skill_ids)
    mapped_skills = set(candidate.mapped_skill_ids)
    target_skills = tuple(sorted(objective_skills & mapped_skills))

    prereq_checks = _evaluate_prerequisites(
        candidate.prerequisite_skill_ids, targets, observations
    )

    m_deficit: list[UUID] = []
    m_need: list[UUID] = []
    m_pending: list[UUID] = []
    o_deficit: list[UUID] = []
    o_need: list[UUID] = []
    o_pending: list[UUID] = []
    met_role: list[UUID] = []
    non_role: list[UUID] = []

    with localcontext() as ctx:
        ctx.prec = 28
        m_gap_weight = Decimal(0)
        o_gap_weight = Decimal(0)
        for skill_id in target_skills:
            req = targets.get(skill_id)
            if req is None:
                non_role.append(skill_id)
                continue
            obs = observations.get(skill_id)
            if (
                obs is not None
                and obs.status == "observed"
                and obs.probability is not None
                and obs.probability >= req.target
            ):
                met_role.append(skill_id)
                continue
            if req.is_required:
                m_gap_weight += req.weight
                if obs is not None and obs.status == "observed":
                    m_deficit.append(skill_id)
                elif obs is not None and obs.status == "pending_reconstruction":
                    m_pending.append(skill_id)
                else:
                    m_need.append(skill_id)
            else:
                o_gap_weight += req.weight
                if obs is not None and obs.status == "observed":
                    o_deficit.append(skill_id)
                elif obs is not None and obs.status == "pending_reconstruction":
                    o_pending.append(skill_id)
                else:
                    o_need.append(skill_id)

    m_gap_count = len(m_deficit) + len(m_need) + len(m_pending)
    novel = candidate.content_item_id not in inputs.prior_enrolled_item_ids
    ranking = RankingComponents(
        mandatory_gap_weight=m_gap_weight,
        mandatory_gap_count=m_gap_count,
        optional_gap_weight=o_gap_weight,
        novelty=1 if novel else 0,
        estimated_minutes=candidate.estimated_minutes,
        content_version_id=candidate.content_version_id,
        mandatory_measured_deficit_skill_ids=tuple(m_deficit),
        mandatory_assessment_need_skill_ids=tuple(m_need),
        mandatory_pending_reconstruction_skill_ids=tuple(m_pending),
        optional_measured_deficit_skill_ids=tuple(o_deficit),
        optional_assessment_need_skill_ids=tuple(o_need),
        optional_pending_reconstruction_skill_ids=tuple(o_pending),
        already_met_role_skill_ids=tuple(met_role),
        non_role_skill_ids=tuple(non_role),
    )

    blockers: list[str] = []
    if not candidate.currently_eligible:
        blockers.append("content_unavailable")
    if candidate.graph_version_id != inputs.graph_version_id:
        blockers.append("graph_version_mismatch")

    prereq_statuses = {check.status for check in prereq_checks}
    has_below_target = "below_target" in prereq_statuses
    has_unknown = "unknown_mastery" in prereq_statuses
    has_pending = "pending_reconstruction" in prereq_statuses
    has_unspecified = "prerequisite_threshold_unspecified" in prereq_statuses

    if has_below_target:
        blockers.append("prerequisites_below_target")
    if has_unknown:
        blockers.append("prerequisites_unknown_mastery")
    if has_pending:
        blockers.append("prerequisites_pending_reconstruction")
    if has_unspecified:
        blockers.append("prerequisite_threshold_unspecified")

    role_aligned = len(non_role) < len(target_skills)
    if not role_aligned:
        blockers.append("outside_role_requirements")
    exceeds_budget = (
        inputs.max_estimated_minutes is not None
        and candidate.estimated_minutes > inputs.max_estimated_minutes
    )
    if exceeds_budget:
        blockers.append("exceeds_time_budget")

    classification: CandidateClassification
    if (
        not candidate.currently_eligible
        or candidate.graph_version_id != inputs.graph_version_id
    ):
        classification = "unavailable_or_incompatible"
    elif has_below_target:
        classification = "prerequisites_unmet"
    elif has_unknown or has_pending or has_unspecified:
        classification = "prerequisites_need_assessment"
    elif not role_aligned:
        classification = "outside_role_requirements"
    elif exceeds_budget:
        classification = "exceeds_time_budget"
    else:
        classification = "eligible"

    explanation = [
        f"classification={classification}",
        f"algorithm={ALGORITHM}",
        f"mandatory_gap_weight={m_gap_weight} mandatory_gap_count={m_gap_count}",
        f"mandatory_measured_deficits={len(m_deficit)} mandatory_assessment_needs={len(m_need)} mandatory_pending_reconstruction={len(m_pending)}",
        f"optional_gap_weight={o_gap_weight} optional_measured_deficits={len(o_deficit)} optional_assessment_needs={len(o_need)}",
        f"novelty={ranking.novelty} ({'no prior enrollment for template' if novel else 'prior enrollment exists for template'})",
        f"estimated_minutes={candidate.estimated_minutes} difficulty=unavailable",
    ]
    if blockers:
        explanation.append("blockers=" + ",".join(blockers))

    return ProjectEvaluation(
        content_version_id=candidate.content_version_id,
        content_item_id=candidate.content_item_id,
        title=candidate.title,
        graph_version_id=candidate.graph_version_id,
        estimated_minutes=candidate.estimated_minutes,
        milestone_codes=candidate.milestone_codes,
        rubric_fingerprint=candidate.rubric_fingerprint,
        difficulty=None,
        difficulty_status="unavailable",
        classification=classification,
        blockers=tuple(blockers),
        target_skill_ids=target_skills,
        prerequisite_checks=prereq_checks,
        ranking=ranking,
        novelty_basis=(
            "no_prior_project_enrollment" if novel else "prior_project_enrollment"
        ),
        explanation=tuple(explanation),
    )


def _sort_key(evaluation: ProjectEvaluation) -> tuple[object, ...]:
    r = evaluation.ranking
    return (
        -r.mandatory_gap_weight,
        -r.mandatory_gap_count,
        -r.optional_gap_weight,
        -r.novelty,
        r.estimated_minutes,
        r.content_version_id.bytes,
    )


def recommend(inputs: RecommendationInputs) -> RecommendationResult:
    """Rank eligible role-aligned projects deterministically without side effects."""
    targets, observations = _validate_inputs(inputs)
    recommended: list[ProjectEvaluation] = []
    future: list[ProjectEvaluation] = []
    excluded: list[ProjectEvaluation] = []
    for candidate in inputs.candidates:
        evaluation = _evaluate_candidate(candidate, inputs, targets, observations)
        if evaluation.classification == "eligible":
            recommended.append(evaluation)
        elif (
            evaluation.classification
            in {
                "prerequisites_unmet",
                "prerequisites_need_assessment",
            }
            and "outside_role_requirements" not in evaluation.blockers
        ):
            future.append(evaluation)
        else:
            excluded.append(evaluation)
    recommended.sort(key=_sort_key)
    future.sort(key=_sort_key)
    excluded.sort(key=lambda row: row.content_version_id.bytes)
    return RecommendationResult(
        algorithm_version=ALGORITHM,
        role_version_id=inputs.role_version_id,
        graph_version_id=inputs.graph_version_id,
        model_id=inputs.model_id,
        model_version=inputs.model_version,
        max_estimated_minutes=inputs.max_estimated_minutes,
        recommended=tuple(recommended),
        future_opportunities=tuple(future),
        excluded=tuple(excluded),
        unavailable_capabilities=UNAVAILABLE_CAPABILITIES,
        limitations=LIMITATIONS,
    )


def project_effort_projection(evaluation: ProjectEvaluation) -> EffortProjection:
    """Read-only projection for future Planning integration."""
    return EffortProjection(
        content_version_id=evaluation.content_version_id,
        content_item_id=evaluation.content_item_id,
        estimated_minutes=evaluation.estimated_minutes,
        milestone_count=len(evaluation.milestone_codes),
    )
