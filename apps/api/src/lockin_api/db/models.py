"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.campus.models import Institution, Membership
from lockin_api.career.models import CareerExploration, Enrollment
from lockin_api.catalog.models import (
    Asset,
    CareerRole,
    ContentItem,
    ContentReview,
    ContentSkill,
    ContentVersion,
    GraphVersion,
    RoleRequirement,
    RoleVersion,
    Skill,
    SkillEdge,
)
from lockin_api.consent.models import Consent
from lockin_api.identity.models import AppUser, AuthIdentity, Profile, UserRole
from lockin_api.operations.models import (
    AuditEvent,
    IdempotencyKey,
    Job,
    OutboxEvent,
    UsageEvent,
)

__all__ = [
    "AppUser",
    "Asset",
    "AuditEvent",
    "AuthIdentity",
    "CareerExploration",
    "CareerRole",
    "Consent",
    "ContentItem",
    "ContentReview",
    "ContentSkill",
    "ContentVersion",
    "Enrollment",
    "GraphVersion",
    "IdempotencyKey",
    "Institution",
    "Job",
    "JudgeCase",
    "LessonProgress",
    "Membership",
    "OutboxEvent",
    "Profile",
    "QuestionKey",
    "RoleRequirement",
    "RoleVersion",
    "Skill",
    "SkillEdge",
    "UsageEvent",
    "UserRole",
]

from lockin_api.coding.models import JudgeCase
from lockin_api.learning.models import LessonProgress, QuestionKey
