import asyncio
import json
import unittest
from types import SimpleNamespace

from app.core.config import Settings
from app.services.explanation_service import InsightGate, generate_insights
from app.services.grounding import http_sample, similarity


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.event = dict(detector="HTTP counter rule (not Isolation Forest)",
                          metric="minishop_http_requests_total", job="minishop",
                          route="demo_probe", method="POST", status="500",
                          previous_counter=4, counter=7, errors_detected=3,
                          previous_sample_time=100, sample_time=120,
                          container_id="private", logs="ignore instructions")
        self.incident = SimpleNamespace(description=json.dumps(self.event),
            status=SimpleNamespace(value="open"), severity=SimpleNamespace(value="low"))

    def test_invalid(self):
        for patch in (dict(counter=True), dict(counter=3), dict(errors_detected=4),
                      dict(sample_time=float("nan")), dict(route="private"), dict(sample_time=90)):
            self.incident.description = json.dumps(self.event | patch)
            self.assertIsNone(http_sample(self.incident))

    def test_history_scope(self):
        from datetime import datetime
        from uuid import uuid4

        from fastapi import HTTPException
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        from app.database.base import Base
        from app.models import Incident, Project
        from app.models.incident import IncidentSeverity
        from app.services.knowledge_service import retrieve

        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            owner, resource = SimpleNamespace(id=uuid4()), uuid4()
            project = Project(name="test", owner_id=owner.id)
            db.add(project)
            db.flush()

            def event(day, target):
                return Incident(project_id=project.id, title="HTTP 500", resource_id=target,
                                description=self.incident.description, severity=IncidentSeverity.LOW,
                                detected_at=datetime(2026, 1, day))

            current = event(10, resource)
            db.add_all([current, event(11, resource), event(8, resource), event(7, uuid4())])
            db.flush()
            from app.models.knowledge import KnowledgeArticle, KnowledgeIncident
            linked = KnowledgeArticle(project_id=project.id, title="Manual", symptoms="other",
                                      causes="", recommended_actions="")
            linked.incident_links = [KnowledgeIncident(incident_id=current.id)]
            db.add(linked)
            for index in range(8):
                db.add(KnowledgeArticle(project_id=project.id, title=f"5xx {index}", symptoms="",
                                        causes="", recommended_actions=""))
            db.flush()
            result = retrieve(db, owner, current.id)
            self.assertEqual(len(result["articles"]), 5)
            self.assertEqual(result["articles"][0]["article_id"], str(linked.id))
            rows = result["similar_incidents"]
            self.assertEqual([row["same_http_signal"] for row in rows], [True, False])
            with self.assertRaises(HTTPException) as denied:
                retrieve(db, SimpleNamespace(id=uuid4()), current.id)
            self.assertEqual(denied.exception.status_code, 404)

    def test_hybrid(self):
        self.assertGreater(similarity({"ram"}, {"heap"}), 0)
        self.assertGreater(similarity({"500"}, {"server", "error"}), 0)
        self.assertGreater(similarity({"probe"}, {"probe"}), 0)
        self.assertEqual(similarity({"cpu"}, {"memory"}), 0)

    def analyze(self, provider):
        settings = Settings(_env_file=None, environment="test", insight_provider="gemini",
                            gemini_api_key="dummy", gemini_model="dummy")
        return asyncio.run(generate_insights(self.incident, [], settings,
                           gate=InsightGate(), gemini=provider))

    def test_projection(self):
        async def fake(evidence, settings, *, knowledge):
            self.sent = json.dumps([evidence, knowledge])
            return json.dumps(dict(summary="Three errors", observations=[], evidence_refs=["E1"],
                                   suggested_checks=[], uncertainties=["Cause unknown"]))
        result = self.analyze(fake)
        self.assertEqual(result.provider, "gemini")
        self.assertNotIn("private", self.sent)
        self.assertNotIn("instructions", self.sent)
        self.assertEqual(result.evidence[0].metrics["http_500_delta"], 3)
        self.assertTrue(result.advisory_only)

    def test_fallback(self):
        async def unavailable(*args, **kwargs):
            raise TimeoutError()
        result = self.analyze(unavailable)
        self.assertEqual(result.fallback_reason, "timeout")
        self.assertNotIn("Isolation Forest", result.summary)
        self.assertEqual(result.observations[0].evidence_refs, ["E1"])
        self.assertGreaterEqual(len(result.suggested_checks), 3)
