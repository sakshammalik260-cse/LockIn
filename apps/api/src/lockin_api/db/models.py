"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.campus.models import Institution, Membership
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

__all__ = [
    "AppUser",
    "Asset",
    "AuthIdentity",
    "CareerRole",
    "Consent",
    "ContentItem",
    "ContentReview",
    "ContentSkill",
    "ContentVersion",
    "GraphVersion",
    "Institution",
    "JudgeCase",
    "Membership",
    "Profile",
    "QuestionKey",
    "RoleRequirement",
    "RoleVersion",
    "Skill",
    "SkillEdge",
    "UserRole",
]

from lockin_api.coding.models import JudgeCase
from lockin_api.learning.models import QuestionKey
