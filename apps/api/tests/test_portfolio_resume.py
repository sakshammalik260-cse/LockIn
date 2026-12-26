"""FR-23/FR-27: pure unit tests for portfolio provenance, tokens and resume builder."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from lockin_api.career import resume_builder
from lockin_api.career import resume_contracts as rc
from lockin_api.projects import portfolio_contracts as pc

ROOT = Path(__file__).resolve().parents[3]


def _uid(n: int) -> UUID:
    return UUID(int=n)


def _base_inputs(**overrides) -> resume_builder.ResumeGenerationInputs:
    data: dict[str, object] = {
        "display_name": "Synthetic Student",
        "education_year": 1,
        "contact_fields": {},
        "career_enrollment_id": None,
        "role_version_id": None,
        "role_title": None,
        "graph_version_id": None,
        "model_id": None,
        "model_version": None,
        "mandatory_skill_ids": frozenset(),
        "optional_skill_ids": frozenset(),
        "education": (),
        "experience": (),
        "certifications": (),
        "awards": (),
        "achievements": (),
        "skills": (),
        "projects": (),
    }
    data.update(overrides)
    return resume_builder.ResumeGenerationInputs(**data)  # type: ignore[arg-type]


def test_server_derived_provenance_and_disjoint_sources() -> None:
    assert pc.derive_provenance(
        has_evidence=True,
        project_artifact_review_state=None,
        has_project_enrollment=False,
    ) == ("assessed", "accepted_quiz_evidence")
    assert pc.derive_provenance(
        has_evidence=False,
        project_artifact_review_state="approved",
        has_project_enrollment=True,
    ) == ("reviewed", "synthetic_rubric_approved")
    assert pc.derive_provenance(
        has_evidence=False,
        project_artifact_review_state="pending",
        has_project_enrollment=True,
    ) == ("self_reported", "synthetic_rubric_pending_or_rejected")
    assert pc.derive_provenance(
        has_evidence=False,
        project_artifact_review_state="rejected",
        has_project_enrollment=True,
    ) == ("self_reported", "synthetic_rubric_pending_or_rejected")
    assert pc.derive_provenance(
        has_evidence=False,
        project_artifact_review_state=None,
        has_project_enrollment=True,
    ) == ("self_reported", "project_enrollment_unverified")
    assert pc.derive_provenance(
        has_evidence=False,
        project_artifact_review_state=None,
        has_project_enrollment=False,
    ) == ("self_reported", "self_reported_only")
    with pytest.raises(pc.PortfolioError, match="source_disjoint_violation"):
        pc.derive_provenance(
            has_evidence=True,
            project_artifact_review_state="approved",
            has_project_enrollment=True,
        )


def test_share_token_hash_is_sha256_and_never_plaintext() -> None:
    raw, digest = pc.generate_share_token()
    assert raw != digest
    assert len(digest) == 64
    assert digest == pc.hash_share_token(raw)
    raw2, digest2 = pc.generate_share_token()
    assert raw != raw2 and digest != digest2
    with pytest.raises(pc.PortfolioError, match="share_token_invalid"):
        pc.hash_share_token("short")


def test_resume_body_exact_128kib_boundary_and_multibyte_unicode() -> None:
    base, _, base_len = resume_builder.build_resume_body(_base_inputs())
    assert base_len < rc.MAX_RESUME_BYTES
    assert base["schema_version"] == 1
    assert base["template_id"] == "structured-factual-v1"
    assert base["algorithm_version"] == "resume-generate-factual-v1"

    # Reject unknown fields (extra="forbid").
    bad = dict(base)
    bad["ats_score"] = 99
    with pytest.raises(rc.ResumeError, match="resume_body_invalid"):
        rc.validate_and_fingerprint_body(bad)

    # Exact 131072 UTF-8 byte boundary using multibyte Unicode characters ('é' = 2 bytes).
    entry_base = rc.AwardEntry(title="t", issuer="i", summary="x")
    with_one = dict(base)
    with_one["awards"] = [entry_base.model_dump(mode="json")]
    _, _, one_len = rc.validate_and_fingerprint_body(with_one)
    # Replace 'x' (1 byte) with multibyte string to hit exact 131072 bytes.
    delta = rc.MAX_RESUME_BYTES - (one_len - 1)
    assert delta > 0
    # Use 3-byte '₹' characters + ASCII remainder to verify UTF-8 byte accounting.
    filler = ("₹" * (delta // 3)) + ("a" * (delta % 3))
    assert len(filler.encode("utf-8")) == delta
    exact_body = dict(base)
    exact_body["awards"] = [
        rc.AwardEntry(title="t", issuer="i", summary=filler).model_dump(mode="json")
    ]
    _, fp_exact, exact_len = rc.validate_and_fingerprint_body(exact_body)
    assert exact_len == rc.MAX_RESUME_BYTES
    assert len(fp_exact) == 64

    over_body = dict(base)
    over_body["awards"] = [
        rc.AwardEntry(title="t", issuer="i", summary=filler + "a").model_dump(
            mode="json"
        )
    ]
    with pytest.raises(rc.ResumeError, match="resume_body_limit"):
        rc.validate_and_fingerprint_body(over_body)


def test_deterministic_career_tailoring_skills_and_projects() -> None:
    s_mand_met = resume_builder.SkillFactInput(
        _uid(10), "Python", True, Decimal(2), "observed_meets_target", 3, (_uid(100),)
    )
    s_mand_below = resume_builder.SkillFactInput(
        _uid(9), "SQL", True, Decimal(5), "observed_below_target", 1, (_uid(101),)
    )
    s_mand_proj = resume_builder.SkillFactInput(
        _uid(8), "Git", True, Decimal(10), "project_associated_only", 0, (_uid(102),)
    )
    s_opt_learn = resume_builder.SkillFactInput(
        _uid(7),
        "Docker",
        False,
        Decimal(3),
        "learning_resource_only",
        0,
        (_uid(103),),
    )
    s_non_role = resume_builder.SkillFactInput(
        _uid(6), "Scala", None, Decimal(0), "observed_meets_target", 2, (_uid(104),)
    )
    p_cancelled = resume_builder.ProjectFactInput(
        _uid(20),
        None,
        _uid(200),
        "Old",
        "cancelled",
        1,
        0,
        0,
        0,
        1,
        "no_reviewed_artifacts",
        (_uid(10),),
        None,
        None,
        None,
    )
    p_done = resume_builder.ProjectFactInput(
        _uid(21),
        _uid(300),
        _uid(201),
        "Done",
        "completed",
        1,
        1,
        0,
        0,
        0,
        "synthetic_rubric_approved",
        (_uid(10), _uid(9)),
        "Summary",
        "https://example.test/p",
        "projects/u/e/m/a.txt",
    )
    p_tie_low = resume_builder.ProjectFactInput(
        _uid(5),
        None,
        _uid(202),
        "Tie",
        "completed",
        1,
        1,
        0,
        0,
        0,
        "synthetic_rubric_approved",
        (_uid(10), _uid(9)),
        None,
        None,
        None,
    )

    body, _, _ = resume_builder.build_resume_body(
        _base_inputs(
            mandatory_skill_ids=frozenset({_uid(10), _uid(9), _uid(8)}),
            optional_skill_ids=frozenset({_uid(7)}),
            skills=(s_non_role, s_opt_learn, s_mand_proj, s_mand_below, s_mand_met),
            projects=(p_cancelled, p_done, p_tie_low),
        )
    )
    skills = body["skills"]
    assert isinstance(skills, list)
    assert [s["skill_id"] for s in skills] == [
        str(_uid(10)),
        str(_uid(9)),
        str(_uid(8)),
        str(_uid(7)),
        str(_uid(6)),
    ]
    projects = body["projects"]
    assert isinstance(projects, list)
    assert [p["enrollment_id"] for p in projects] == [
        str(_uid(5)),
        str(_uid(21)),
        str(_uid(20)),
    ]
    assert projects[1]["external_url_status"] == "unverified_external_reference"
    assert projects[1]["object_key_status"] == "placeholder_metadata_only"
    assert "pdf_export" in body["unavailable_capabilities"]  # type: ignore[operator]
    assert "proficiency_labels" in body["unavailable_capabilities"]  # type: ignore[operator]


def test_export_json_marks_pdf_unavailable_and_pure_modules_isolated() -> None:
    now = datetime.now(UTC)
    body, fp, _ = resume_builder.build_resume_body(_base_inputs())
    rec = rc.ResumeDraftRecord(
        id=uuid4(),
        user_id=uuid4(),
        lineage_id=uuid4(),
        version=1,
        state="finalized",
        title="First-Year Resume",
        role_version_id=None,
        graph_version_id=None,
        model_id=None,
        template_id=rc.TEMPLATE_ID,
        algorithm_version=rc.ALGORITHM_VERSION,
        body=body,
        body_fingerprint=fp,
        revision=2,
        command_id=uuid4(),
        command_fingerprint="a" * 64,
        created_at=now,
        updated_at=now,
        finalized_at=now,
    )
    exported = resume_builder.export_json(rec)
    assert exported.export_format == "resume-export-json-v1"
    assert exported.actual_pdf_available is False
    assert exported.body_fingerprint == fp

    pure_files = (
        ROOT / "apps/api/src/lockin_api/projects/portfolio_contracts.py",
        ROOT / "apps/api/src/lockin_api/career/resume_contracts.py",
        ROOT / "apps/api/src/lockin_api/career/resume_builder.py",
    )
    for path in pure_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(
                    (
                        "sqlalchemy",
                        "httpx",
                        "subprocess",
                        "lockin_api.db",
                        "weasyprint",
                        "reportlab",
                    )
                ), f"{path.name}: {node.module}"
                if node.module.startswith("lockin_api."):
                    assert node.module == "lockin_api.career.resume_contracts", (
                        f"{path.name}: {node.module}"
                    )


def test_resume_section_limits_max_and_plus_one() -> None:
    from pydantic import ValidationError

    edu = rc.EducationEntry(institution="Uni", degree="BS", start_year=2022)
    exp = rc.ExperienceEntry(
        organization="Org", role_title="Intern", start_date="2024-01", summary="Work."
    )
    cert = rc.CertificationEntry(name="Cert", issuer="Issuer")
    award = rc.AwardEntry(title="Award", issuer="Issuer")
    ach_in = resume_builder.AchievementFactInput(
        title="Ach",
        description="Desc.",
        portfolio_artifact_id=None,
        provenance="self_reported",
    )
    ach_entry = rc.AchievementEntry(
        title="Ach", description="Desc.", provenance="self_reported"
    )
    proj_in = lambda i: resume_builder.ProjectFactInput(
        enrollment_id=_uid(1000 + i),
        portfolio_artifact_id=None,
        content_version_id=_uid(2000 + i),
        title=f"Proj {i}",
        project_state="active",
        total_milestones=1,
        approved_milestones=0,
        pending_milestones=0,
        rejected_milestones=0,
        not_submitted_milestones=1,
        rubric_review_basis="no_reviewed_artifacts",
        associated_skill_ids=(),
        student_summary=None,
        external_url=None,
        object_key=None,
    )
    skill_in = lambda i: resume_builder.SkillFactInput(
        skill_id=_uid(3000 + i),
        skill_name=f"S{i}",
        is_required=None,
        role_weight=Decimal(0),
        evidence_status="project_associated_only",
        independent_evidence_count=0,
        source_ids=(),
    )

    # Empty sections pass.
    empty_body, _, empty_len = resume_builder.build_resume_body(_base_inputs())
    assert empty_len < rc.MAX_RESUME_BYTES
    assert empty_body["education"] == [] and empty_body["projects"] == []

    # Contact values 199 & 200 Unicode chars (multibyte '₹' and '😀') pass; 201 fails.
    contacts_199 = {f"k{i}": "₹" * 199 for i in range(16)}
    contacts_200 = {f"k{i}": ("😀" if i == 0 else "₹") * 200 for i in range(16)}
    ok_199, _, _ = resume_builder.build_resume_body(
        _base_inputs(contact_fields=contacts_199)
    )
    ok_200, fp_200, _ = resume_builder.build_resume_body(
        _base_inputs(contact_fields=contacts_200)
    )
    assert len(ok_199["header"]["contact_fields"]) == 16  # type: ignore[arg-type,index]
    assert len(ok_200["header"]["contact_fields"]) == 16  # type: ignore[arg-type,index]
    assert len(fp_200) == 64

    with pytest.raises(rc.ResumeError, match="contact_value_limit"):
        resume_builder.build_resume_body(_base_inputs(contact_fields={"k0": "₹" * 201}))
    bad_contact_body = dict(empty_body)
    raw_hdr = empty_body["header"]
    assert isinstance(raw_hdr, dict)
    bad_contact_body["header"] = {**raw_hdr, "contact_fields": {"k0": "a" * 201}}
    with pytest.raises(rc.ResumeError, match="contact_value_limit"):
        rc.validate_and_fingerprint_body(bad_contact_body)
    with pytest.raises(ValidationError):
        rc.StudentResumeSections(contact_fields={"k0": "a" * 201})

    # Max permitted sizes across every bounded section pass (combined under 128 KiB).
    max_body, max_fp, max_len = resume_builder.build_resume_body(
        _base_inputs(
            contact_fields={f"c{i}": "v" for i in range(16)},
            education=tuple(edu for _ in range(16)),
            experience=tuple(exp for _ in range(32)),
            certifications=tuple(cert for _ in range(32)),
            awards=tuple(award for _ in range(32)),
            achievements=tuple(ach_in for _ in range(64)),
            projects=tuple(proj_in(i) for i in range(64)),
            skills=tuple(skill_in(i) for i in range(256)),
        )
    )
    assert max_len <= rc.MAX_RESUME_BYTES
    assert len(max_body["education"]) == 16  # type: ignore[arg-type]
    assert len(max_body["experience"]) == 32  # type: ignore[arg-type]
    assert len(max_body["certifications"]) == 32  # type: ignore[arg-type]
    assert len(max_body["awards"]) == 32  # type: ignore[arg-type]
    assert len(max_body["achievements"]) == 64  # type: ignore[arg-type]
    assert len(max_body["projects"]) == 64  # type: ignore[arg-type]
    assert len(max_body["skills"]) == 256  # type: ignore[arg-type]

    now = datetime.now(UTC)
    exported = resume_builder.export_json(
        rc.ResumeDraftRecord(
            id=uuid4(),
            user_id=uuid4(),
            lineage_id=uuid4(),
            version=1,
            state="finalized",
            title="Max Resume",
            role_version_id=None,
            graph_version_id=None,
            model_id=None,
            template_id=rc.TEMPLATE_ID,
            algorithm_version=rc.ALGORITHM_VERSION,
            body=max_body,
            body_fingerprint=max_fp,
            revision=2,
            command_id=uuid4(),
            command_fingerprint="b" * 64,
            created_at=now,
            updated_at=now,
            finalized_at=now,
        )
    )
    assert (
        exported.actual_pdf_available is False and exported.body_fingerprint == max_fp
    )

    # Valid section counts with excessive canonical byte size fail with resume_body_limit.
    oversized_bytes_body = dict(max_body)
    oversized_bytes_body["awards"] = [
        rc.AwardEntry(title="t", issuer="i", summary="₹" * 45000).model_dump(
            mode="json"
        )
    ]
    with pytest.raises(rc.ResumeError, match="resume_body_limit"):
        rc.validate_and_fingerprint_body(oversized_bytes_body)

    # Max + 1 for every newly bounded section fails explicitly (no silent truncation).
    cases: list[tuple[str, dict[str, object], dict[str, object]]] = [
        (
            "resume_section_limit",
            {"education": tuple(edu for _ in range(17))},
            {"education": [edu.model_dump(mode="json") for _ in range(17)]},
        ),
        (
            "resume_section_limit",
            {"experience": tuple(exp for _ in range(33))},
            {"experience": [exp.model_dump(mode="json") for _ in range(33)]},
        ),
        (
            "resume_section_limit",
            {"certifications": tuple(cert for _ in range(33))},
            {"certifications": [cert.model_dump(mode="json") for _ in range(33)]},
        ),
        (
            "resume_section_limit",
            {"awards": tuple(award for _ in range(33))},
            {"awards": [award.model_dump(mode="json") for _ in range(33)]},
        ),
        (
            "resume_section_limit",
            {"achievements": tuple(ach_in for _ in range(65))},
            {"achievements": [ach_entry.model_dump(mode="json") for _ in range(65)]},
        ),
        (
            "resume_section_limit",
            {"contact_fields": {f"k{i}": "v" for i in range(17)}},
            {
                "header": {
                    **empty_body["header"],  # type: ignore[dict-item]
                    "contact_fields": {f"k{i}": "v" for i in range(17)},
                }
            },
        ),
        (
            "project_section_limit",
            {"projects": tuple(proj_in(i) for i in range(65))},
            {"projects": [max_body["projects"][0]] * 65},  # type: ignore[index]
        ),
        (
            "skill_section_limit",
            {"skills": tuple(skill_in(i) for i in range(257))},
            {"skills": [max_body["skills"][0]] * 257},  # type: ignore[index]
        ),
    ]
    for code, builder_kw, body_patch in cases:
        with pytest.raises(rc.ResumeError, match=code):
            resume_builder.build_resume_body(_base_inputs(**builder_kw))
        patched = dict(empty_body)
        patched.update(body_patch)
        with pytest.raises(rc.ResumeError, match=code):
            rc.validate_and_fingerprint_body(patched)

    with pytest.raises(ValidationError):
        rc.StudentResumeSections(education=tuple(edu for _ in range(17)))


def test_portfolio_resume_event_contracts_minimal() -> None:
    from pydantic import ValidationError

    from lockin_api.operations import contracts as ops_contracts

    expected = {
        "portfolio.artifact.created",
        "portfolio.artifact.updated",
        "portfolio.artifact.archived",
        "portfolio.share.created",
        "portfolio.share.revoked",
        "resume.draft.created",
        "resume.draft.updated",
        "resume.draft.finalized",
    }
    for name in expected:
        assert ops_contracts.EVENT_TYPES[(name, 1)] is ops_contracts.SyntheticEvent
        encoded = ops_contracts.payload(
            name,
            ops_contracts.SyntheticEvent(
                schema_version=1, operation_id=uuid4(), outcome="succeeded"
            ),
            event=True,
        )
        assert set(encoded) == {"schema_version", "operation_id", "outcome"}
    for forbidden in (
        "raw_token",
        "token_hash",
        "body",
        "display_name",
        "email",
        "external_url",
        "object_key",
        "description",
    ):
        with pytest.raises(ValidationError):
            ops_contracts.SyntheticEvent.model_validate(
                {
                    "schema_version": 1,
                    "operation_id": str(uuid4()),
                    "outcome": "succeeded",
                    forbidden: "leak",
                }
            )
