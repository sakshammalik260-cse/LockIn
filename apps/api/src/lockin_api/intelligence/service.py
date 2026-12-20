"""FR-09/13/19: bounded caller-owned evidence and mastery persistence.

Only internal application composition supplies source proofs. SQL independently
validates admission. No learning/career imports, commits, providers or workers.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.authorization.service import require_transaction
from lockin_api.catalog.models import Skill
from lockin_api.intelligence import bkt
from lockin_api.intelligence.contracts import (
    MAX_EVENTS,
    MAX_REVISION,
    AdmissionResult,
    Diagnostics,
    EstimatePage,
    EstimateRecord,
    EvidencePage,
    EvidenceRecord,
    MasteryError,
    MasterySummary,
    ModelRecord,
    ObservationChange,
    Parameters,
    Provenance,
    Reconstruction,
    SourceProof,
    decode_config,
    evidence_fingerprint,
    fingerprint,
    identifier,
    limit_value,
    timestamp,
    version_name,
)
from lockin_api.intelligence.models import EvidenceEvent, ModelVersion, SkillEstimate


@contextmanager
def command(session: Session, user_id: UUID | None = None) -> Iterator[None]:
    require_transaction(session)
    if session.new or session.dirty or session.deleted:
        raise MasteryError("clean_transaction_required")
    try:
        with session.begin_nested():
            if session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise MasteryError("isolation_unsupported")
            previous = session.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout'),(SELECT setting::int FROM pg_settings WHERE name='lock_timeout'),(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
                )
            ).one()
            for name, current, maximum in (
                ("lock_timeout", previous[2], 1000),
                ("statement_timeout", previous[3], 3000),
            ):
                session.execute(
                    text("SELECT set_config(:n,:v,true)"),
                    {
                        "n": name,
                        "v": f"{min(current, maximum) if current else maximum}ms",
                    },
                )
            if user_id is not None:
                identifier(user_id)
                session.execute(
                    text(
                        "SELECT id FROM lockin.app_users WHERE id=:u FOR NO KEY UPDATE"
                    ),
                    {"u": user_id},
                )
                if not session.scalar(
                    text(
                        "SELECT EXISTS(SELECT 1 FROM lockin.app_users u JOIN lockin.user_roles r ON r.user_id=u.id WHERE u.id=:u AND u.status='active' AND r.role='student')"
                    ),
                    {"u": user_id},
                ):
                    raise MasteryError("student_ineligible")
            yield
            for name, value in zip(
                ("lock_timeout", "statement_timeout"), previous[:2], strict=True
            ):
                session.execute(
                    text("SELECT set_config(:n,:v,true)"), {"n": name, "v": value}
                )
    except SQLAlchemyError:
        raise MasteryError("persistence_conflict") from None


def _model(session: Session, model_id: UUID) -> ModelRecord:
    identifier(model_id)
    row = session.scalar(
        select(ModelVersion)
        .where(ModelVersion.id == model_id)
        .with_for_update(read=True)
    )
    if row is None:
        raise MasteryError("model_not_found")
    parameters = decode_config(row.config)
    if row.config_fingerprint != fingerprint(parameters.config()):
        raise MasteryError("config_fingerprint_mismatch")
    return ModelRecord(
        row.id,
        row.family,
        row.version,
        parameters,
        row.config_fingerprint,
        row.created_at,
    )


def register_model_version(
    session: Session, version: str, parameters: Parameters
) -> ModelRecord:
    version_name(version)
    if type(parameters) is not Parameters:
        raise MasteryError("config_invalid")
    config = parameters.config()
    decode_config(config)
    fp = fingerprint(config)
    with command(session):
        session.execute(
            pg_insert(ModelVersion)
            .values(family="bkt", version=version, config=config, config_fingerprint=fp)
            .on_conflict_do_nothing(index_elements=["family", "version"])
        )
        row = session.scalar(
            select(ModelVersion).where(
                ModelVersion.family == "bkt", ModelVersion.version == version
            )
        )
        assert row is not None
        if row.config_fingerprint != fp or row.config != config:
            raise MasteryError("model_version_conflict")
        return _model(session, row.id)


def get_model_version(session: Session, model_id: UUID) -> ModelRecord:
    with command(session):
        return _model(session, model_id)


def _evidence(row: EvidenceEvent) -> EvidenceRecord:
    return EvidenceRecord(
        row.id,
        row.user_id,
        row.skill_id,
        row.attempt_id,
        row.content_version_id,
        row.item_id,
        row.correct,
        row.independent,
        row.occurred_at,
        row.recorded_at,
        row.event_seq,
        Provenance.decode(row.provenance),
    )


def _estimate(row: SkillEstimate) -> EstimateRecord:
    return EstimateRecord(
        **{n: getattr(row, n) for n in EstimateRecord.__dataclass_fields__}
    )


def _unknown(user: UUID, skill: UUID, model: UUID) -> EstimateRecord:
    return EstimateRecord(
        user, skill, model, None, 0, 0, 0, None, None, fingerprint([]), 0, None
    )


def _events(session: Session, user: UUID, skill: UUID) -> tuple[EvidenceRecord, ...]:
    rows = session.scalars(
        select(EvidenceEvent)
        .where(EvidenceEvent.user_id == user, EvidenceEvent.skill_id == skill)
        .order_by(EvidenceEvent.occurred_at, EvidenceEvent.event_seq)
        .limit(MAX_EVENTS + 1)
    ).all()
    if len(rows) > MAX_EVENTS:
        raise MasteryError("replay_limit")
    return tuple(_evidence(r) for r in rows)


def _existing(
    session: Session, user: UUID, skill: UUID, model: UUID, *, lock: bool = False
) -> EstimateRecord:
    query = (
        select(SkillEstimate)
        .where(
            SkillEstimate.user_id == user,
            SkillEstimate.skill_id == skill,
            SkillEstimate.model_id == model,
        )
        .execution_options(populate_existing=True)
    )
    row = session.scalar(query.with_for_update() if lock else query)
    return _estimate(row) if row is not None else _unknown(user, skill, model)


def calculate(
    events: tuple[EvidenceRecord, ...], model: ModelRecord, previous: EstimateRecord
) -> EstimateRecord:
    """Verified-prefix fast path; late/reordered observations use full replay."""
    if len(events) > MAX_EVENTS:
        raise MasteryError("replay_limit")
    if events != tuple(
        sorted(events, key=lambda e: (e.occurred_at, e.event_seq))
    ) or len({e.id for e in events}) != len(events):
        raise MasteryError("evidence_order_invalid")
    if (
        any(
            e.user_id != previous.user_id or e.skill_id != previous.skill_id
            for e in events
        )
        or previous.model_id != model.id
    ):
        raise MasteryError("evidence_scope_invalid")
    eligible = tuple(e for e in events if e.independent)
    start = previous.evidence_count
    prefix = eligible[:start]
    valid_prefix = (
        start <= len(eligible)
        and start > 0
        and previous.probability is not None
        and prefix[-1].id == previous.last_evidence_id
        and prefix[-1].event_seq == previous.last_event_seq
        and prefix[-1].occurred_at == previous.last_evidence_at
        and evidence_fingerprint(prefix) == previous.evidence_fingerprint
    )
    p = previous.probability if valid_prefix else model.parameters.initial_mastery
    assert p is not None
    for event in eligible[start:] if valid_prefix else eligible:
        p = bkt.update(p, event.correct, model.parameters)
    last = eligible[-1] if eligible else None
    return replace(
        previous,
        probability=p if eligible else None,
        evidence_count=len(eligible),
        distinct_items=len({e.item_id for e in eligible}),
        last_event_seq=last.event_seq if last else 0,
        last_evidence_id=last.id if last else None,
        last_evidence_at=last.occurred_at if last else None,
        evidence_fingerprint=evidence_fingerprint(eligible),
    )


def _update(
    session: Session,
    user: UUID,
    skill: UUID,
    model: ModelRecord,
    events: tuple[EvidenceRecord, ...],
    expected_revision: int | None = None,
) -> tuple[EstimateRecord, bool]:
    old = _existing(session, user, skill, model.id, lock=True)
    if expected_revision is not None and (
        type(expected_revision) is not int or expected_revision != old.revision
    ):
        raise MasteryError("stale_revision")
    computed = calculate(events, model, old)
    if old.revision and computed.evidence_fingerprint == old.evidence_fingerprint:
        return old, False
    if old.revision == MAX_REVISION:
        raise MasteryError("revision_exhausted")
    values = {
        n: getattr(computed, n)
        for n in (
            "probability",
            "evidence_count",
            "distinct_items",
            "last_event_seq",
            "last_evidence_id",
            "last_evidence_at",
            "evidence_fingerprint",
        )
    }
    if old.revision:
        result = session.scalar(
            update(SkillEstimate)
            .where(
                SkillEstimate.user_id == user,
                SkillEstimate.skill_id == skill,
                SkillEstimate.model_id == model.id,
                SkillEstimate.revision == old.revision,
            )
            .values(**values, revision=old.revision + 1)
            .returning(SkillEstimate.revision)
        )
        if result is None:
            raise MasteryError("stale_revision")
    else:
        session.execute(
            insert(SkillEstimate).values(
                user_id=user, skill_id=skill, model_id=model.id, revision=1, **values
            )
        )
    return _existing(session, user, skill, model.id), True


def update_skill_estimate(
    session: Session,
    user: UUID,
    skill: UUID,
    model_id: UUID,
    *,
    expected_revision: int | None = None,
) -> EstimateRecord:
    identifier(skill)
    with command(session, user):
        model = _model(session, model_id)
        return _update(
            session,
            user,
            skill,
            model,
            _events(session, user, skill),
            expected_revision,
        )[0]


def _admit(
    session: Session,
    proof: SourceProof,
    model: ModelRecord,
    *,
    expected_revision: int | None = None,
) -> tuple[AdmissionResult, bool]:
    """Private write port; callers already hold account/source/model locks."""
    events = _events(session, proof.user_id, proof.skill_id)
    if any(e.attempt_id == proof.attempt_id for e in events):
        raise MasteryError("source_already_recorded")
    if proof.independent and any(
        e.independent and e.item_id == proof.item_id for e in events
    ):
        return AdmissionResult(None, None, "independent_item_already_recorded"), False
    if len(events) == MAX_EVENTS:
        raise MasteryError("replay_limit")
    # Check bounds/revision first; numerical failures roll back the savepoint.
    old = _existing(session, proof.user_id, proof.skill_id, model.id)
    if expected_revision is not None and (
        type(expected_revision) is not int or expected_revision != old.revision
    ):
        raise MasteryError("stale_revision")
    row = session.scalars(
        insert(EvidenceEvent)
        .values(
            user_id=proof.user_id,
            skill_id=proof.skill_id,
            attempt_id=proof.attempt_id,
            source_id=proof.attempt_id,
            item_id=proof.item_id,
            content_version_id=proof.content_version_id,
            correct=proof.correct,
            independent=proof.independent,
            occurred_at=proof.occurred_at,
            provenance=proof.provenance.encode(),
        )
        .returning(EvidenceEvent)
    ).one()
    recorded = _evidence(row)
    ordered = tuple(
        sorted((*events, recorded), key=lambda e: (e.occurred_at, e.event_seq))
    )
    estimate, changed = _update(
        session, proof.user_id, proof.skill_id, model, ordered, expected_revision
    )
    return AdmissionResult(recorded, estimate, recorded.exclusion_reason), changed


def _source(session: Session, user: UUID, attempt: UUID) -> EvidenceRecord | None:
    row = session.scalar(
        select(EvidenceEvent).where(
            EvidenceEvent.user_id == user, EvidenceEvent.attempt_id == attempt
        )
    )
    return _evidence(row) if row is not None else None


def get_skill_evidence(
    session: Session,
    user: UUID,
    skill: UUID,
    *,
    cursor: tuple[datetime, int] | None = None,
    limit: int = 20,
) -> EvidencePage:
    identifier(skill)
    limit_value(limit)
    query = select(EvidenceEvent).where(
        EvidenceEvent.user_id == user, EvidenceEvent.skill_id == skill
    )
    if cursor is not None:
        if (
            type(cursor) is not tuple
            or len(cursor) != 2
            or type(cursor[1]) is not int
            or not 0 < cursor[1] <= MAX_REVISION
        ):
            raise MasteryError("cursor_invalid")
        timestamp(cursor[0])
        query = query.where(
            tuple_(EvidenceEvent.occurred_at, EvidenceEvent.event_seq) > cursor
        )
    with command(session, user):
        rows = session.scalars(
            query.order_by(EvidenceEvent.occurred_at, EvidenceEvent.event_seq).limit(
                limit + 1
            )
        ).all()
        items = tuple(_evidence(r) for r in rows[:limit])
        return EvidencePage(
            items,
            (items[-1].occurred_at, items[-1].event_seq) if len(rows) > limit else None,
        )


def get_skill_estimate(
    session: Session, user: UUID, skill: UUID, model_id: UUID
) -> EstimateRecord:
    identifier(skill)
    with command(session, user):
        _model(session, model_id)
        result = _existing(session, user, skill, model_id)
        count = session.scalar(
            select(func.count())
            .select_from(EvidenceEvent)
            .where(
                EvidenceEvent.user_id == user,
                EvidenceEvent.skill_id == skill,
                EvidenceEvent.independent,
            )
        )
        if result.evidence_count != count:
            raise MasteryError("estimate_stale")
        return result


def _summaries(
    session: Session, user: UUID, skills: tuple[UUID, ...], model: ModelRecord
) -> tuple[MasterySummary, ...]:
    estimates = {
        r.skill_id: _estimate(r)
        for r in session.scalars(
            select(SkillEstimate)
            .where(
                SkillEstimate.user_id == user,
                SkillEstimate.model_id == model.id,
                SkillEstimate.skill_id.in_(skills),
            )
            .execution_options(populate_existing=True)
        )
    }
    assisted = EvidenceEvent.provenance["hints_used"].as_integer() > 0
    counts = {
        r.skill_id: r
        for r in session.execute(
            select(
                EvidenceEvent.skill_id,
                func.count().filter(EvidenceEvent.independent).label("eligible"),
                func.count()
                .filter(~EvidenceEvent.independent & assisted)
                .label("assisted"),
                func.count()
                .filter(~EvidenceEvent.independent & ~assisted)
                .label("other"),
                func.max(EvidenceEvent.occurred_at).label("last"),
            )
            .where(EvidenceEvent.user_id == user, EvidenceEvent.skill_id.in_(skills))
            .group_by(EvidenceEvent.skill_id)
        )
    }
    return tuple(
        MasterySummary(
            estimates.get(skill, _unknown(user, skill, model.id)),
            model.parameters.initial_mastery,
            counts[skill].eligible if skill in counts else 0,
            counts[skill].assisted if skill in counts else 0,
            counts[skill].other if skill in counts else 0,
            counts[skill].last if skill in counts else None,
        )
        for skill in skills
    )


def get_student_skill_summaries(
    session: Session, user: UUID, skills: tuple[UUID, ...], model_id: UUID
) -> tuple[MasterySummary, ...]:
    if type(skills) is not tuple or len(set(skills)) != len(skills):
        raise MasteryError("skill_batch_invalid")
    limit_value(len(skills))
    for skill in skills:
        identifier(skill)
    with command(session, user):
        return _summaries(session, user, skills, _model(session, model_id))


def list_student_skill_estimates(
    session: Session,
    user: UUID,
    model_id: UUID,
    *,
    cursor: UUID | None = None,
    limit: int = 20,
) -> EstimatePage:
    limit_value(limit)
    if cursor is not None:
        identifier(cursor)
    with command(session, user):
        model = _model(session, model_id)
        query = select(Skill.id).order_by(Skill.id)
        if cursor is not None:
            query = query.where(Skill.id > cursor)
        ids = tuple(session.scalars(query.limit(limit + 1)))
        return EstimatePage(
            _summaries(session, user, ids[:limit], model),
            ids[limit - 1] if len(ids) > limit else None,
        )


def reconstruct_skill_estimate(
    session: Session,
    user: UUID,
    skill: UUID,
    model_id: UUID,
    *,
    observation_cutoff: datetime | None = None,
    recording_cutoff: datetime | None = None,
) -> Reconstruction:
    identifier(skill)
    for cutoff in (observation_cutoff, recording_cutoff):
        if cutoff is not None:
            timestamp(cutoff)
    with command(session, user):
        model = _model(session, model_id)
        events = tuple(
            e
            for e in _events(session, user, skill)
            if (observation_cutoff is None or e.occurred_at <= observation_cutoff)
            and (recording_cutoff is None or e.recorded_at <= recording_cutoff)
        )
        estimate = calculate(events, model, _unknown(user, skill, model_id))
        view = (
            "current_full_history"
            if observation_cutoff is None and recording_cutoff is None
            else "recording_time_filtered"
            if recording_cutoff is not None
            else "hindsight"
        )
        return Reconstruction(estimate, observation_cutoff, recording_cutoff, view)


def get_mastery_diagnostics(
    session: Session, user: UUID, skill: UUID, model_id: UUID
) -> Diagnostics:
    identifier(skill)
    with command(session, user):
        model = _model(session, model_id)
        events = _events(session, user, skill)
        summary = _summaries(session, user, (skill,), model)[0]
        changes = []
        p = model.parameters.initial_mastery
        for e in events:
            if e.independent:
                after = bkt.update(p, e.correct, model.parameters)
                changes.append(
                    ObservationChange(
                        e.id,
                        e.correct,
                        p,
                        after,
                        f"Independent {'correct' if e.correct else 'incorrect'} observation: {p} -> {after} under {model.version}.",
                    )
                )
                p = after
        return Diagnostics(
            summary,
            tuple(changes),
            tuple(
                (e.id, e.exclusion_reason or "") for e in events if not e.independent
            ),
        )
