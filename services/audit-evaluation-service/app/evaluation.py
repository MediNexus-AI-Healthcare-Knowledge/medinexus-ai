import logging
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from statistics import fmean

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.schemas import ApiError
from medinexus_shared.security import Principal
from medinexus_shared.utilities.database import utcnow

from .langfuse import LangfuseScores
from .models import EvaluationResult, EvaluationRun
from .schemas import EvaluationInput, EvaluationResultOut, EvaluationRunDetail, EvaluationRunOut, EvaluationSample
from .scoring import Scorer

logger = logging.getLogger(__name__)
STUCK_AFTER = timedelta(minutes=15)
EXPECTED = "expected_outcome"


class EvaluationService:
    """Scores a set of answers in the background and keeps the results."""

    def __init__(self, sessions: sessionmaker[Session], scorer: Callable[[], Scorer], langfuse: LangfuseScores | None):
        self._sessions = sessions
        self._build_scorer = scorer  # Loading RAGAS takes seconds, so it waits until the first evaluation.
        self._langfuse = langfuse
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="evaluation")

    def start(self, body: EvaluationInput, user: Principal) -> EvaluationRunOut:
        with self._sessions() as session:
            run = EvaluationRun(
                id=uuid.uuid4(),
                dataset=body.dataset,
                answered_by=body.answered_by,
                started_by=user.id,
                sample_count=len(body.samples),
                status="running",
                averages={},
            )
            session.add(run)
            session.commit()
            started = EvaluationRunOut.model_validate(run)
        self._pool.submit(self._run, started.id, body.samples)
        return started

    def _run(self, run_id: uuid.UUID, samples: list[EvaluationSample]) -> None:
        try:
            scorer = self._build_scorer()
            values = defaultdict(list)
            for position, sample in enumerate(samples, 1):
                scores: dict[str, float | None] = {EXPECTED: float(sample.outcome == sample.expected_outcome)}
                if sample.expected_outcome == sample.outcome == "answered":
                    scores |= scorer.score(sample)
                self._keep(run_id, position, sample, scores, scorer.name)
                for name, value in scores.items():
                    if value is not None:
                        values[name].append(value)
                if self._langfuse and sample.trace_id:
                    self._langfuse.send(sample.trace_id, str(run_id), scores)
            averages = {name: round(fmean(numbers), 4) for name, numbers in values.items()}
            self._finish(run_id, status="completed", averages=averages)
        except Exception:
            logger.exception("evaluation failed", extra={"run_id": str(run_id)})
            self._finish(run_id, status="failed", error="The evaluation stopped because of an error. Read the log.")

    def _keep(self, run_id: uuid.UUID, position: int, sample: EvaluationSample, scores: dict, judge: str) -> None:
        with self._sessions() as session:
            session.add(
                EvaluationResult(
                    run_id=run_id,
                    position=position,
                    question=sample.question,
                    answer=sample.answer,
                    outcome=sample.outcome,
                    expected_outcome=sample.expected_outcome,
                    scores=scores,
                )
            )
            session.execute(
                update(EvaluationRun).where(EvaluationRun.id == run_id).values(updated_at=utcnow(), judge=judge)
            )
            session.commit()

    def _finish(self, run_id: uuid.UUID, **values) -> None:
        with self._sessions() as session:
            query = update(EvaluationRun).where(EvaluationRun.id == run_id)
            session.execute(query.values(updated_at=utcnow(), finished_at=utcnow(), **values))
            session.commit()

    def list(self, limit: int) -> list[EvaluationRunOut]:
        with self._sessions() as session:
            self._mark_stuck(session)
            query = select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(limit)
            return [EvaluationRunOut.model_validate(run) for run in session.scalars(query)]

    def get(self, run_id: uuid.UUID) -> EvaluationRunDetail:
        with self._sessions() as session:
            self._mark_stuck(session)
            run = session.get(EvaluationRun, run_id)
            if run is None:
                raise ApiError(404, "evaluation_not_found", "There is no such evaluation.")
            query = (
                select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.position)
            )
            results = [EvaluationResultOut.model_validate(result) for result in session.scalars(query)]
            return EvaluationRunDetail(**EvaluationRunOut.model_validate(run).model_dump(), results=results)

    @staticmethod
    def _mark_stuck(session: Session) -> None:
        """A restart in the middle of a run leaves it unfinished."""
        session.execute(
            update(EvaluationRun)
            .where(EvaluationRun.status == "running", EvaluationRun.updated_at < utcnow() - STUCK_AFTER)
            .values(status="failed", error="The evaluation was interrupted. Start it again.", finished_at=utcnow())
        )
        session.commit()

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
