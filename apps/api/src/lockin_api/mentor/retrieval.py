"""FR-05/11, NFR-04/09. lesson-match-v1 ranks only synthetic public lesson projections."""

from __future__ import annotations

import hashlib
import unicodedata
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from lockin_api.catalog.content_payloads import validate_url
from lockin_api.mentor.contracts import (
    MAX_PASSAGES,
    Body,
    Citation,
    Contract,
    Digest,
    Id,
    MentorError,
    Name,
    RetrievedPassage,
    Revision,
    identifier,
    unique,
)


class SkillWeight(Contract):
    skill_id: Id
    weight: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=6)]


class LessonSection(Contract):
    kind: Literal["objective", "explanation", "worked_example"]
    section: Name
    text: Annotated[str, Field(min_length=1, max_length=50000)]

    @field_validator("text")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("text_invalid")
        value.encode()
        return value


class LessonProjection(Contract):
    """Eligibility is asserted by the fixture, never inferred from a text match."""

    version_id: Id
    graph_id: Id
    title: Body
    review_revision: Revision
    review_fingerprint: Digest
    material_fingerprint: Digest
    license: Name
    source_url: str | None = None
    state: Literal["published", "retired", "draft", "review", "approved"]
    graph_published: bool
    reviewer_eligible: bool
    references_eligible: bool
    license_allowed: bool
    current: bool
    skills: tuple[SkillWeight, ...] = Field(min_length=1, max_length=256)
    sections: tuple[LessonSection, ...] = Field(min_length=1, max_length=65)

    @field_validator("source_url")
    @classmethod
    def valid_link(cls, value: str | None) -> str | None:
        return validate_url(value)

    @model_validator(mode="after")
    def valid_lesson(self) -> Self:
        unique(tuple(s.skill_id for s in self.skills))
        unique(tuple(s.section for s in self.sections))
        if len(self.encoded()) > 256 * 1024:
            raise ValueError("lesson_limit")
        return self

    @property
    def eligible(self) -> bool:
        return (
            self.state == "published"
            and self.current
            and self.graph_published
            and self.reviewer_eligible
            and self.references_eligible
            and self.license_allowed
            and self.review_fingerprint == self.material_fingerprint
        )


def terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return set("".join(c if c.isalnum() else " " for c in normalized).split())


def retrieve(
    question: Body,
    candidates: tuple[LessonProjection, ...],
    request_id: UUID,
    *,
    skill_ids: tuple[UUID, ...] = (),
    lesson_version_id: UUID | None = None,
    graph_id: UUID | None = None,
    source_required: bool = False,
) -> tuple[RetrievedPassage, ...]:
    identifier(request_id)
    if (
        type(question) is not str
        or not question.strip()
        or len(question) > 8000
        or "\x00" in question
    ):
        raise MentorError("text_invalid")
    question.encode()
    if (
        type(source_required) is not bool
        or type(candidates) is not tuple
        or type(skill_ids) is not tuple
    ):
        raise MentorError("selection_invalid")
    if lesson_version_id is not None:
        identifier(lesson_version_id)
    if graph_id is not None:
        identifier(graph_id)
    for skill_id in skill_ids:
        identifier(skill_id)
    if len(candidates) > 128 or len(skill_ids) > 8:
        raise MentorError("resource_limit")
    unique(tuple(c.version_id for c in candidates))
    unique(skill_ids)
    query = terms(question)
    if len(query) > 32:
        raise MentorError("resource_limit")
    selected_skills = set(skill_ids)
    ranked = []
    for lesson in candidates:
        if not lesson.eligible or (graph_id and graph_id != lesson.graph_id):
            continue
        if lesson_version_id and lesson.version_id != lesson_version_id:
            continue
        matches = [
            entry.weight for entry in lesson.skills if entry.skill_id in selected_skills
        ]
        topics = terms(lesson.title)
        for section in lesson.sections:
            if section.kind == "objective":
                topics.update(terms(section.text))
        count = len(topics & query)
        if lesson_version_id or matches or count:
            # Fixed-point integers keep addition exact even under a caller's Decimal context.
            weight = sum(
                n * 1000000 // d for n, d in (w.as_integer_ratio() for w in matches)
            )
            ranked.append(((-len(matches), -count, -weight, lesson.version_id), lesson))

    results: list[RetrievedPassage] = []
    for _, lesson in sorted(ranked, key=lambda row: row[0]):
        for section in sorted(
            lesson.sections, key=lambda s: (-len(query & terms(s.text)), s.section)
        ):
            raw = section.text.encode()
            if len(raw) > 2048:
                continue
            citation = Citation(
                version_id=lesson.version_id,
                review_revision=lesson.review_revision,
                review_fingerprint=lesson.review_fingerprint,
                section=section.section,
                excerpt_digest=hashlib.sha256(raw).hexdigest(),
                license=lesson.license,
                source_url=lesson.source_url,
            )
            results.append(
                RetrievedPassage(
                    handle=f"s{len(results) + 1}-{request_id.hex}",
                    citation=citation,
                    excerpt=section.text,
                )
            )
            if len(results) == MAX_PASSAGES:
                return tuple(results)
    if not results and (source_required or lesson_version_id):
        raise MentorError("source_unavailable")
    return tuple(results)
