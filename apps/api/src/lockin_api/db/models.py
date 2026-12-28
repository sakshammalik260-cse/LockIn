"""Explicit, side-effect-free registration of implemented models only."""

from lockin_api.campus.models import (
    CurriculumSubject,
    Institution,
    Membership,
    SubjectSkill,
)
from lockin_api.career.models import CareerExploration, Enrollment, SwitchPreview
from lockin_api.career.resume_models import ResumeDraft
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
from lockin_api.integrations.models import (
    GithubActivity,
    GithubCommand,
    Integration,
    RepositoryLink,
)
from lockin_api.intelligence.models import EvidenceEvent, ModelVersion, SkillEstimate
from lockin_api.intelligence.revision_models import (
    RevisionHistory,
    RevisionState,
    WeeklyReport,
)
from lockin_api.operations.models import (
    AuditEvent,
    IdempotencyKey,
    Job,
    OutboxEvent,
    UsageEvent,
)
from lockin_api.planning.models import (
    Availability,
    Commitment,
    PlanTask,
    PlanVersion,
)

__all__ = [
    "AppUser",
    "Asset",
    "Attempt",
    "AuditEvent",
    "AuthIdentity",
    "Availability",
    "CareerExploration",
    "CareerRole",
    "CodeRun",
    "Commitment",
    "Consent",
    "ContentItem",
    "ContentReview",
    "ContentSkill",
    "ContentVersion",
    "CurriculumSubject",
    "Enrollment",
    "EvidenceEvent",
    "GithubActivity",
    "GithubCommand",
    "GraphVersion",
    "IdempotencyKey",
    "Institution",
    "Integration",
    "Job",
    "JudgeCase",
    "LessonProgress",
    "Membership",
    "ModelVersion",
    "OutboxEvent",
    "PlanTask",
    "PlanVersion",
    "PortfolioArtifact",
    "Profile",
    "ProjectArtifact",
    "ProjectEnrollment",
    "QuestionKey",
    "RepositoryLink",
    "ResumeDraft",
    "RevisionHistory",
    "RevisionState",
    "RoleRequirement",
    "RoleVersion",
    "ShareLink",
    "Skill",
    "SkillEdge",
    "SkillEstimate",
    "SubjectSkill",
    "SwitchPreview",
    "UsageEvent",
    "UserRole",
    "WeeklyReport",
]

from lockin_api.coding.models import CodeRun, JudgeCase
from lockin_api.learning.models import Attempt, LessonProgress, QuestionKey
from lockin_api.projects.models import ProjectArtifact, ProjectEnrollment
from lockin_api.projects.portfolio_models import PortfolioArtifact, ShareLink
