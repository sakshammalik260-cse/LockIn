"""Synthetic maximum workloads using normal catalog/grading/evidence guards."""

import json
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import insert, select, text

from lockin_api.catalog.content_payloads import validate_payload
from lockin_api.catalog.governance_contracts import AnswerSpec
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion, Skill
from lockin_api.intelligence.contracts import Provenance, SourceProof
from lockin_api.intelligence.models import EvidenceEvent
from lockin_api.learning import assessments
from lockin_api.learning.assessment_contracts import (
    GradingResultEnvelope,
    StoredQuestionOutcome,
    encode_grading_result,
    encode_submission,
)
from lockin_api.learning.models import Attempt, QuestionKey
from lockin_api.learning.scoring import (
    rule_from_answer_spec,
    score_assessment,
    validate_submission_against_spec,
)

from .content_fixtures import LICENSE, content_body
from .governance_fixtures import answer_spec
from .test_mastery_integration import _values


def _publish_quizzes(session, db, entries):
    """Publish one reviewed synthetic quiz per (skill, n) through the normal guards.

    Returns {version_id: (ContentVersion, QuestionKey)}, in insertion order.
    """
    role, author, reviewer = db[3], db[6], db[7]
    items, versions, maps, keys = [], [], [], []
    for skill, n in entries:
        item, version = uuid4(), uuid4()
        body = content_body("quiz", role.graph_id, skill)
        body["prompt"] = f"Synthetic arithmetic: compute {n} + 1."
        body["objectives"][0]["outcome"] = "Add one to an integer."
        body["examples"] = [
            {
                "input_text": str(n),
                "output_text": str(n + 1),
                "explanation": "Add exactly one.",
            }
        ]
        validate_payload("quiz", body)
        spec = answer_spec() | {
            "correct_answers": [str(n + 1)],
            "accepted_alternatives": [],
            "grading_mode": "exact",
        }
        AnswerSpec.model_validate_json(json.dumps(spec))
        items.append(
            {"id": item, "kind": "quiz", "slug": "revision-item-" + uuid4().hex}
        )
        versions.append(
            {
                "id": version,
                "item_id": item,
                "version": 1,
                "revision": 1,
                "state": "draft",
                "author_id": author,
                "body": body,
                "title": f"Synthetic addition {n}",
                "license": LICENSE,
            }
        )
        maps.append(
            {"content_version_id": version, "skill_id": skill, "weight": Decimal(1)}
        )
        keys.append({"version_id": version, "scoring_spec": spec})
    if not versions:
        return {}
    session.execute(insert(ContentItem), items)
    session.execute(insert(ContentVersion), versions)
    session.execute(insert(ContentSkill), maps)
    session.execute(insert(QuestionKey), keys)
    ids = [v["id"] for v in versions]
    session.execute(
        text(
            "UPDATE lockin.content_versions SET state='review',revision=revision+1,review_revision=revision+1,review_fingerprint=lockin.content_fingerprint(id) WHERE id=ANY(:ids)"
        ),
        {"ids": ids},
    )
    session.execute(
        text(
            "INSERT INTO lockin.content_reviews(version_id,reviewer_id,content_revision,fingerprint,decision,notes) SELECT id,:r,review_revision,review_fingerprint,'approve','Synthetic maximum workload' FROM lockin.content_versions WHERE id=ANY(:ids)"
        ),
        {"ids": ids, "r": reviewer},
    )
    for state in ("approved", "published"):
        session.execute(
            text(
                "UPDATE lockin.content_versions SET state=:s,revision=revision+1 WHERE id=ANY(:ids)"
            ),
            {"s": state, "ids": ids},
        )
    contexts = {
        v.id: (v, k)
        for v, k in session.execute(
            select(ContentVersion, QuestionKey)
            .join(QuestionKey, QuestionKey.version_id == ContentVersion.id)
            .where(ContentVersion.id.in_(ids))
        )
    }
    return {v["id"]: contexts[v["id"]] for v in versions}


def publish_fresh_quizzes(session, db, skills):
    """Unused published quizzes for existing skills: fresh eligible resources."""
    result = {}
    for offset in range(0, len(skills), 50):
        batch = skills[offset : offset + 50]
        result |= _publish_quizzes(
            session, db, [(s, 10_000 + offset + i) for i, s in enumerate(batch)]
        )
    return result


def accepted_distinct_skills(session, db, count=1001):
    """Batch transport only: every immutable grade is computed by the real scorer."""
    user = db[2]
    result = []
    for offset in range(0, count, 50):
        skills, entries = [], []
        for n in range(offset, min(count, offset + 50)):
            skill = uuid4()
            skills.append(
                {
                    "id": skill,
                    "slug": "revision-bound-" + uuid4().hex,
                    "title": f"Synthetic arithmetic {n}",
                }
            )
            entries.append((skill, n))
        session.execute(insert(Skill), skills)
        contexts = _publish_quizzes(session, db, entries)
        aids = [
            (uuid4(), vid, skill, n + 1)
            for (skill, n), vid in zip(entries, contexts, strict=True)
        ]
        attempts, grades = [], []
        for aid, vid, skill, expected in aids:
            version, key = contexts[vid]
            spec = AnswerSpec.model_validate_json(json.dumps(key.scoring_spec))
            submission = assessments.decode_submission(
                {
                    "schema_version": 1,
                    "answers": {
                        "main": {"answer_type": "numerical", "value": str(expected)}
                    },
                }
            )
            validate_submission_against_spec(spec, submission)
            summary = score_assessment(
                (rule_from_answer_spec(spec, submission.answers["main"]),), submission
            )
            envelope = GradingResultEnvelope(
                algorithm_version=summary.algorithm_version,
                question_outcomes=tuple(
                    StoredQuestionOutcome(
                        question_id=o.question_id,
                        answer_type=o.answer_type,
                        is_correct=o.is_correct,
                        unanswered=o.unanswered,
                        earned_points=str(o.earned_points),
                        max_points=str(o.max_points),
                    )
                    for o in summary.question_outcomes
                ),
                earned_points=str(summary.earned_points),
                max_points=str(summary.max_points),
                normalized_score=str(summary.normalized_score),
                unanswered_count=summary.unanswered_count,
                correct_count=summary.correct_count,
                question_count=summary.question_count,
                objective_codes=("explain",),
                skill_ids=(str(skill),),
                content_fingerprint=version.review_fingerprint,
                content_review_revision=version.review_revision,
            )
            attempts.append(
                {
                    "id": aid,
                    "user_id": user,
                    "version_id": vid,
                    "mode": "independent",
                    "independent": True,
                    "content_fingerprint": version.review_fingerprint,
                    "content_review_revision": version.review_revision,
                    "answer": encode_submission(submission),
                }
            )
            grades.append(
                {
                    "id": str(aid),
                    "earned_points": str(summary.earned_points),
                    "max_points": str(summary.max_points),
                    "score": str(summary.normalized_score),
                    "grading_result": encode_grading_result(envelope),
                }
            )
        session.execute(insert(Attempt), attempts)
        ids = [a[0] for a in aids]
        session.execute(
            text(
                "UPDATE lockin.attempts SET status='submitted',revision=revision+1 WHERE id=ANY(:ids) AND user_id=:u"
            ),
            {"ids": ids, "u": user},
        )
        session.execute(
            text(
                "UPDATE lockin.attempts a SET status='graded',revision=a.revision+1,earned_points=g.earned_points,max_points=g.max_points,score=g.score,scoring_algorithm_version='deterministic-v1',grading_result=g.grading_result FROM jsonb_to_recordset(CAST(:grades AS jsonb)) g(id uuid,earned_points numeric,max_points numeric,score numeric,grading_result jsonb) WHERE a.id=g.id AND a.user_id=:u"
            ),
            {"grades": json.dumps(grades), "u": user},
        )
        by_attempt = {a[0]: a for a in aids}
        evidence = []
        for row in session.scalars(
            select(Attempt)
            .where(Attempt.id.in_(ids))
            .execution_options(populate_existing=True)
        ):
            _, vid, skill, _ = by_attempt[row.id]
            grade = assessments._result_view(row, content_eligible=False)
            outcome = grade.question_outcomes[0]
            version, _ = contexts[vid]
            provenance = Provenance(
                grade.content_fingerprint,
                grade.content_review_revision,
                ("explain",),
                grade.scoring_algorithm_version,
                f"{grade.scoring_algorithm_version}:{grade.content_fingerprint}",
                f"{outcome.earned_points:.6f}",
                f"{outcome.max_points:.6f}",
                grade.mode,
                grade.hints_used,
            )
            proof = SourceProof(
                user,
                skill,
                row.id,
                vid,
                version.item_id,
                outcome.is_correct,
                grade.independent,
                grade.graded_at,
                provenance,
            )
            evidence.append(_values(proof))
        inserted = session.execute(
            insert(EvidenceEvent).returning(EvidenceEvent.id, EvidenceEvent.skill_id),
            evidence,
        ).all()
        result.extend(inserted)
    return result


def seed_schedules(session, user, events):
    """Populate valid initial transitions with all new revision guards enabled."""
    for offset in range(0, len(events), 100):
        ids = [row[0] for row in events[offset : offset + 100]]
        session.execute(
            text("""
INSERT INTO lockin.revision_states(user_id,skill_id,due_at,interval_days,last_event_id,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,revision,initialized_at,last_review_at,review_count,successful_reviews,unsuccessful_reviews)
SELECT user_id,skill_id,occurred_at+interval '24 hours',1,id,'revision-doubling-v1',1,lockin.revision_configuration(),
 encode(sha256(convert_to(lockin.mastery_canonical(lockin.revision_configuration()),'UTF8')),'hex'),1,occurred_at,NULL,0,0,0
FROM lockin.evidence_events WHERE user_id=:u AND id=ANY(:ids)
"""),
            {"u": user, "ids": ids},
        )
        session.execute(
            text("""
INSERT INTO lockin.revision_history(user_id,skill_id,revision,command_id,command_fingerprint,kind,evidence_event_id,correct,effective_at,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,previous_state,resulting_state)
SELECT s.user_id,s.skill_id,1,s.last_event_id,
 encode(sha256(convert_to(lockin.mastery_canonical(jsonb_build_object('namespace','revision.schedule.v1','user_id',s.user_id::text,'skill_id',s.skill_id::text,'command_id',s.last_event_id::text,
 'action','initialize','expected_revision',0,'evidence_id',s.last_event_id::text,'new_due_at',NULL,'configuration_fingerprint',s.configuration_fingerprint)),'UTF8')),'hex'),
 'initialize',s.last_event_id,NULL,s.initialized_at,s.algorithm_version,s.configuration_schema_version,s.configuration,s.configuration_fingerprint,NULL,lockin.revision_snapshot(s)
FROM lockin.revision_states s WHERE s.user_id=:u AND s.last_event_id=ANY(:ids)
"""),
            {"u": user, "ids": ids},
        )


def seed_reschedules(session, user, skill, until=999):
    """Serial real guarded transitions, no fabricated outcomes or skipped guards."""
    session.execute(text("SELECT lockin.revision_student(:u)"), {"u": user})
    session.execute(
        text(
            "SELECT set_config('lockin.fixture_user',:u,true),set_config('lockin.fixture_skill',:s,true),set_config('lockin.fixture_until',:n,true)"
        ),
        {"u": str(user), "s": str(skill), "n": str(until)},
    )
    session.execute(
        text("""
DO $$
DECLARE s lockin.revision_states; p jsonb; cmd uuid; fp text; due timestamptz;
BEGIN
 LOOP
  SELECT * INTO s FROM lockin.revision_states WHERE user_id=current_setting('lockin.fixture_user')::uuid AND skill_id=current_setting('lockin.fixture_skill')::uuid;
  EXIT WHEN s.revision>=current_setting('lockin.fixture_until')::bigint;
  p:=lockin.revision_snapshot(s); cmd:=gen_random_uuid(); due:=s.due_at+interval '1 second';
  UPDATE lockin.revision_states SET revision=revision+1,due_at=due WHERE user_id=s.user_id AND skill_id=s.skill_id RETURNING * INTO s;
  fp:=encode(sha256(convert_to(lockin.mastery_canonical(jsonb_build_object('namespace','revision.schedule.v1','user_id',s.user_id::text,'skill_id',s.skill_id::text,
   'command_id',cmd::text,'action','reschedule','expected_revision',s.revision-1,'evidence_id',NULL,'new_due_at',lockin.revision_stamp(due),'configuration_fingerprint',s.configuration_fingerprint)),'UTF8')),'hex');
  INSERT INTO lockin.revision_history(user_id,skill_id,revision,command_id,command_fingerprint,kind,evidence_event_id,correct,effective_at,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,previous_state,resulting_state)
  VALUES(s.user_id,s.skill_id,s.revision,cmd,fp,'reschedule',NULL,NULL,clock_timestamp(),s.algorithm_version,s.configuration_schema_version,s.configuration,s.configuration_fingerprint,p,lockin.revision_snapshot(s));
 END LOOP;
END $$;
""")
    )
