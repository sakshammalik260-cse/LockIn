"""FR-23. Read-only synthetic facts, separate from the frozen resume contract."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class GithubPreviewItem:
    artifact_id: UUID
    repository: str
    languages: tuple[str, ...]
    owned: bool
    activity_id: str | None
    authored: bool
    committed: bool
    submitted: bool
    merged: bool
    source: str = "synthetic_fixture_v1"

    def descriptions(self) -> tuple[str, ...]:
        facts = ["Selected repository: " + self.repository]
        if self.owned:
            facts.append("Repository owner")
        if self.languages:
            facts.append("Observed repository languages: " + ", ".join(self.languages))
        if self.authored:
            facts.append("Authored commit")
        if self.committed:
            facts.append("Committed change")
        if self.submitted:
            facts.append("Submitted pull request")
        if self.merged:
            facts.append("Submitted pull request was merged")
        return tuple(facts)
