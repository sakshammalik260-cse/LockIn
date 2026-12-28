"""FR-20/23/27 NFR-01/03/04. Synthetic private snapshots and factual previews."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import github as gh
from lockin_api.application.workflows import github_portfolio as portfolio
from lockin_api.application.workflows import portfolio_resume as wf
from lockin_api.career import resume_contracts as rc
from lockin_api.integrations.contracts import Access, Activity, GithubError
from lockin_api.projects.portfolio_contracts import PortfolioError

from .test_assessment_integration import _student
from .test_career_readiness_integration import _evaluate
from .test_github import NOW, commit, repo
from .test_github_integration import (
    POLICY,
    call,
    cmd,
    connection,
    measure,
    rows,
    setup,
    sync,
    withdraw,
)
from .test_portfolio_resume_integration import _scope, db, world

pytestmark = pytest.mark.integration
__all__ = ["db", "world"]


def source(db, *, private=False):
    setup(db, private=private)
    subject = db[2].hex
    pr = Activity(
        provider_repo_id="repo",
        kind="pull_request",
        provider_activity_id="pr",
        occurred_at=NOW,
        submitter_account_id=subject,
        state="merged",
        merged_at=NOW,
    )
    sync(
        db,
        repositories=(
            repo(private=private).model_copy(update={"owner_account_id": subject}),
        ),
        activities=(commit(author=subject, committer=subject), pr),
    )
    (link,) = call(db, gh.list_repositories, catalogue=POLICY)
    activities = call(db, gh.list_contributions, catalogue=POLICY)
    proof = Access(
        provider_account_id=subject,
        provider_repo_id="repo",
        observed_at=NOW + timedelta(days=1),
        visibility="private" if private else "public",
        accessible=True,
    )
    return link.id, activities, proof


def create(db, link, proof, activity=None, *, command=None):
    command_id = command or uuid4()
    with _scope(db) as (_, scope):
        return portfolio.create_snapshot(
            scope,
            repository_link_id=link,
            activity_id=activity,
            access=proof,
            title="Selected work",
            description="Student description",
            command_id=command_id,
            key=command_id.hex,
            catalogue=POLICY,
        )


def preview(db, ids, proof):
    with _scope(db) as (_, scope):
        return portfolio.preview(
            scope, artifact_ids=ids, access=(proof,), catalogue=POLICY
        )


def test_github_portfolio_private_snapshot_and_preview(db) -> None:
    before = _evaluate(db, db[3])
    link, activities, proof = source(db, private=True)
    with _scope(db) as (_, scope):
        assert wf.list_portfolio_artifacts(scope) == ((), None)
    with measure(db, "snapshot"):
        artifact = create(db, link, proof)
    assert (
        artifact.github_linked
        and artifact.visibility == "private"
        and artifact.provenance == "external_metadata"
    )
    assert artifact.verification_basis == "synthetic_github_observation"
    assert create(db, link, proof, command=artifact.command_id).replayed
    ids = (artifact.id, *(create(db, link, proof, item.id).id for item in activities))
    with measure(db, "preview"):
        facts = preview(db, ids, proof)
    assert all(item.source == "synthetic_fixture_v1" and item.owned for item in facts)
    assert facts[0].languages == ("Python", "TypeScript")
    assert (
        sum(item.authored for item in facts)
        == sum(item.committed for item in facts)
        == 1
    )
    assert (
        sum(item.submitted for item in facts) == sum(item.merged for item in facts) == 1
    )
    assert any(
        "Submitted pull request was merged" in item.descriptions() for item in facts
    )
    after = _evaluate(db, db[3])
    assert after.assessment == before.assessment and after.mandatory == before.mandatory
    assert after.overall_readiness.value is None
    assert all(s.probability is None for s in after.skills)
    for table in ("evidence_events", "skill_estimates", "resume_drafts"):
        assert rows(db, f"SELECT count(*) FROM lockin.{table} WHERE user_id=:user") == [
            (0,)
        ]


def test_github_portfolio_immutable_stale_and_disconnect(db) -> None:
    link, _, proof = source(db)
    artifact = create(db, link, proof)
    original = rows(
        db,
        "SELECT github_snapshot FROM lockin.portfolio_artifacts WHERE id=:id",
        id=artifact.id,
    )
    with Session(db[0]) as s, s.begin():
        for statement in (
            "UPDATE lockin.portfolio_artifacts SET github_snapshot='{}', revision=2 WHERE id=:id",
            "UPDATE lockin.portfolio_artifacts SET visibility='shared',revision=2 WHERE id=:id",
            "UPDATE lockin.portfolio_artifacts SET github_snapshot=NULL,revision=2 WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), {"id": artifact.id})
    with _scope(db) as (_, scope):
        with pytest.raises(PortfolioError, match="artifact_not_share_eligible"):
            wf.create_share_link(
                scope,
                artifact_id=artifact.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
            )
        with pytest.raises(PortfolioError, match="artifact_not_share_eligible"):
            wf.update_portfolio_artifact(
                scope,
                artifact_id=artifact.id,
                expected_revision=1,
                visibility="shared",
                publication_intent="share_requested",
                key=uuid4().hex,
            )
    sync(db, offset=2, repositories=(repo("renamed"),))
    updated = proof.model_copy(update={"observed_at": NOW + timedelta(days=2)})
    with pytest.raises(PortfolioError, match="github_source_stale"):
        preview(db, (artifact.id,), updated)
    other = create(db, link, updated)
    assert preview(db, (other.id,), updated)[0].repository == "renamed"
    cmd(db, gh.disconnect, expected_revision=connection(db).revision)
    assert (
        rows(
            db,
            "SELECT github_snapshot FROM lockin.portfolio_artifacts WHERE id=:id",
            id=artifact.id,
        )
        == original
    )
    with pytest.raises(GithubError):
        preview(db, (other.id,), updated)
    with pytest.raises(GithubError):
        create(db, link, updated)


def test_github_portfolio_access_and_owner_isolation(db) -> None:
    link, _, proof = source(db)
    art = create(db, link, proof)
    with Session(db[0]) as s, s.begin():
        other = (*db[:2], _student(s), *db[3:])
    setup(other)
    with pytest.raises(GithubError):
        create(other, link, proof)
    with pytest.raises(PortfolioError):
        preview(other, (art.id,), proof)
    with pytest.raises(GithubError):
        preview(db, (art.id,), proof.model_copy(update={"accessible": False}))
    withdraw(db)
    with pytest.raises(GithubError):
        preview(db, (art.id,), proof)
    with pytest.raises(GithubError):
        create(db, link, proof)


def test_github_portfolio_concurrent_selection_and_frozen_resume(db) -> None:
    link, _, proof = source(db)
    barrier = Barrier(2)
    command = uuid4()

    def worker(_):
        barrier.wait(timeout=5)
        return create(db, link, proof, command=command)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(worker, range(2))
    assert first.id == second.id and first.replayed != second.replayed
    with _scope(db) as (_, scope):
        draft = wf.create_resume_draft(
            scope, title="Baseline", command_id=uuid4(), key=uuid4().hex
        )
        final = wf.finalize_resume_draft(
            scope, resume_id=draft.id, expected_revision=1, key=uuid4().hex
        )
        unavailable = final.body["unavailable_capabilities"]
        assert isinstance(unavailable, list) and "github_integration" in unavailable
        with pytest.raises(rc.ResumeError, match="portfolio_artifact_not_found"):
            wf.create_resume_draft(
                scope,
                title="Invalid",
                command_id=uuid4(),
                key=uuid4().hex,
                sections=rc.StudentResumeSections(
                    achievements=(
                        rc.AchievementEntry(
                            title="Selection",
                            description="Synthetic",
                            portfolio_artifact_id=str(first.id),
                        ),
                    )
                ),
            )
    assert preview(db, (first.id,), proof)
    with _scope(db) as (_, scope):
        assert (
            wf.get_resume(scope, resume_id=final.id).body_fingerprint
            == final.body_fingerprint
        )


def test_github_portfolio_preview_limit(db) -> None:
    link, _, proof = source(db)
    ids = tuple(create(db, link, proof).id for _ in range(64))
    with measure(db, "preview_64"):
        assert len(preview(db, ids, proof)) == 64
    with pytest.raises(PortfolioError, match="github_selection_invalid"):
        preview(db, ids + (uuid4(),), proof)
    with pytest.raises(PortfolioError, match="github_selection_invalid"):
        preview(db, ids[:1] * 2, proof)


def test_github_portfolio_source_change_race(db) -> None:
    link, _, proof = source(db)
    artifact = create(db, link, proof)
    barrier = Barrier(2)
    current = proof.model_copy(update={"observed_at": NOW + timedelta(days=2)})

    def read():
        barrier.wait(timeout=5)
        try:
            return preview(db, (artifact.id,), current)[0].repository
        except PortfolioError as exc:
            return exc.code

    def update():
        barrier.wait(timeout=5)
        return sync(db, offset=2, repositories=(repo("changed"),))

    with ThreadPoolExecutor(max_workers=2) as pool:
        preview_task = pool.submit(read)
        mutation = pool.submit(update)
        assert preview_task.result(timeout=10) in ("project", "github_source_stale")
        assert mutation.result(timeout=10).outcome == "succeeded"
    with pytest.raises(PortfolioError, match="github_source_stale"):
        preview(db, (artifact.id,), current)
    assert rows(
        db,
        "SELECT github_snapshot->'repository'->>'name' FROM lockin.portfolio_artifacts WHERE id=:id",
        id=artifact.id,
    ) == [("project",)]
