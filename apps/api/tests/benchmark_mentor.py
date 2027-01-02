"""FR-11/NFR-05. Synthetic workload only. Run from the root with python -m apps.api.tests.benchmark_mentor."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import median
from threading import Event, local
from time import perf_counter
from uuid import UUID

from lockin_api.mentor.context import DueItem, OwnerSnapshot, PlanTask, SkillSummary
from lockin_api.mentor.contracts import (
    Cancellation,
    MentorError,
    TeachingBlock,
    TutorContextSelection,
    TutorFailure,
    TutorRequest,
    TutorResponse,
)
from lockin_api.mentor.engine import MentorEngine
from lockin_api.mentor.provider import FixtureProvider

from .mentor_fixtures import (
    ENROLLMENT,
    NOW,
    PLAN,
    actor,
    lesson,
    owner,
    turn,
)

WARMUPS = 5
SAMPLES = 100


class TimedProvider:
    """Measure actual wait time separately from scripted response construction."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.local = local()

    def generate(
        self, request: TutorRequest, cancellation: Cancellation
    ) -> TutorResponse | TutorFailure:
        result = FixtureProvider().generate(request, cancellation)
        if (
            isinstance(result, TutorResponse)
            and request.question == "How does a stack work?"
        ):
            # Fill history with bounded synthetic text, without inflating the timed response.
            return TutorResponse.model_validate(
                result.model_copy(
                    update={
                        "blocks": (TeachingBlock(kind="explanation", text="x" * 2640),),
                        "handles": (),
                    }
                )
            )
        start = perf_counter()
        if self.delay:
            Event().wait(self.delay)
        self.local.wait = perf_counter() - start if self.delay else 0.0
        return result


def snapshot(number: int, candidates: int, near: bool) -> OwnerSnapshot:
    facts = owner(actor(number))
    lessons = tuple(lesson(UUID(int=1000 + i)) for i in range(candidates))
    if not near:
        return facts.model_copy(update={"lessons": lessons})
    skills = tuple(
        SkillSummary(
            skill_id=UUID(int=30 + i),
            label="loops",
            status="unknown",
            prerequisites=(UUID(int=100 + 2 * i), UUID(int=101 + 2 * i)),
        )
        for i in range(8)
    )
    due = tuple(
        DueItem(skill_id=s.skill_id, due_at=NOW, revision=1) for s in skills[:5]
    )
    tasks = tuple(
        PlanTask(
            task_id=UUID(int=200 + i),
            skill_id=s.skill_id,
            kind="lesson",
            start_at=NOW,
            status="pending",
            revision=1,
        )
        for i, s in enumerate(skills[:5])
    )
    assert facts.plan
    return OwnerSnapshot.model_validate(
        facts.model_copy(
            update={
                "lessons": lessons,
                "skills": skills,
                "schedule": due,
                "plan": facts.plan.model_copy(update={"tasks": tasks}),
            }
        )
    )


@dataclass(frozen=True)
class Sample:
    processing: float
    wait: float
    duplicate: float
    competing: float


def summary(times: list[float]) -> list[float]:
    values = sorted(t * 1000 for t in times)
    return [
        round(median(values), 3),
        round(values[(95 * len(values) + 99) // 100 - 1], 3),
        round(values[-1], 3),
    ]


def benchmark(students: int, candidates: int, near: bool, delay: float) -> dict:
    owners = {
        UUID(int=i): snapshot(i, candidates, near) for i in range(1, students + 1)
    }
    provider = TimedProvider(delay)
    engine = MentorEngine(owners.__getitem__, provider=provider)
    selections = {}
    threads = {}
    for user, facts in owners.items():
        conversation = engine.create(facts.actor, UUID(int=11))
        threads[user] = conversation.id
        selections[user] = TutorContextSelection()
        if near:
            for rev in range(1, 7):
                request = engine.submit(
                    facts.actor, conversation.id, turn(rev, "How does a stack work?")
                )
                assert engine.generate(facts.actor, request.id).state == "succeeded"
            history = engine.history(facts.actor, conversation.id)
            assert facts.plan
            selections[user] = TutorContextSelection(
                use_learning_context=True,
                enrollment_id=ENROLLMENT,
                skill_ids=tuple(s.skill_id for s in facts.skills),
                include_revision=True,
                plan_id=PLAN,
                task_ids=tuple(t.task_id for t in facts.plan.tasks),
                history_ids=tuple(m.id for m in history),
            )

    def measure(number: int) -> Sample:
        user = UUID(int=number % students + 1)
        student = owners[user].actor
        thread = threads[user]
        revision = engine.conversation(student, thread).revision
        command = turn(revision, context=selections[user])
        other = command.model_copy(
            update={"key": "competitor", "client_message_id": UUID(int=900)}
        )
        start = perf_counter()
        request = engine.submit(student, thread, command)
        admitted = perf_counter()
        try:
            engine.submit(student, thread, other)
        except MentorError as error:
            if error.code != "conversation_busy":
                raise
        else:
            raise AssertionError("competing turn admitted")
        generating = perf_counter()
        result = engine.generate(student, request.id)
        complete = perf_counter()
        assert result.state == "succeeded"
        assert engine.submit(student, thread, command) == result
        duplicate = perf_counter() - complete
        assert len(engine.usage(student, request.id)) == 1
        waited = provider.local.wait
        return Sample(
            admitted - start + complete - generating - waited,
            waited,
            duplicate,
            generating - admitted,
        )

    with ThreadPoolExecutor(max_workers=students) as pool:
        for i in range(WARMUPS):
            measure(i)
        samples: list[Sample] = []
        start = perf_counter()
        for i in range(0, SAMPLES, students):
            samples.extend(pool.map(measure, range(i, min(i + students, SAMPLES))))
        elapsed = perf_counter() - start
    return {
        "students": students,
        "candidates": candidates,
        "near": near,
        "delay_ms": delay * 1000,
        "samples": len(samples),
        "rejected": len(samples),
        "errors": 0,
        "turns_per_second": round(len(samples) / elapsed, 2),
        "processing_ms": summary([sample.processing for sample in samples]),
        "wait_ms": summary([sample.wait for sample in samples]),
        "duplicate_ms": summary([sample.duplicate for sample in samples]),
        "competing_ms": summary([sample.competing for sample in samples]),
    }


if __name__ == "__main__":
    for delay in (0.0, 0.005):
        for students in (1, 5, 20):
            for near in (False, True):
                for count in (0, 1, 128):
                    print(
                        json.dumps(benchmark(students, count, near, delay)), flush=True
                    )
