"""FR-11/NFR-01/03/04/06/08. Process-local synthetic conversations and fenced dispatch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Event, RLock
from typing import Literal
from uuid import UUID, uuid4

from pydantic import ValidationError

from lockin_api.authorization.service import ActorContext
from lockin_api.mentor.context import (
    OwnerSnapshot,
    TutorContext,
    assemble_context,
    consent_bindings,
    require_student,
)
from lockin_api.mentor.contracts import (
    DEADLINE,
    MAX_ATTEMPTS,
    MAX_REVISION,
    Cancellation,
    Conversation,
    FailureCode,
    GenerationAttempt,
    MentorError,
    MentorRequest,
    Message,
    Mode,
    RetrievedPassage,
    TeachingIntent,
    Turn,
    TutorFailure,
    TutorRequest,
    TutorResponse,
    TutorUsage,
    fingerprint,
    identifier,
    utc,
)
from lockin_api.mentor.provider import EXERCISE, FixtureProvider, TutorProvider
from lockin_api.mentor.retrieval import retrieve
from lockin_api.mentor.usage import MemoryUsage, Result, UsagePort, UsageRecord

MAX_CONVERSATIONS = 128
MAX_REQUESTS = 512
MAX_KEYS = 1024
BACKOFF = (0.25, 0.5)


@dataclass(slots=True)
class _Thread:
    conversation: Conversation
    messages: list[Message] = field(default_factory=list)
    clients: dict[UUID, UUID] = field(default_factory=dict)
    keys: dict[str, UUID] = field(default_factory=dict)
    live: UUID | None = None


@dataclass(slots=True)
class _Record:
    request: MentorRequest
    turn: Turn
    context: TutorContext
    passages: tuple[RetrievedPassage, ...]
    first_operation_id: UUID
    stop: Event = field(default_factory=Event)
    retry_id: UUID | None = None


def _page_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise MentorError("limit_invalid")


def _revision(value: int) -> None:
    if type(value) is not int or not 1 <= value <= MAX_REVISION:
        raise MentorError("revision_invalid")


def _validate_result(
    envelope: TutorRequest, result: object
) -> TutorResponse | TutorFailure:
    if type(result) is TutorFailure:
        try:
            return TutorFailure.model_validate(result)
        except ValidationError:
            return TutorFailure(code="invalid_output")
    if type(result) is not TutorResponse:
        return TutorFailure(code="invalid_output")
    try:
        response = TutorResponse.model_validate(result)
    except ValidationError as error:
        code: FailureCode = (
            "invalid_citation"
            if any(
                "citation_invalid" in e["msg"] or "handles" in e["loc"]
                for e in error.errors()
            )
            else "invalid_output"
        )
        return TutorFailure(code=code)
    if (
        response.request_id != envelope.request_id
        or response.operation_id != envelope.operation_id
        or response.provider != envelope.provider
        or response.model_version != envelope.model_version
    ):
        return TutorFailure(code="invalid_output")
    if any(
        handle not in {h for h, _ in envelope.passages} for handle in response.handles
    ):
        return TutorFailure(code="invalid_citation", usage=response.usage)
    required = {
        TeachingIntent.HINT: "hint",
        TeachingIntent.PRACTICE: "practice",
        TeachingIntent.SOCRATIC: "question",
        TeachingIntent.ROADMAP: "recommendation",
        TeachingIntent.REVISION: "recommendation",
    }.get(envelope.intent, "explanation")
    if response.blocks[0].kind != required or any(
        b.kind == "hint" for b in response.blocks[1:]
    ):
        return TutorFailure(code="invalid_output", usage=response.usage)
    return response


class MentorEngine:
    """A bounded repository for trusted synthetic actors. No session or provider I/O under its lock."""

    def __init__(
        self,
        snapshot: Callable[[UUID], OwnerSnapshot],
        *,
        provider: TutorProvider | None = None,
        usage: UsagePort | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], UUID] = uuid4,
        wait: Callable[[Event, float], bool] = Event.wait,
    ) -> None:
        self._snapshot = snapshot
        self._provider = provider if provider is not None else FixtureProvider()
        self._usage = usage if usage is not None else MemoryUsage()
        self._clock = clock
        self._new_id = new_id
        self._wait = wait
        self._lock = RLock()
        self._threads: dict[UUID, _Thread] = {}
        self._creations: dict[tuple[UUID, UUID], UUID] = {}
        self._requests: dict[UUID, _Record] = {}
        self._ids: set[UUID] = set()
        self._keys = 0

    def _id(self) -> UUID:
        value = identifier(self._new_id())
        if value in self._ids:
            raise MentorError("identifier_conflict")
        return value

    def _owner(self, actor: ActorContext) -> OwnerSnapshot:
        require_student(actor)
        owner = self._snapshot(actor.user_id)
        if type(owner) is not OwnerSnapshot or owner.actor != actor:
            raise MentorError("access_denied")
        return owner

    def _thread(self, actor: ActorContext, conversation_id: UUID) -> _Thread:
        thread = self._threads.get(identifier(conversation_id))
        if (
            not thread
            or thread.conversation.user_id != actor.user_id
            or thread.conversation.state != "open"
        ):
            raise MentorError("unavailable")
        return thread

    def _owned(self, actor: ActorContext, request_id: UUID) -> tuple[_Thread, _Record]:
        record = self._requests.get(identifier(request_id))
        if not record or record.request.user_id != actor.user_id:
            raise MentorError("unavailable")
        return self._thread(actor, record.request.conversation_id), record

    def create(
        self, actor: ActorContext, creation_id: UUID, mode: Mode = "teacher"
    ) -> Conversation:
        with self._lock:
            self._owner(actor)
            key = (actor.user_id, identifier(creation_id))
            if key in self._creations:
                conversation = self._thread(actor, self._creations[key]).conversation
                if mode != conversation.mode:
                    raise MentorError("idempotency_conflict")
                return conversation
            if len(self._threads) >= MAX_CONVERSATIONS:
                raise MentorError("capacity_exceeded")
            conversation = Conversation(
                id=self._id(),
                user_id=actor.user_id,
                creation_id=creation_id,
                mode=mode,
                created_at=self._clock(),
            )
            self._ids.add(conversation.id)
            self._threads[conversation.id] = _Thread(conversation)
            self._creations[key] = conversation.id
            return conversation

    def conversation(self, actor: ActorContext, conversation_id: UUID) -> Conversation:
        with self._lock:
            self._owner(actor)
            return self._thread(actor, conversation_id).conversation

    def conversations(
        self, actor: ActorContext, *, after: UUID | None = None, limit: int = 20
    ) -> tuple[Conversation, ...]:
        with self._lock:
            self._owner(actor)
            _page_limit(limit)
            rows = sorted(
                (
                    t.conversation
                    for t in self._threads.values()
                    if t.conversation.user_id == actor.user_id
                    and t.conversation.state == "open"
                ),
                key=lambda c: (c.created_at, c.id),
                reverse=True,
            )
            if after is not None:
                cursor = self._thread(actor, after).conversation
                rows = [
                    c
                    for c in rows
                    if (c.created_at, c.id) < (cursor.created_at, cursor.id)
                ]
            return tuple(rows[:limit])

    def _capture(
        self,
        owner: OwnerSnapshot,
        thread: _Thread,
        turn: Turn,
        request_id: UUID,
        now: datetime,
    ) -> tuple[TutorContext, tuple[RetrievedPassage, ...]]:
        selected = tuple(
            m for m in thread.messages if m.id in turn.selection.history_ids
        )
        try:
            context = assemble_context(
                owner, thread.conversation, turn.selection, selected, now
            )
        except ValidationError:
            raise MentorError("resource_limit") from None
        # A selected pair can depend on earlier selected sources. Check each ancestor once.
        pending = [m.request_id for m in context.history if m.speaker == "assistant"]
        checked: set[UUID] = set()
        while pending:
            previous_id = pending.pop()
            if previous_id in checked:
                continue
            checked.add(previous_id)
            previous = self._requests[previous_id]
            self._check_rights(owner, previous)
            pending.extend(
                m.request_id
                for m in previous.context.history
                if m.speaker == "assistant"
            )
        passages = retrieve(
            turn.body,
            owner.lessons,
            request_id,
            skill_ids=turn.selection.skill_ids,
            lesson_version_id=turn.selection.lesson_version_id,
            graph_id=context.enrollment.graph_id if context.enrollment else None,
            source_required=turn.source_required,
        )
        return context, passages

    def _check_rights(self, owner: OwnerSnapshot, record: _Record) -> None:
        if record.request.auth_epoch != owner.actor.auth_epoch:
            raise MentorError("access_denied")
        if consent_bindings(owner, record.turn.selection) != record.context.bindings:
            raise MentorError("consent_changed")
        versions = {l.version_id: l for l in owner.lessons if l.eligible}
        for passage in record.passages:
            citation = passage.citation
            lesson = versions.get(citation.version_id)
            if (
                not lesson
                or lesson.review_revision != citation.review_revision
                or lesson.review_fingerprint != citation.review_fingerprint
                or lesson.license != citation.license
                or lesson.source_url != citation.source_url
                or not any(
                    s.section == citation.section and s.text == passage.excerpt
                    for s in lesson.sections
                )
            ):
                raise MentorError("source_unavailable")

    def _fresh(
        self, owner: OwnerSnapshot, thread: _Thread, record: _Record, now: datetime
    ) -> None:
        self._check_rights(owner, record)
        try:
            context, passages = self._capture(
                owner, thread, record.turn, record.request.id, now
            )
        except MentorError as error:
            if error.code == "context_unavailable":
                raise MentorError("context_stale") from None
            raise
        if context != record.context or passages != record.passages:
            raise MentorError("context_stale")

    def _deliver(
        self, owner: OwnerSnapshot, thread: _Thread, record: _Record
    ) -> MentorRequest:
        if record.request.state == "succeeded":
            self._fresh(owner, thread, record, utc(self._clock()))
        else:
            self._check_rights(owner, record)
        return record.request

    def status(self, actor: ActorContext, request_id: UUID) -> MentorRequest:
        with self._lock:
            owner = self._owner(actor)
            thread, record = self._owned(actor, request_id)
            return self._deliver(owner, thread, record)

    def history(
        self,
        actor: ActorContext,
        conversation_id: UUID,
        *,
        after: UUID | None = None,
        limit: int = 20,
    ) -> tuple[Message, ...]:
        with self._lock:
            owner = self._owner(actor)
            thread = self._thread(actor, conversation_id)
            _page_limit(limit)
            start = 0
            if after is not None:
                start = next(
                    (
                        i + 1
                        for i, m in enumerate(thread.messages)
                        if m.id == identifier(after)
                    ),
                    0,
                )
                if not start:
                    raise MentorError("unavailable")
            page = tuple(thread.messages[start : start + limit])
            for request_id in dict.fromkeys(m.request_id for m in page):
                self._deliver(owner, thread, self._requests[request_id])
            return page

    def usage(self, actor: ActorContext, request_id: UUID) -> tuple[UsageRecord, ...]:
        with self._lock:
            self._owner(actor)
            _, record = self._owned(actor, request_id)
            return tuple(
                self._usage.get(attempt.operation_id)
                for attempt in record.request.attempts
            )

    def _hint_step(self, thread: _Thread, turn: Turn) -> int | None:
        if turn.intent != TeachingIntent.HINT:
            return None
        if turn.body != EXERCISE:
            raise MentorError("unsupported")
        steps = [
            r.request.hint_step or 0
            for r in (self._requests[rid] for rid in thread.clients.values())
            if r.request.hint_topic_id == turn.hint_topic_id
            and r.request.state == "succeeded"
        ]
        step = max(steps, default=0) + 1
        if step > 3:
            raise MentorError("hints_exhausted")
        return step

    def _bind_key(self, thread: _Thread, key: str, request_id: UUID) -> None:
        if key not in thread.keys:
            if self._keys >= MAX_KEYS:
                raise MentorError("capacity_exceeded")
            self._keys += 1
            thread.keys[key] = request_id

    def submit(
        self, actor: ActorContext, conversation_id: UUID, turn: Turn
    ) -> MentorRequest:
        turn = Turn.model_validate(turn)
        digest = fingerprint(turn.model_dump(mode="json", exclude={"key"}))
        with self._lock:
            owner = self._owner(actor)
            thread = self._thread(actor, conversation_id)
            conversation = thread.conversation
            prior = thread.clients.get(turn.client_message_id)
            existing = thread.keys.get(turn.key)
            if prior or existing:
                if (
                    not prior
                    or (existing and existing != prior)
                    or self._requests[prior].request.request_fingerprint != digest
                ):
                    raise MentorError("idempotency_conflict")
                result = self._deliver(owner, thread, self._requests[prior])
                self._bind_key(thread, turn.key, prior)
                return result
            if thread.live:
                raise MentorError("conversation_busy")
            if turn.expected_revision != conversation.revision:
                raise MentorError("stale_revision")
            if (
                sum(
                    t.live is not None and t.conversation.user_id == actor.user_id
                    for t in self._threads.values()
                )
                >= 2
            ):
                raise MentorError("student_busy")
            if len(self._requests) >= MAX_REQUESTS or self._keys >= MAX_KEYS:
                raise MentorError("capacity_exceeded")
            if (
                conversation.mode == "code_review"
                and turn.intent != TeachingIntent.CODE_EXPLANATION
            ):
                raise MentorError("mode_invalid")
            step = self._hint_step(thread, turn)
            retry = None
            if turn.retry_of_id:
                prior_thread, retry = self._owned(actor, turn.retry_of_id)
                if (
                    prior_thread is not thread
                    or retry.retry_id
                    or not retry.request.failure
                    or not retry.request.failure.retryable
                    or retry.turn.body != turn.body
                    or retry.turn.intent != turn.intent
                    or retry.turn.hint_topic_id != turn.hint_topic_id
                    or retry.request.hint_step != step
                ):
                    raise MentorError("retry_invalid")
            now = utc(self._clock())
            request_id = self._id()
            context, passages = self._capture(owner, thread, turn, request_id, now)
            request = MentorRequest(
                id=request_id,
                user_id=actor.user_id,
                conversation_id=conversation.id,
                turn_no=conversation.revision + 1,
                client_message_id=turn.client_message_id,
                intent=turn.intent,
                level=turn.level,
                hint_topic_id=turn.hint_topic_id,
                hint_step=step,
                retry_of_id=turn.retry_of_id,
                auth_epoch=actor.auth_epoch,
                request_fingerprint=digest,
                context_fingerprint=fingerprint(
                    {
                        "context": context.model_dump(mode="json"),
                        "passages": [p.model_dump(mode="json") for p in passages],
                    }
                ),
                provider="synthetic",
                model_version="fixture-v1",
                template_version="tutor-v1",
                created_at=now,
                deadline_at=now + DEADLINE,
            )
            record = _Record(request, turn, context, passages, self._id())
            self._envelope(record, conversation, record.first_operation_id)
            message = Message(
                id=self._id(),
                conversation_id=conversation.id,
                user_id=actor.user_id,
                request_id=request_id,
                turn_no=request.turn_no,
                position=0,
                speaker="user",
                body=turn.body,
                client_message_id=turn.client_message_id,
                created_at=now,
            )
            identities = {message.id, request_id, record.first_operation_id}
            if len(identities) != 3:
                raise MentorError("identifier_conflict")
            self._ids.update(identities)
            self._bind_key(thread, turn.key, request_id)
            self._requests[request_id] = record
            thread.clients[turn.client_message_id] = request_id
            thread.conversation = conversation.model_copy(
                update={"revision": request.turn_no}
            )
            thread.messages.append(message)
            thread.live = request_id
            if retry:
                retry.retry_id = request_id
            return request

    def _envelope(
        self, record: _Record, conversation: Conversation, operation_id: UUID
    ) -> TutorRequest:
        request = record.request
        try:
            return TutorRequest(
                request_id=request.id,
                operation_id=operation_id,
                attempt=len(request.attempts) + 1,
                provider=request.provider,
                model_version=request.model_version,
                template_version=request.template_version,
                mode=conversation.mode,
                intent=request.intent,
                level=request.level,
                question=record.turn.body,
                context=record.context.provider_view(),
                passages=tuple((p.handle, p.excerpt) for p in record.passages),
                hint_step=request.hint_step,
                deadline_at=request.deadline_at,
            )
        except ValidationError:
            raise MentorError("resource_limit") from None

    def _finish(
        self,
        thread: _Thread,
        record: _Record,
        now: datetime,
        result: TutorResponse | TutorFailure | None,
        *,
        retry: bool = False,
    ) -> MentorRequest:
        current = record.request
        failure = result if isinstance(result, TutorFailure) else None
        assistant = None
        state: Literal["succeeded", "accepted", "cancelled", "failed"]
        if isinstance(result, TutorResponse):
            notes = {p.handle: p.citation for p in record.passages}
            citations = tuple(notes[h] for h in result.handles)
            try:
                assistant = Message(
                    id=self._id(),
                    conversation_id=current.conversation_id,
                    user_id=current.user_id,
                    request_id=current.id,
                    turn_no=current.turn_no,
                    position=1,
                    speaker="assistant",
                    body=result.render(),
                    citations=citations,
                    created_at=now,
                )
            except ValidationError:
                failure = TutorFailure(code="resource_limit", usage=result.usage)
            state = "succeeded" if assistant else "failed"
        elif retry:
            state = "accepted"
        else:
            state = "failed" if failure else "cancelled"
        attempts = current.attempts
        if current.state == "generating":
            outcome = "succeeded"
            usage = result.usage if result else TutorUsage()
            if state == "cancelled":
                outcome = "cancelled"
            elif failure:
                outcome = {
                    "deadline_exceeded": "timeout",
                    "dispatch_unknown": "unknown",
                    "invalid_output": "invalid",
                    "invalid_citation": "invalid",
                }.get(failure.code, "transient" if failure.retryable else "permanent")
            attempt = GenerationAttempt.model_validate(
                attempts[-1].model_copy(
                    update={
                        "outcome": outcome,
                        "ended_at": now,
                        "usage": usage,
                    }
                )
            )
            attempts = (*attempts[:-1], attempt)
        final = MentorRequest.model_validate(
            current.model_copy(
                update={
                    "state": state,
                    "revision": current.revision + 1,
                    "attempts": attempts,
                    "finished_at": None if retry else now,
                    "failure": None if retry else failure,
                    "assistant_id": assistant.id if assistant else None,
                }
            )
        )
        if current.state == "generating":
            ledger_result: Result = "failed"
            if assistant:
                ledger_result = "succeeded"
            elif not result:
                ledger_result = "cancelled"
            elif attempts[-1].outcome == "unknown":
                ledger_result = "unknown"
            self._usage.acknowledge(
                attempts[-1].operation_id, ledger_result, attempts[-1].usage
            )
        record.request = final
        if not retry:
            record.stop.set()
            thread.live = None
        if assistant:
            self._ids.add(assistant.id)
            thread.messages.append(assistant)
        return final

    def _guard(
        self, actor: ActorContext, thread: _Thread, record: _Record, now: datetime
    ) -> TutorFailure | None:
        if now >= record.request.deadline_at:
            return TutorFailure(
                code="deadline_exceeded", retryable=record.request.state == "accepted"
            )
        try:
            self._fresh(self._owner(actor), thread, record, now)
        except MentorError as error:
            if error.code == "consent_changed":
                return TutorFailure(code="consent_changed")
            if error.code == "source_unavailable":
                return TutorFailure(code="source_unavailable")
            return TutorFailure(code="context_stale")
        except ValidationError:
            return TutorFailure(code="resource_limit")
        if utc(self._clock()) >= record.request.deadline_at:
            return TutorFailure(
                code="deadline_exceeded", retryable=record.request.state == "accepted"
            )
        return None

    def _claim(self, thread: _Thread, record: _Record, now: datetime) -> TutorRequest:
        request = record.request
        operation_id = self._id() if request.attempts else record.first_operation_id
        envelope = self._envelope(record, thread.conversation, operation_id)
        attempt = GenerationAttempt(
            number=envelope.attempt,
            operation_id=envelope.operation_id,
            started_at=now,
            claim_revision=request.revision + 1,
        )
        claimed = MentorRequest.model_validate(
            request.model_copy(
                update={
                    "state": "generating",
                    "revision": attempt.claim_revision,
                    "attempts": (*request.attempts, attempt),
                }
            )
        )
        self._usage.claim(attempt.operation_id)
        self._ids.add(attempt.operation_id)
        record.request = claimed
        return envelope

    def _exchange(
        self, envelope: TutorRequest, stop: Event
    ) -> TutorResponse | TutorFailure:
        signal = Cancellation(
            lambda: stop.is_set() or utc(self._clock()) >= envelope.deadline_at
        )
        if signal.is_cancelled():
            return TutorFailure(code="deadline_exceeded")
        try:
            result = self._provider.generate(envelope, signal)
        except (OSError, RuntimeError, ValueError, TypeError):
            # The provider might have received the call. Never replay a possibly executed attempt.
            return TutorFailure(code="dispatch_unknown")
        return _validate_result(envelope, result)

    def generate(
        self, actor: ActorContext, request_id: UUID, *, expected_revision: int = 1
    ) -> MentorRequest:
        _revision(expected_revision)
        with self._lock:
            require_student(actor)
            thread, record = self._owned(actor, request_id)
            current = record.request
            if current.state != "accepted" or current.attempts:
                return self._deliver(self._owner(actor), thread, record)
            if current.revision != expected_revision:
                raise MentorError("stale_revision")
            now = utc(self._clock())
            denied = self._guard(actor, thread, record, now)
            if denied:
                return self._finish(thread, record, now, denied)
            envelope = self._claim(thread, record, now)
        while True:
            result = self._exchange(envelope, record.stop)
            with self._lock:
                current = record.request
                if (
                    current.state != "generating"
                    or current.attempts[-1].operation_id != envelope.operation_id
                ):
                    # A cancellation/closure won. Only late usage facts can be reconciled.
                    self._usage.acknowledge(
                        envelope.operation_id, "cancelled", result.usage
                    )
                    return current
                now = utc(self._clock())
                denied = self._guard(actor, thread, record, now)
                if denied:
                    result = denied.model_copy(update={"usage": result.usage})
                if (
                    isinstance(result, TutorResponse)
                    and record.turn.source_required
                    and not result.handles
                ):
                    result = TutorFailure(code="invalid_citation", usage=result.usage)
                retry = (
                    isinstance(result, TutorFailure)
                    and result.code == "provider_unavailable"
                    and result.retryable
                    and envelope.attempt < MAX_ATTEMPTS
                    and now + timedelta(seconds=BACKOFF[envelope.attempt - 1])
                    < current.deadline_at
                )
                finished = self._finish(thread, record, now, result, retry=retry)
                if not retry:
                    return finished
            self._wait(record.stop, BACKOFF[envelope.attempt - 1])
            with self._lock:
                if record.request.state != "accepted":
                    return record.request
                now = utc(self._clock())
                denied = self._guard(actor, thread, record, now)
                if denied:
                    return self._finish(thread, record, now, denied)
                envelope = self._claim(thread, record, now)

    def cancel(
        self, actor: ActorContext, request_id: UUID, *, expected_revision: int
    ) -> MentorRequest:
        _revision(expected_revision)
        with self._lock:
            owner = self._owner(actor)
            thread, record = self._owned(actor, request_id)
            if record.request.state not in ("accepted", "generating"):
                return self._deliver(owner, thread, record)
            if record.request.revision != expected_revision:
                raise MentorError("stale_revision")
            return self._finish(thread, record, utc(self._clock()), None)

    def close(
        self, actor: ActorContext, conversation_id: UUID, *, expected_revision: int
    ) -> Conversation:
        _revision(expected_revision)
        with self._lock:
            self._owner(actor)
            thread = self._thread(actor, conversation_id)
            if thread.conversation.revision != expected_revision:
                raise MentorError("stale_revision")
            now = utc(self._clock())
            if thread.live:
                self._finish(thread, self._requests[thread.live], now, None)
            closed = Conversation.model_validate(
                thread.conversation.model_copy(
                    update={
                        "state": "closed",
                        "revision": expected_revision + 1,
                        "closed_at": now,
                    }
                )
            )
            thread.conversation = closed
            return closed
