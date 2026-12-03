"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.catalog.models import GraphVersion, Skill, SkillEdge
from lockin_api.consent.models import Consent
from lockin_api.identity.models import AppUser, AuthIdentity, Profile, UserRole

__all__ = [
    "AppUser",
    "AuthIdentity",
    "Consent",
    "GraphVersion",
    "Profile",
    "Skill",
    "SkillEdge",
    "UserRole",
]
