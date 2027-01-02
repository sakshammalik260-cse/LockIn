"""FR-11/13, NFR-01/03/04/05/08. Pure fixture, projection and protocol tests."""

import hashlib
from decimal import Decimal, localcontext
from uuid import UUID

import pytest
from pydantic import ValidationError

from lockin_api.mentor.context import OwnerSnapshot, SkillSummary, assemble_context
from lockin_api.mentor.contracts import (
    Cancellation,
    MentorError,
    TeachingBlock,
    TeachingIntent,
    TeachingLevel,
    Turn,
    TutorContextSelection,
    TutorFailure,
    TutorRequest,
    TutorResponse,
    TutorUsage,
)
from lockin_api.mentor.provider import EXAMPLES, FixtureProvider
from lockin_api.mentor.retrieval import (
    LessonProjection,
    LessonSection,
    SkillWeight,
    retrieve,
)
from lockin_api.mentor.usage import MemoryUsage

from .mentor_fixtures import (
    GRAPH,
    LESSON,
    NOW,
    QUESTION,
    SKILL,
    Fixture,
    actor,
    lesson,
    selection,
    turn,
)


@pytest.mark.parametrize(
    "invalid",
    [
        {"schema_version": True},
        {"schema_version": 2},
        {"body": " "},
        {"body": "\x00"},
        {"body": "\ud800"},
        {"body": "a" * 8001},
        {"client_message_id": UUID(int=0)},
        {"client_message_id": str(SKILL)},
        {"expected_revision": True},
        {"expected_revision": 0},
        {"intent": "explain"},
        {"level": "expert"},
        {"unexpected": 1},
        {"assessment_id": SKILL},
        {"intent": TeachingIntent.HINT},
        {"hint_topic_id": SKILL},
        {"key": "bad key"},
        {"intent": TeachingIntent.CODE_EXPLANATION, "body": "a" * 4001},
    ],
)
def test_strict_turn_rejects_invalid_input(invalid):
    with pytest.raises(ValidationError):
        Turn.model_validate(turn().model_copy(update=invalid))


def test_contracts_are_frozen_and_revalidate_nested_copies():
    with pytest.raises(ValidationError):
        turn().body = "changed"
    with pytest.raises(ValidationError):
        Turn.model_validate(
            turn().model_copy(
                update={
                    "selection": selection().model_copy(
                        update={"skill_ids": (SKILL, SKILL)}
                    )
                }
            )
        )
    with pytest.raises(ValidationError):
        TutorFailure(code="dispatch_unknown", retryable=True)


@pytest.mark.parametrize(
    "invalid",
    [
        {"skill_ids": (SKILL, SKILL)},
        {"skill_ids": tuple(UUID(int=i) for i in range(1, 10))},
        {"objective_codes": ("a",) * 9},
        {"task_ids": (SKILL,) * 6},
        {"history_ids": tuple(UUID(int=i) for i in range(1, 15))},
        {"history_ids": (SKILL,)},
        {"use_learning_context": False},
        {"include_revision": True, "skill_ids": ()},
        {"enrollment_id": None},
        {"lesson_version_id": None},
        {"plan_id": None},
    ],
)
def test_selection_bounds(invalid):
    with pytest.raises(ValidationError):
        TutorContextSelection.model_validate(selection().model_copy(update=invalid))


@pytest.mark.parametrize(
    "invalid",
    [
        {"input_tokens": -1},
        {"input_tokens": 8193},
        {"output_tokens": 1025},
        {"output_tokens": False},
        {"input_tokens": 0.0},
        {"estimated_cost_inr": 0},
        {"actual_cost_inr": "0"},
    ],
)
def test_usage_enforces_integral_bounds_and_null_cost(invalid):
    with pytest.raises(ValidationError):
        TutorUsage.model_validate(invalid)


def test_usage_acknowledgements_preserve_zero_unknown_and_detect_conflicts():
    ledger = MemoryUsage()
    ledger.claim(SKILL)
    ledger.claim(SKILL)
    assert ledger.get(SKILL).quantities() == (("ai_request", "request", 1),)
    ledger.acknowledge(SKILL, "failed", TutorUsage(input_tokens=0))
    ledger.acknowledge(SKILL, "failed", TutorUsage(input_tokens=0))
    assert ledger.get(SKILL).quantities()[-1] == ("input_tokens", "token", 0)
    ledger.acknowledge(SKILL, "failed", TutorUsage(output_tokens=8))
    assert ledger.get(SKILL).usage == TutorUsage(input_tokens=0, output_tokens=8)
    with pytest.raises(MentorError, match="usage_conflict"):
        ledger.acknowledge(SKILL, "failed", TutorUsage(input_tokens=1))
    with pytest.raises(MentorError, match="usage_conflict"):
        ledger.acknowledge(SKILL, "succeeded", TutorUsage())
    with pytest.raises(MentorError, match="usage_unavailable"):
        ledger.acknowledge(LESSON, "unknown", TutorUsage())


def test_context_only_contains_authorized_facts():
    f = Fixture()
    before = f.owner
    context = assemble_context(before, f.thread, selection(), (), NOW)
    assert context.enrollment == before.enrollment
    assert context.due == before.schedule and context.plan == before.plan
    assert context.lesson and context.lesson.progress == before.progress[0]
    assert context.lesson.objectives == ("Trace a Python loop.",)
    assert len(context.bindings) == 2
    view = context.provider_view()
    assert view.skills == ("loops: unknown",)
    assert view.history == () and view.progress == "in_progress"
    assert (
        b"0.30" not in view.encoded()
        and str(f.student.user_id).encode() not in view.encoded()
    )
    assert before == f.owner
    plain = assemble_context(before, f.thread, TutorContextSelection(), (), NOW)
    assert not plain.bindings and not plain.skills and not plain.enrollment
    assert not plain.due and not plain.plan and not plain.history


@pytest.mark.parametrize("status", ["unknown", "excluded_only", "pending_model"])
def test_unobserved_skill_never_gets_a_numeric_estimate(status):
    with pytest.raises(ValidationError):
        SkillSummary(
            skill_id=SKILL, label="loops", status=status, estimate=Decimal("0.3")
        )
    f = Fixture()
    skill = SkillSummary(skill_id=SKILL, label="loops", status=status)
    context = assemble_context(
        f.owner.model_copy(update={"skills": (skill,)}), f.thread, selection(), (), NOW
    )
    assert context.provider_view().skills == (f"loops: {status}",)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "1.01"])
def test_observation_rejects_invalid_probability(value):
    with pytest.raises(ValidationError):
        SkillSummary(
            skill_id=SKILL,
            label="loops",
            status="observed",
            estimate=Decimal(value),
            count=1,
            as_of=NOW,
            confidence="limited",
            model_id=GRAPH,
            revision=1,
        )


def test_observed_zero_is_distinct_from_unknown_and_model_prior():
    f = Fixture()
    skill = SkillSummary(
        skill_id=SKILL,
        label="loops",
        status="observed",
        estimate=Decimal(0),
        count=1,
        as_of=NOW,
        confidence="limited",
        model_id=GRAPH,
        revision=1,
    )
    context = assemble_context(
        f.owner.model_copy(update={"skills": (skill,)}), f.thread, selection(), (), NOW
    )
    assert context.provider_view().skills == (
        "loops: observed (0, 1 observations, limited)",
    )


def test_empty_learning_state_and_missing_selection_fail_closed():
    f = Fixture()
    bare = OwnerSnapshot(actor=f.student, consents=f.owner.consents)
    assert (
        assemble_context(bare, f.thread, TutorContextSelection(), (), NOW).enrollment
        is None
    )
    with pytest.raises(MentorError, match="context_unavailable"):
        assemble_context(bare, f.thread, selection(), (), NOW)
    with pytest.raises(MentorError, match="access_denied"):
        assemble_context(OwnerSnapshot(actor=actor(2)), f.thread, selection(), (), NOW)
    with pytest.raises(ValidationError):
        OwnerSnapshot.model_validate(f.owner.model_copy(update={"actor": actor(2)}))


@pytest.mark.parametrize(
    "change",
    [
        {"state": "draft"},
        {"state": "retired"},
        {"state": "approved"},
        {"state": "review"},
        {"current": False},
        {"reviewer_eligible": False},
        {"graph_published": False},
        {"license_allowed": False},
        {"references_eligible": False},
        {"material_fingerprint": "b" * 64},
    ],
)
def test_ineligible_lessons_excluded_before_ranking(change):
    item = LessonProjection.model_validate(lesson().model_copy(update=change))
    assert not retrieve(QUESTION, (item,), SKILL)
    with pytest.raises(MentorError, match="source_unavailable"):
        retrieve(QUESTION, (item,), SKILL, lesson_version_id=LESSON)


def test_nfkc_whole_words_casefold_and_exact_source_provenance():
    item = lesson(title="Straße ＰＹＴＨＯＮ").model_copy(
        update={
            "sections": (
                LessonSection(
                    kind="explanation", section="explanation", text="A single item."
                ),
            )
        }
    )
    assert not retrieve("pythonic strassen", (item,), SKILL)
    selected = retrieve("STRASSE python", (item,), SKILL)
    assert len(selected) == 1
    citation = selected[0].citation
    assert citation.version_id == LESSON and citation.review_revision == 3
    assert citation.excerpt_digest == hashlib.sha256(b"A single item.").hexdigest()
    assert (
        citation.review_fingerprint == item.review_fingerprint
        and citation.license == item.license
    )
    assert selected[0].handle != retrieve("STRASSE python", (item,), GRAPH)[0].handle


def test_rank_order_independent_of_input_and_decimal_precision():
    values = []
    for number, title, weight, extra in (
        (1, "Python loop", "1", False),
        (2, "Python", "2", False),
        (3, "Python", "2.000001", False),
        (4, "Python", "2.000001", False),
        (5, "other", "0.01", True),
    ):
        skills = (SkillWeight(skill_id=SKILL, weight=Decimal(weight)),)
        if extra:
            skills += (SkillWeight(skill_id=GRAPH, weight=Decimal("0.01")),)
        values.append(
            lesson(UUID(int=number), title).model_copy(
                update={
                    "skills": skills,
                    "sections": (
                        LessonSection(
                            kind="explanation", section="explanation", text="Example."
                        ),
                    ),
                }
            )
        )
    candidates = tuple(values)
    with localcontext() as ctx:
        ctx.prec = 2
        result = retrieve(QUESTION, candidates, LESSON, skill_ids=(SKILL, GRAPH))
    assert [p.citation.version_id.int for p in result] == [5, 1, 3, 4, 2]
    assert result == retrieve(
        QUESTION, candidates[::-1], LESSON, skill_ids=(SKILL, GRAPH)
    )
    assert (
        len(retrieve(QUESTION, candidates, LESSON, lesson_version_id=UUID(int=2))) == 1
    )


def test_candidate_and_passage_limits():
    candidates = tuple(lesson(UUID(int=i)) for i in range(1, 129))
    assert len(retrieve(QUESTION, candidates, SKILL)) == 6
    with pytest.raises(MentorError, match="resource_limit"):
        retrieve(QUESTION, candidates + (lesson(),), SKILL)
    with pytest.raises(MentorError, match="resource_limit"):
        retrieve(" ".join(str(i) for i in range(33)), (), SKILL)
    large = lesson().model_copy(
        update={
            "sections": (
                LessonSection(kind="explanation", section="a", text="\U0001f600" * 513),
                LessonSection(kind="explanation", section="b", text="\U0001f600" * 512),
            )
        }
    )
    assert [p.citation.section for p in retrieve(QUESTION, (large,), SKILL)] == ["b"]


def test_no_private_fields_or_invalid_source_urls_in_lesson():
    for extra in (
        {"answer_key": "private"},
        {"review_notes": "private"},
        {"source_url": "javascript:alert(1)"},
    ):
        with pytest.raises(ValidationError):
            LessonProjection.model_validate(lesson().model_copy(update=extra))


def envelope() -> TutorRequest:
    f = Fixture()
    return TutorRequest(
        request_id=SKILL,
        operation_id=GRAPH,
        attempt=1,
        provider="synthetic",
        model_version="fixture-v1",
        template_version="tutor-v1",
        mode="teacher",
        intent=TeachingIntent.EXPLAIN,
        level=TeachingLevel.BEGINNER,
        question=QUESTION,
        context=assemble_context(
            f.owner, f.thread, selection(), (), NOW
        ).provider_view(),
        passages=(),
        deadline_at=NOW,
    )


def test_multibyte_and_combined_envelope_limits():
    request = envelope()
    assert len(turn(body="\U0001f600" * 8000).body.encode()) == 32000
    assert (
        len(
            turn(
                body="\U0001f600" * 4000, intent=TeachingIntent.CODE_EXPLANATION
            ).body.encode()
        )
        == 16000
    )
    history = (("user", "\U0001f600" * 2048), ("assistant", "\U0001f600" * 2048))
    context = request.context.model_copy(
        update={"history": history, "objectives": ("z" * 4000,)}
    )
    passages = tuple((f"s{i}-{SKILL.hex}", "\U0001f600" * 512) for i in range(1, 7))
    with pytest.raises(ValidationError, match="envelope_limit"):
        TutorRequest.model_validate(
            request.model_copy(
                update={
                    "question": "\U0001f600" * 8000,
                    "context": context,
                    "passages": passages,
                }
            )
        )
    with pytest.raises(ValidationError, match="history_limit"):
        TutorRequest.model_validate(
            request.model_copy(
                update={
                    "context": context.model_copy(
                        update={
                            "history": history + (("user", "x"), ("assistant", "y"))
                        }
                    )
                }
            )
        )


@pytest.mark.parametrize("question", list(EXAMPLES))
def test_level_scripts_are_deterministic_across_opaque_ids(question):
    provider = FixtureProvider()
    signal = Cancellation(lambda: False)
    texts = set()
    for level in TeachingLevel:
        request = envelope().model_copy(update={"question": question, "level": level})
        a = provider.generate(request, signal)
        b = provider.generate(
            request.model_copy(
                update={"request_id": LESSON, "operation_id": UUID(int=89)}
            ),
            signal,
        )
        assert isinstance(a, TutorResponse) and isinstance(b, TutorResponse)
        assert a.blocks == b.blocks and a.usage == b.usage
        texts.add(a.render())
    assert len(texts) == 3


def test_response_limits_and_invalid_citation_shapes():
    block = TeachingBlock(kind="explanation", text="text")
    for blocks in (
        (block,) * 9,
        (TeachingBlock(kind="practice", text="test"),) * 6,
        (TeachingBlock(kind="explanation", text="a" * 4000),),
    ):
        with pytest.raises(ValidationError):
            TutorResponse(
                request_id=SKILL,
                operation_id=GRAPH,
                provider="synthetic",
                model_version="fixture-v1",
                blocks=blocks,
                usage=TutorUsage(),
            )
    with pytest.raises(ValidationError):
        TeachingBlock(kind="explanation", text="text", basis="source")
    with pytest.raises(ValidationError):
        TeachingBlock.model_validate(
            {
                "kind": "explanation",
                "text": "x",
                "source_url": "https://invalid.example",
            }
        )
