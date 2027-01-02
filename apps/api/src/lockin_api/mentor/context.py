"""FR-01/03/05/10/11/13/14/16, NFR-03/04. Pure synthetic owner projections."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, InstanceOf, model_validator

from lockin_api.authorization.service import AccountStatus, ActorContext, Role
from lockin_api.mentor.contracts import (
    Contract,
    Conversation,
    Id,
    MentorError,
    Message,
    Name,
    Revision,
    TeachingContext,
    Text,
    Time,
    TutorContextSelection,
    unique,
    utc,
)
from lockin_api.mentor.retrieval import LessonProjection

Purpose = Literal["ai_personalization", "ai_learning_history"]
Probability = Annotated[Decimal, Field(ge=0, le=1, max_digits=12, decimal_places=10)]


class ConsentBinding(Contract):
    user_id: Id
    purpose: Purpose
    event_id: Id
    revision: Revision
    policy_version: Annotated[str, Field(pattern=r"^synthetic\.[a-zA-Z0-9._-]{1,54}$")]
    granted: bool
    active_policy: bool


class Enrollment(Contract):
    user_id: Id
    id: Id
    revision: Revision
    role_id: Id
    role_version_id: Id
    graph_id: Id
    role: Name
    active: bool
    graph_eligible: bool


class SkillSummary(Contract):
    skill_id: Id
    label: Name
    prerequisites: tuple[Id, ...] = Field(default=(), max_length=16)
    status: Literal["observed", "unknown", "excluded_only", "pending_model"]
    count: Annotated[int, Field(ge=0, le=1000)] = 0
    estimate: Probability | None = None
    as_of: Time | None = None
    confidence: Name | None = None
    model_id: Id | None = None
    revision: Revision | None = None

    @model_validator(mode="after")
    def observed_only(self) -> Self:
        unique(self.prerequisites)
        if self.skill_id in self.prerequisites:
            raise ValueError("self_prerequisite")
        if self.status == "observed":
            if not self.count or None in (
                self.estimate,
                self.as_of,
                self.confidence,
                self.model_id,
                self.revision,
            ):
                raise ValueError("observation_incomplete")
        elif (
            self.estimate is not None
            or self.confidence
            or self.as_of
            or (self.count and self.status != "pending_model")
        ):
            raise ValueError("observation_invalid")
        return self


class LessonProgress(Contract):
    version_id: Id
    revision: Revision
    status: Literal["in_progress", "completed"]


class DueItem(Contract):
    skill_id: Id
    due_at: Time
    revision: Revision


class PlanTask(Contract):
    task_id: Id
    skill_id: Id
    kind: Name
    start_at: Time
    status: Literal["pending", "done", "skipped"]
    revision: Revision


class Plan(Contract):
    id: Id
    enrollment_id: Id
    graph_id: Id
    version: Revision
    active: bool
    tasks: tuple[PlanTask, ...] = Field(max_length=896)

    @model_validator(mode="after")
    def task_ids(self) -> Self:
        unique(tuple(t.task_id for t in self.tasks))
        return self


class OwnerSnapshot(Contract):
    """One student's trusted fixture. No database queries or client authority."""

    actor: InstanceOf[ActorContext]
    consents: tuple[ConsentBinding, ...] = Field(default=(), max_length=2)
    enrollment: Enrollment | None = None
    skills: tuple[SkillSummary, ...] = Field(default=(), max_length=256)
    prior: Probability | None = None
    progress: tuple[LessonProgress, ...] = Field(default=(), max_length=128)
    schedule: tuple[DueItem, ...] = Field(default=(), max_length=256)
    plan: Plan | None = None
    lessons: tuple[LessonProjection, ...] = Field(default=(), max_length=128)

    @model_validator(mode="after")
    def owner(self) -> Self:
        if self.enrollment and self.enrollment.user_id != self.actor.user_id:
            raise ValueError("owner_invalid")
        if any(c.user_id != self.actor.user_id for c in self.consents):
            raise ValueError("owner_invalid")
        unique(tuple(c.purpose for c in self.consents))
        unique(tuple(c.event_id for c in self.consents))
        unique(tuple(s.skill_id for s in self.skills))
        unique(tuple(p.version_id for p in self.progress))
        unique(tuple(d.skill_id for d in self.schedule))
        unique(tuple(l.version_id for l in self.lessons))
        if self.plan and (
            not self.enrollment
            or self.plan.enrollment_id != self.enrollment.id
            or self.plan.graph_id != self.enrollment.graph_id
        ):
            raise ValueError("plan_scope_invalid")
        return self


class LessonContext(Contract):
    version_id: Id
    review_revision: Revision
    objectives: tuple[Text, ...] = Field(max_length=8)
    progress: LessonProgress | None = None
    progress_requested: bool = False

    @model_validator(mode="after")
    def progress_scope(self) -> Self:
        if self.progress and (
            not self.progress_requested or self.progress.version_id != self.version_id
        ):
            raise ValueError("progress_scope_invalid")
        return self


class TutorContext(Contract):
    bindings: tuple[ConsentBinding, ...] = Field(max_length=2)
    enrollment: Enrollment | None = None
    skills: tuple[SkillSummary, ...] = Field(default=(), max_length=8)
    lesson: LessonContext | None = None
    due: tuple[DueItem, ...] = Field(default=(), max_length=5)
    plan: Plan | None = None
    history: tuple[Message, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def bounded(self) -> Self:
        unique(tuple(c.purpose for c in self.bindings))
        unique(tuple(s.skill_id for s in self.skills))
        unique(tuple(d.skill_id for d in self.due))
        unique(tuple(m.id for m in self.history))
        purposes = {c.purpose for c in self.bindings}
        if self.enrollment and "ai_personalization" not in purposes:
            raise ValueError("consent_invalid")
        if (
            self.history
            or self.skills
            or (self.lesson and self.lesson.progress_requested)
        ) and "ai_learning_history" not in purposes:
            raise ValueError("consent_invalid")
        if self.enrollment and any(
            c.user_id != self.enrollment.user_id for c in self.bindings
        ):
            raise ValueError("owner_invalid")
        if self.history:
            thread = self.history[0].conversation_id
            owner = self.history[0].user_id
            if any(
                m.user_id != owner or m.conversation_id != thread for m in self.history
            ) or any(c.user_id != owner for c in self.bindings):
                raise ValueError("owner_invalid")
            if len(self.history) % 2 or any(
                user.speaker != "user"
                or assistant.speaker != "assistant"
                or user.request_id != assistant.request_id
                or user.turn_no != assistant.turn_no
                for user, assistant in zip(
                    self.history[::2], self.history[1::2], strict=True
                )
            ):
                raise ValueError("history_pair_required")
        if any(not c.granted or not c.active_policy for c in self.bindings):
            raise ValueError("consent_invalid")
        if (self.skills or self.due or self.plan) and not self.enrollment:
            raise ValueError("enrollment_required")
        if self.enrollment and (
            not self.enrollment.active or not self.enrollment.graph_eligible
        ):
            raise ValueError("enrollment_invalid")
        if (
            self.plan
            and self.enrollment
            and (
                not self.plan.active
                or self.plan.enrollment_id != self.enrollment.id
                or self.plan.graph_id != self.enrollment.graph_id
            )
        ):
            raise ValueError("plan_scope_invalid")
        ids = {s.skill_id for s in self.skills}
        if any(d.skill_id not in ids for d in self.due) or (
            self.plan and any(t.skill_id not in ids for t in self.plan.tasks)
        ):
            raise ValueError("skill_scope_invalid")
        if self.plan and len(self.plan.tasks) > 5:
            raise ValueError("task_limit")
        if sum(len(s.prerequisites) for s in self.skills) > 16:
            raise ValueError("prerequisite_limit")
        if len(self.model_dump_json(exclude={"history", "bindings"}).encode()) > 8192:
            raise ValueError("context_limit")
        if sum(len(m.body.encode()) for m in self.history) > 16384:
            raise ValueError("history_limit")
        return self

    def provider_view(self) -> TeachingContext:
        labels = {s.skill_id: s.label for s in self.skills}
        progress = None
        if self.lesson and self.lesson.progress_requested:
            progress = (
                self.lesson.progress.status if self.lesson.progress else "missing"
            )
        return TeachingContext(
            role=self.enrollment.role if self.enrollment else None,
            skills=tuple(
                f"{s.label}: {s.status}"
                + (
                    f" ({s.estimate}, {s.count} observations, {s.confidence})"
                    if s.status == "observed"
                    else ""
                )
                for s in self.skills
            ),
            objectives=self.lesson.objectives if self.lesson else (),
            progress=progress,
            due=tuple(
                f"{labels[d.skill_id]} due {d.due_at.isoformat()}" for d in self.due
            ),
            tasks=tuple(
                f"{labels[t.skill_id]}: {t.kind} {t.status} at {t.start_at.isoformat()}"
                for t in self.plan.tasks
            )
            if self.plan
            else (),
            history=tuple((m.speaker, m.body) for m in self.history),
        )


def require_student(actor: ActorContext) -> None:
    if (
        type(actor) is not ActorContext
        or actor.status != AccountStatus.ACTIVE
        or Role.STUDENT not in actor.roles
    ):
        raise MentorError("access_denied")


def consent_bindings(
    owner: OwnerSnapshot, selection: TutorContextSelection
) -> tuple[ConsentBinding, ...]:
    required: list[Purpose] = []
    if selection.use_learning_context:
        required.append("ai_personalization")
    if selection.history_ids or selection.skill_ids or selection.include_progress:
        required.append("ai_learning_history")
    grants = {c.purpose: c for c in owner.consents if c.granted and c.active_policy}
    if any(p not in grants for p in required):
        raise MentorError("consent_changed")
    return tuple(grants[p] for p in required)


def _history(
    conversation: Conversation, ids: tuple[UUID, ...], history: tuple[Message, ...]
) -> tuple[Message, ...]:
    selected = tuple(
        sorted(
            (m for m in history if m.id in ids), key=lambda m: (m.turn_no, m.position)
        )
    )
    if len(selected) != len(ids) or {m.id for m in selected} != set(ids):
        raise MentorError("context_unavailable")
    for user, assistant in zip(selected[::2], selected[1::2], strict=True):
        if (
            user.speaker != "user"
            or assistant.speaker != "assistant"
            or user.request_id != assistant.request_id
            or user.turn_no != assistant.turn_no
            or any(
                m.user_id != conversation.user_id
                or m.conversation_id != conversation.id
                for m in (user, assistant)
            )
        ):
            raise MentorError("context_unavailable")
    return selected


def assemble_context(
    owner: OwnerSnapshot,
    conversation: Conversation,
    selection: TutorContextSelection,
    history: tuple[Message, ...],
    now: datetime,
) -> TutorContext:
    """Select only named facts. The repository supplies committed history and checks source rights."""
    require_student(owner.actor)
    if conversation.user_id != owner.actor.user_id or conversation.state != "open":
        raise MentorError("access_denied")
    bindings = consent_bindings(owner, selection)
    enrollment = owner.enrollment if selection.use_learning_context else None
    if selection.use_learning_context and (
        not enrollment
        or not enrollment.active
        or not enrollment.graph_eligible
        or enrollment.id != selection.enrollment_id
    ):
        raise MentorError("context_unavailable")
    skills = tuple(
        sorted(
            (s for s in owner.skills if s.skill_id in selection.skill_ids),
            key=lambda s: s.skill_id,
        )
    )
    if len(skills) != len(selection.skill_ids) or any(
        s.as_of and s.as_of > utc(now) for s in skills
    ):
        raise MentorError("context_unavailable")
    lesson = None
    if selection.lesson_version_id:
        source = next(
            (l for l in owner.lessons if l.version_id == selection.lesson_version_id),
            None,
        )
        if (
            not source
            or not source.eligible
            or (enrollment and source.graph_id != enrollment.graph_id)
        ):
            raise MentorError("source_unavailable")
        objectives = tuple(
            s.text
            for s in sorted(source.sections, key=lambda s: s.section)
            if s.kind == "objective" and s.section in selection.objective_codes
        )
        if len(objectives) != len(selection.objective_codes):
            raise MentorError("context_unavailable")
        progress = (
            next((p for p in owner.progress if p.version_id == source.version_id), None)
            if selection.include_progress
            else None
        )
        lesson = LessonContext(
            version_id=source.version_id,
            review_revision=source.review_revision,
            objectives=objectives,
            progress=progress,
            progress_requested=selection.include_progress,
        )
    due: tuple[DueItem, ...] = ()
    if selection.include_revision:
        due = tuple(
            sorted(
                (
                    d
                    for d in owner.schedule
                    if d.skill_id in selection.skill_ids and d.due_at <= utc(now)
                ),
                key=lambda d: (d.due_at, d.skill_id),
            )
        )
    plan = None
    if selection.plan_id:
        if (
            not owner.plan
            or not owner.plan.active
            or owner.plan.id != selection.plan_id
        ):
            raise MentorError("context_unavailable")
        tasks = tuple(
            sorted(
                (
                    t
                    for t in owner.plan.tasks
                    if t.task_id in selection.task_ids
                    and t.skill_id in selection.skill_ids
                ),
                key=lambda t: (t.start_at, t.task_id),
            )
        )
        if len(tasks) != len(selection.task_ids):
            raise MentorError("context_unavailable")
        plan = Plan.model_validate(owner.plan.model_copy(update={"tasks": tasks}))
    return TutorContext(
        bindings=bindings,
        enrollment=enrollment,
        skills=skills,
        lesson=lesson,
        due=due,
        plan=plan,
        history=_history(conversation, selection.history_ids, history),
    )
