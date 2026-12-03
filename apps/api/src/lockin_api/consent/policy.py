"""FR-01/11/NFR-03/04: immutable synthetic authority; production stays disabled.

Catalogue instances are trusted test inputs, not production notices or a mechanism
for coordinating distributed policy activation. Use successor() for transitions
within a synthetic policy universe; independent catalogues are independent fixtures.
"""

import re
from dataclasses import dataclass

PURPOSES = frozenset(
    {
        "ai_personalization",
        "ai_learning_history",
        "github_integration",
        "voice_processing",
        "peer_discovery",
        "public_portfolio",
        "institution_analytics",
        "optional_communications",
    }
)
MAX_REVISION = 9223372036854775807


class ConsentError(ValueError):
    """Stable code only; never include private input or driver details."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def validate_purpose(purpose: str) -> None:
    if not isinstance(purpose, str) or purpose not in PURPOSES:
        raise ConsentError("purpose_invalid")


def validate_version(version: str) -> None:
    if not isinstance(version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version, flags=re.ASCII
    ):
        raise ConsentError("policy_version_invalid")


@dataclass(frozen=True)
class SyntheticPolicy:
    purpose: str
    version: str
    contents: str
    active: bool = False

    def __post_init__(self) -> None:
        validate_purpose(self.purpose)
        validate_version(self.version)
        if (
            not self.version.startswith("synthetic.")
            or not isinstance(self.contents, str)
            or not self.contents.strip()
            or type(self.active) is not bool
        ):
            raise ConsentError("synthetic_policy_invalid")


@dataclass(frozen=True)
class PolicyCatalogue:
    policies: tuple[SyntheticPolicy, ...] = ()

    def __post_init__(self) -> None:
        if type(self.policies) is not tuple:
            raise ConsentError("catalogue_invalid")
        keys: set[tuple[str, str]] = set()
        active: set[str] = set()
        for policy in self.policies:
            if not isinstance(policy, SyntheticPolicy):
                raise ConsentError("catalogue_invalid")
            key = (policy.purpose, policy.version)
            if key in keys or (policy.active and policy.purpose in active):
                raise ConsentError("catalogue_ambiguous")
            keys.add(key)
            if policy.active:
                active.add(policy.purpose)

    def active_version(self, purpose: str) -> str | None:
        validate_purpose(purpose)
        return next(
            (p.version for p in self.policies if p.purpose == purpose and p.active),
            None,
        )

    def known(self, purpose: str, version: str) -> bool:
        return any(p.purpose == purpose and p.version == version for p in self.policies)

    def successor(self, policies: tuple[SyntheticPolicy, ...]) -> "PolicyCatalogue":
        """Retain immutable historical notices; never reactivate a retired version."""
        result = PolicyCatalogue(policies)
        for old in self.policies:
            new = next(
                (
                    p
                    for p in result.policies
                    if (p.purpose, p.version) == (old.purpose, old.version)
                ),
                None,
            )
            if (
                new is None
                or new.contents != old.contents
                or (not old.active and new.active)
            ):
                raise ConsentError("policy_history_invalid")
        return result


DISABLED_CATALOGUE = PolicyCatalogue()
