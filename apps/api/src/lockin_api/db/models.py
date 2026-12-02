"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.catalog.models import GraphVersion, Skill, SkillEdge

__all__ = ["GraphVersion", "Skill", "SkillEdge"]
