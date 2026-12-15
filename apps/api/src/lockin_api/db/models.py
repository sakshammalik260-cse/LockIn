"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.campus.models import Institution, Membership
from lockin_api.catalog.models import (
    CareerRole,
    ContentItem,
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
    "AuthIdentity",
    "CareerRole",
    "Consent",
    "ContentItem",
    "ContentSkill",
    "ContentVersion",
    "GraphVersion",
    "Institution",
    "Membership",
    "Profile",
    "RoleRequirement",
    "RoleVersion",
    "Skill",
    "SkillEdge",
    "UserRole",
]
