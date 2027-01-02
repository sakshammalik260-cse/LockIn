"""FR-01/09/11/13, NFR-01/03/04/06/08. Lifecycle, ownership and failure fences."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier, Event
from uuid import UUID

import pytest
from pydantic import ValidationError

from lockin_api.authorization.service import AccountStatus, Role
from lockin_api.mentor.contracts import (
    Cancellation,
    MentorError,
    MentorRequest,
    TeachingIntent,
    Turn,
    TutorContextSelection,
    TutorFailure,
    TutorRequest,
    TutorResponse,
)
from lockin_api.mentor.provider import EXERCISE, HINTS, FixtureProvider

from .mentor_fixtures import SKILL, Fixture, actor, lesson, selection, turn


def submit(f: Fixture, command: Turn) -> MentorRequest:
    return f.engine.submit(f.student, f.thread.id, command)


def run(f: Fixture, command: Turn) -> MentorRequest:
    return f.engine.generate(f.student, submit(f, command).id)


def test_creation_and_submission_replay_are_permanent_and_ordered():
    f = Fixture()
    engine = f.engine
    request = submit(f, turn())
    assert submit(f, turn()) == request
    assert engine.create(f.student, f.thread.creation_id).revision == 2
    with pytest.raises(MentorError, match="idempotency_conflict"):
        engine.create(f.student, f.thread.creation_id, "doubt")
    with pytest.raises(MentorError, match="stale_revision"):
        engine.generate(f.student, request.id, expected_revision=2)
    saved = engine.generate(f.student, request.id)
    assert saved.state == "succeeded" and saved.revision == 3
    assert engine.generate(f.student, request.id) == saved
    assert submit(f, turn().model_copy(update={"key": "second-key"})) == saved
    for update in (
        {"body": "changed"},
        {"client_message_id": SKILL},
        {"key": "other", "level": "bad"},
    ):
        with pytest.raises((MentorError, ValidationError)):
            submit(f, turn().model_copy(update=update))
    with pytest.raises(MentorError, match="idempotency_conflict"):
        submit(f, turn(2).model_copy(update={"key": "second-key"}))
    assert len(engine.usage(f.student, request.id)) == 1
    assert run(f, turn(2, "unknown")).state == "failed"
    assert run(f, turn(3)).state == "succeeded"
    history = engine.history(f.student, f.thread.id)
    assert [(m.turn_no, m.position) for m in history] == [
        (2, 0),
        (2, 1),
        (3, 0),
        (4, 0),
        (4, 1),
    ]
    assert len({m.created_at for m in history}) == 1
    assert history[1].citations[0].version_id == f.owner.lessons[0].version_id
    assert engine.history(f.student, f.thread.id, limit=2) == history[:2]
    assert engine.history(f.student, f.thread.id, after=history[1].id) == history[2:]
    f.clock.advance(86401)
    assert submit(f, turn()) == saved and len(engine.usage(f.student, request.id)) == 1


def test_ownership_and_role_denial_for_every_private_operation():
    f = Fixture()
    e = f.engine
    r = submit(f, turn())
    other = actor(2)
    assert not e.conversations(other)
    for operation in (
        lambda: e.conversation(other, f.thread.id),
        lambda: e.history(other, f.thread.id),
        lambda: e.submit(other, f.thread.id, turn()),
        lambda: e.generate(other, r.id),
        lambda: e.status(other, r.id),
        lambda: e.usage(other, r.id),
        lambda: e.cancel(other, r.id, expected_revision=1),
        lambda: e.close(other, f.thread.id, expected_revision=2),
    ):
        with pytest.raises(MentorError, match="unavailable"):
            operation()
    for role in (Role.ADMIN, Role.CAMPUS, Role.AUTHOR, Role.REVIEWER):
        with pytest.raises(MentorError, match="access_denied"):
            e.history(replace(f.student, roles=frozenset({role})), f.thread.id)
    for invalid in (
        replace(f.student, status=AccountStatus.SUSPENDED),
        replace(f.student, auth_epoch=2),
    ):
        with pytest.raises(MentorError, match="access_denied"):
            e.status(invalid, r.id)
    assert e.status(f.student, r.id) == r


def test_conversation_paging_and_student_concurrency_bound():
    f = Fixture()
    e = f.engine
    other = e.create(f.student, UUID(int=45))
    third = e.create(f.student, UUID(int=46))
    page = e.conversations(f.student, limit=2)
    assert (
        e.conversations(f.student, after=page[-1].id) == e.conversations(f.student)[2:]
    )
    for count in (0, 101, True):
        with pytest.raises(MentorError, match="limit_invalid"):
            e.history(f.student, f.thread.id, limit=count)
    first = submit(f, turn())
    with pytest.raises(MentorError, match="conversation_busy"):
        submit(f, turn(2))
    e.submit(f.student, other.id, turn())
    with pytest.raises(MentorError, match="student_busy"):
        e.submit(f.student, third.id, turn())
    e.cancel(f.student, first.id, expected_revision=1)
    e.submit(f.student, third.id, turn())
    with pytest.raises(MentorError, match="stale_revision"):
        e.close(f.student, third.id, expected_revision=1)
    assert e.close(f.student, third.id, expected_revision=2).state == "closed"
    with pytest.raises(MentorError, match="unavailable"):
        e.history(f.student, third.id)


@pytest.mark.parametrize("same", [True, False])
def test_concurrent_submission_and_generation_have_one_winner(same):
    f = Fixture()
    barrier = Barrier(2)

    def submit_one(number: int):
        command = (
            turn()
            if same or not number
            else turn().model_copy(update={"client_message_id": SKILL, "key": "second"})
        )
        barrier.wait(timeout=5)
        try:
            return submit(f, command).id
        except MentorError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit_one, range(2)))
        ids = {r for r in results if isinstance(r, UUID)}
        assert len(ids) == 1
        assert results.count("conversation_busy") == int(not same)
        request_id = next(iter(ids))
        list(pool.map(lambda _: f.engine.generate(f.student, request_id), range(2)))
    assert len(f.engine.history(f.student, f.thread.id)) == 2
    assert len(f.engine.usage(f.student, request_id)) == 1


class Paused:
    def __init__(self) -> None:
        self.called = Event()
        self.resume = Event()
        self.signal: Cancellation | None = None
        self.calls = 0

    def generate(
        self, request: TutorRequest, cancellation: Cancellation
    ) -> TutorResponse | TutorFailure:
        self.calls += 1
        self.signal = cancellation
        self.called.set()
        if not self.resume.wait(5):
            raise RuntimeError("test_wait_expired")
        # Deliberately ignore cancellation to exercise the commit fence.
        return FixtureProvider().generate(request, Cancellation(lambda: False))


@pytest.mark.parametrize(
    "action", ["cancel", "close", "deadline", "withdraw", "retire", "stale", "complete"]
)
def test_late_result_and_finalization_fences(action):
    provider = Paused()
    f = Fixture(provider)
    e = f.engine
    request = submit(f, turn(context=selection()))
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(e.generate, f.student, request.id)
        assert provider.called.wait(5)
        assert e.generate(f.student, request.id).state == "generating"
        assert submit(f, turn(context=selection())).revision == 2
        if action == "cancel":
            with pytest.raises(MentorError, match="stale_revision"):
                e.cancel(f.student, request.id, expected_revision=1)
            e.cancel(f.student, request.id, expected_revision=2)
        elif action == "close":
            e.close(f.student, f.thread.id, expected_revision=2)
        elif action == "deadline":
            f.clock.advance(60)
        elif action == "withdraw":
            f.owner = f.owner.model_copy(update={"consents": ()})
        elif action == "retire":
            f.owner = f.owner.model_copy(
                update={"lessons": (lesson().model_copy(update={"state": "retired"}),)}
            )
        elif action == "stale":
            f.owner = f.owner.model_copy(update={"schedule": ()})
        if action in ("cancel", "close", "deadline"):
            assert provider.signal and provider.signal.is_cancelled()
        provider.resume.set()
        result = future.result(timeout=5)
    assert provider.calls == 1
    if action == "complete":
        assert result.state == "succeeded"
        assert e.cancel(f.student, request.id, expected_revision=2) == result
    elif action in ("cancel", "close"):
        assert result.state == "cancelled" and not result.assistant_id
        if action == "cancel":
            assert e.usage(f.student, request.id)[0].usage.output_tokens == 24
            assert len(e.history(f.student, f.thread.id)) == 1
    else:
        assert result.state == "failed" and not result.assistant_id and result.failure
        assert (
            result.failure.code
            == {
                "deadline": "deadline_exceeded",
                "withdraw": "consent_changed",
                "retire": "source_unavailable",
                "stale": "context_stale",
            }[action]
        )
        assert e.usage(f.student, request.id)[0].outcome == "failed"


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        ("permanent", "provider_rejected"),
        ("timeout", "deadline_exceeded"),
        ("unknown", "dispatch_unknown"),
        ("unsupported", "unsupported"),
        ("malformed", "invalid_output"),
        ("invalid_citation", "invalid_citation"),
    ],
)
def test_failures_are_terminal_without_assistant_or_automatic_redispatch(outcome, code):
    f = Fixture(FixtureProvider((outcome,)))
    result = run(f, turn())
    assert (
        result.failure and result.failure.code == code and not result.failure.retryable
    )
    assert len(result.attempts) == 1 and not result.assistant_id
    assert len(f.engine.history(f.student, f.thread.id)) == 1
    assert f.engine.generate(f.student, result.id) == result
    (row,) = f.engine.usage(f.student, result.id)
    if outcome == "unknown":
        assert row.outcome == "unknown" and row.usage.input_tokens is None
    if outcome == "permanent":
        assert row.usage.output_tokens == 0
    with pytest.raises(MentorError, match="retry_invalid"):
        submit(f, turn(2, retry=result.id))


def test_bounded_retry_preserves_deadline_and_claims():
    f = Fixture(FixtureProvider(("transient", "transient", "success")))
    result = run(f, turn())
    assert result.state == "succeeded" and result.revision == 7
    assert f.clock.delays == [0.25, 0.5]
    assert [a.claim_revision for a in result.attempts] == [2, 4, 6]
    assert len({a.operation_id for a in result.attempts}) == 3
    assert [u.outcome for u in f.engine.usage(f.student, result.id)] == [
        "failed",
        "failed",
        "succeeded",
    ]
    assert len(f.engine.history(f.student, f.thread.id)) == 2


def test_deadline_before_claim_and_retry_without_time_to_wait():
    f = Fixture(FixtureProvider(("transient",)))
    pending = submit(f, turn())
    f.clock.advance(60)
    result = f.engine.generate(f.student, pending.id)
    assert result.failure and result.failure.retryable and not result.attempts
    second = submit(f, turn(2, retry=result.id))
    f.clock.advance(59.75)
    failed = f.engine.generate(f.student, second.id)
    assert failed.failure and failed.failure.code == "provider_unavailable"
    assert len(failed.attempts) == 1 and not f.clock.delays
    with pytest.raises(MentorError, match="retry_invalid"):
        submit(f, turn(3, retry=result.id))


def test_progressive_hints_advance_only_after_success():
    f = Fixture(FixtureProvider(("transient", "success")))

    def hint(rev: int, retry: UUID | None = None) -> Turn:
        return turn(rev, EXERCISE, intent=TeachingIntent.HINT, topic=SKILL, retry=retry)

    pending = submit(f, hint(1))
    assert f.engine.cancel(f.student, pending.id, expected_revision=1).hint_step == 1
    failed = submit(f, hint(2))
    f.clock.advance(60)
    assert f.engine.generate(f.student, failed.id).state == "failed"
    for index in range(3):
        command = hint(3 + index, failed.id if index == 0 else None)
        result = run(f, command)
        assert result.hint_step == index + 1 and result.state == "succeeded"
        assert submit(f, command) == result
        assert HINTS[index] in f.engine.history(f.student, f.thread.id)[-1].body
    with pytest.raises(MentorError, match="hints_exhausted"):
        submit(f, hint(6))
    assert (
        submit(f, hint(6).model_copy(update={"hint_topic_id": UUID(int=123)})).hint_step
        == 1
    )


@pytest.mark.parametrize(
    ("intent", "body", "text"),
    [
        (TeachingIntent.CODE_EXPLANATION, "for n in [2, 4]: print(n)", "2 and then 4"),
        (
            TeachingIntent.MISCONCEPTION,
            "Does a stack remove the oldest item first?",
            "newest",
        ),
        (TeachingIntent.PRACTICE, "Give me a stack exercise.", "ungraded"),
        (TeachingIntent.SOCRATIC, "How does a stack work?", "which item"),
        (TeachingIntent.ROADMAP, "What should I study next?", "unknown"),
        (TeachingIntent.REVISION, "What is due for review?", "loops due"),
    ],
)
def test_teaching_scenarios_do_not_change_owner_facts(intent, body, text):
    f = Fixture()
    facts = f.owner.model_dump()
    result = run(f, turn(body=body, intent=intent, context=selection()))
    assert result.state == "succeeded"
    assert text in f.engine.history(f.student, f.thread.id)[1].body
    assert facts == f.owner.model_dump()


class Capture:
    def __init__(self) -> None:
        self.requests: list[TutorRequest] = []

    def generate(
        self, request: TutorRequest, cancellation: Cancellation
    ) -> TutorResponse | TutorFailure:
        self.requests.append(request)
        return FixtureProvider().generate(request, cancellation)


def test_history_is_explicit_ordered_and_complete():
    provider = Capture()
    f = Fixture(provider)
    run(f, turn())
    run(f, turn(2, "How does a stack work?"))
    run(f, turn(3, "unsupported"))
    messages = f.engine.history(f.student, f.thread.id)
    selected = TutorContextSelection(history_ids=(messages[3].id, messages[2].id))
    assert run(f, turn(4, context=selected)).state == "succeeded"
    assert provider.requests[-1].context.history == tuple(
        (m.speaker, m.body) for m in messages[2:4]
    )
    assert all(not request.context.history for request in provider.requests[:3])
    for ids in ((messages[0].id, messages[3].id), (messages[4].id, messages[1].id)):
        with pytest.raises(MentorError, match="context_unavailable"):
            submit(f, turn(5, context=TutorContextSelection(history_ids=ids)))
    other = f.engine.create(f.student, UUID(int=13))
    with pytest.raises(MentorError, match="context_unavailable"):
        f.engine.submit(f.student, other.id, turn(context=selected))


@pytest.mark.parametrize(
    "change",
    [
        "withdraw",
        "new_grant",
        "obsolete",
        "new_policy",
        "changed_skill",
        "new_plan",
        "new_enrollment",
        "replacement",
    ],
)
def test_projection_and_consent_fences_before_dispatch(change):
    f = Fixture()
    request = submit(f, turn(context=selection()))
    owner = f.owner
    if change in ("withdraw", "new_grant", "obsolete", "new_policy"):
        grant = owner.consents[0].model_copy(
            update={
                "withdraw": {"granted": False},
                "new_grant": {"event_id": SKILL, "revision": 2},
                "obsolete": {"active_policy": False},
                "new_policy": {"policy_version": "synthetic.v2"},
            }[change]
        )
        f.owner = owner.model_copy(update={"consents": (grant, owner.consents[1])})
        expected = "consent_changed"
    elif change == "replacement":
        f.owner = owner.model_copy(update={"lessons": (lesson(UUID(int=80)),)})
        expected = "source_unavailable"
    else:
        assert owner.plan and owner.enrollment
        f.owner = owner.model_copy(
            update={
                "changed_skill": {
                    "skills": (
                        owner.skills[0].model_copy(update={"status": "excluded_only"}),
                    )
                },
                "new_plan": {"plan": owner.plan.model_copy(update={"version": 2})},
                "new_enrollment": {
                    "enrollment": owner.enrollment.model_copy(update={"revision": 2})
                },
            }[change]
        )
        expected = "context_stale"
    result = f.engine.generate(f.student, request.id)
    assert result.failure and result.failure.code == expected
    assert not f.engine.usage(f.student, request.id)


def test_grant_changes_during_backoff_prevent_redispatch():
    f = Fixture(FixtureProvider(("transient", "success")))
    request = submit(f, turn(context=selection()))

    def revoke(event: Event, seconds: float) -> bool:
        f.owner = f.owner.model_copy(update={"consents": ()})
        return f.clock.wait(event, seconds)

    f.engine._wait = revoke
    result = f.engine.generate(f.student, request.id)
    assert result.failure and result.failure.code == "consent_changed"
    assert len(result.attempts) == 1


def test_revocation_and_source_retirement_fence_delivery_and_replay():
    f = Fixture()
    result = run(f, turn(context=selection()))
    old = f.owner
    for change, error in (
        ({"consents": ()}, "consent_changed"),
        (
            {"lessons": (lesson().model_copy(update={"state": "retired"}),)},
            "source_unavailable",
        ),
        ({"schedule": ()}, "context_stale"),
    ):
        f.owner = old.model_copy(update=change)
        for action in (
            lambda: f.engine.status(f.student, result.id),
            lambda: f.engine.history(f.student, f.thread.id),
            lambda: submit(f, turn(context=selection())),
        ):
            with pytest.raises(MentorError, match=error):
                action()


def test_no_source_and_unsupported_questions_are_distinct():
    f = Fixture()
    f.owner = f.owner.model_copy(update={"lessons": ()})
    with pytest.raises(MentorError, match="source_unavailable"):
        submit(f, turn().model_copy(update={"source_required": True}))
    assert run(f, turn()).state == "succeeded"
    assistant = f.engine.history(f.student, f.thread.id)[1]
    assert not assistant.citations and assistant.body.startswith("general:")
    result = run(f, turn(2, "What is the answer to this question?"))
    assert result.failure and result.failure.code == "unsupported"


def test_rejects_foreign_citation_from_an_earlier_turn():
    class WrongCitation(Capture):
        def generate(
            self, request: TutorRequest, cancellation: Cancellation
        ) -> TutorResponse | TutorFailure:
            response = super().generate(request, cancellation)
            if isinstance(response, TutorResponse) and len(self.requests) > 1:
                return response.model_copy(
                    update={"handles": (self.requests[0].passages[0][0],)}
                )
            return response

    f = Fixture(WrongCitation())
    assert run(f, turn()).state == "succeeded"
    second = run(f, turn(2))
    assert second.failure and second.failure.code == "invalid_citation"
    assert len(f.engine.history(f.student, f.thread.id)) == 3


def test_capacity_rejects_overflow_without_evicting_replays(monkeypatch):
    monkeypatch.setattr("lockin_api.mentor.engine.MAX_REQUESTS", 1)
    monkeypatch.setattr("lockin_api.mentor.engine.MAX_CONVERSATIONS", 1)
    f = Fixture()
    saved = run(f, turn())
    with pytest.raises(MentorError, match="capacity_exceeded"):
        f.engine.create(f.student, UUID(int=80))
    with pytest.raises(MentorError, match="capacity_exceeded"):
        submit(f, turn(2))
    assert submit(f, turn()) == saved
    assert f.engine.create(f.student, f.thread.creation_id).revision == 2
