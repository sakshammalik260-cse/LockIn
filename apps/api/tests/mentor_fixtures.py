"""Synthetic-only FR-11 examples shared by the unit suite and local benchmark."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Event
from uuid import UUID

from lockin_api.authorization.service import AccountStatus, ActorContext, Role
from lockin_api.mentor.context import (
    ConsentBinding,
    DueItem,
    Enrollment,
    LessonProgress,
    OwnerSnapshot,
    Plan,
    PlanTask,
    SkillSummary,
)
from lockin_api.mentor.contracts import (
    TeachingIntent,
    TeachingLevel,
    Turn,
    TutorContextSelection,
)
from lockin_api.mentor.engine import MentorEngine
from lockin_api.mentor.provider import TutorProvider
from lockin_api.mentor.retrieval import LessonProjection, LessonSection, SkillWeight

NOW = datetime(2027, 1, 1, tzinfo=UTC)
QUESTION = "How does a Python loop work?"
SKILL = UUID(int=30)
GRAPH = UUID(int=31)
LESSON = UUID(int=32)
ENROLLMENT = UUID(int=33)
PLAN = UUID(int=34)
TASK = UUID(int=35)


def actor(number: int = 1) -> ActorContext:
    return ActorContext(
        UUID(int=number), AccountStatus.ACTIVE, 1, frozenset({Role.STUDENT})
    )


def lesson(version: UUID = LESSON, title: str = "Python loop") -> LessonProjection:
    return LessonProjection(
        version_id=version,
        graph_id=GRAPH,
        title=title,
        review_revision=3,
        material_fingerprint="a" * 64,
        review_fingerprint="a" * 64,
        license="synthetic",
        state="published",
        graph_published=True,
        reviewer_eligible=True,
        references_eligible=True,
        license_allowed=True,
        current=True,
        skills=(SkillWeight(skill_id=SKILL, weight=Decimal(1)),),
        sections=(
            LessonSection(
                kind="objective", section="objective.trace", text="Trace a Python loop."
            ),
            LessonSection(
                kind="explanation",
                section="explanation",
                text="Each iteration visits one item.",
            ),
        ),
    )


def owner(student: ActorContext | None = None) -> OwnerSnapshot:
    student = student or actor()
    return OwnerSnapshot(
        actor=student,
        consents=(
            ConsentBinding(
                user_id=student.user_id,
                purpose="ai_personalization",
                event_id=UUID(int=20),
                revision=1,
                policy_version="synthetic.v1",
                granted=True,
                active_policy=True,
            ),
            ConsentBinding(
                user_id=student.user_id,
                purpose="ai_learning_history",
                event_id=UUID(int=21),
                revision=1,
                policy_version="synthetic.v1",
                granted=True,
                active_policy=True,
            ),
        ),
        enrollment=Enrollment(
            user_id=student.user_id,
            id=ENROLLMENT,
            revision=1,
            role_id=UUID(int=40),
            role_version_id=UUID(int=41),
            role="developer",
            graph_id=GRAPH,
            active=True,
            graph_eligible=True,
        ),
        prior=Decimal("0.30"),
        skills=(SkillSummary(skill_id=SKILL, label="loops", status="unknown"),),
        lessons=(lesson(),),
        progress=(LessonProgress(version_id=LESSON, revision=2, status="in_progress"),),
        schedule=(DueItem(skill_id=SKILL, revision=2, due_at=NOW),),
        plan=Plan(
            id=PLAN,
            version=1,
            enrollment_id=ENROLLMENT,
            graph_id=GRAPH,
            active=True,
            tasks=(
                PlanTask(
                    task_id=TASK,
                    skill_id=SKILL,
                    kind="lesson",
                    status="pending",
                    start_at=NOW,
                    revision=1,
                ),
            ),
        ),
    )


def selection() -> TutorContextSelection:
    return TutorContextSelection(
        use_learning_context=True,
        enrollment_id=ENROLLMENT,
        skill_ids=(SKILL,),
        lesson_version_id=LESSON,
        objective_codes=("objective.trace",),
        include_progress=True,
        include_revision=True,
        plan_id=PLAN,
        task_ids=(TASK,),
    )


def turn(
    revision: int = 1,
    body: str = QUESTION,
    *,
    intent: TeachingIntent = TeachingIntent.EXPLAIN,
    level: TeachingLevel = TeachingLevel.BEGINNER,
    context: TutorContextSelection | None = None,
    topic: UUID | None = None,
    retry: UUID | None = None,
) -> Turn:
    return Turn(
        client_message_id=UUID(int=100 + revision),
        key=f"turn-{revision}",
        expected_revision=revision,
        body=body,
        intent=intent,
        level=level,
        selection=context or TutorContextSelection(),
        hint_topic_id=topic,
        retry_of_id=retry,
    )


class Clock:
    def __init__(self) -> None:
        self.now = NOW
        self.delays: list[float] = []

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)

    def wait(self, event: Event, seconds: float) -> bool:
        self.delays.append(seconds)
        self.advance(seconds)
        return event.is_set()


class Fixture:
    def __init__(self, provider: TutorProvider | None = None) -> None:
        self.student = actor()
        self.owner = owner()
        self.clock = Clock()
        self.engine = MentorEngine(
            self.snapshot, provider=provider, clock=self.clock, wait=self.clock.wait
        )
        self.thread = self.engine.create(self.student, UUID(int=11))

    def snapshot(self, user: UUID) -> OwnerSnapshot:
        return self.owner if user == self.student.user_id else owner(actor(user.int))
