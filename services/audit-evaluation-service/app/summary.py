from collections import Counter
from datetime import datetime, time, timedelta
from statistics import quantiles

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from medinexus_shared.schemas import EventType
from medinexus_shared.utilities.database import utcnow

from .models import AuditEvent, KnowledgeGap
from .schemas import ActivitySummary, DayCount


def summarize(session: Session, days: int) -> ActivitySummary:
    today = utcnow().date()
    first_day = today - timedelta(days=days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=utcnow().tzinfo)
    recent = AuditEvent.occurred_at >= since

    events = session.execute(
        select(AuditEvent.event_type, func.count()).where(recent).group_by(AuditEvent.event_type)
    ).all()
    chats = session.execute(
        select(AuditEvent.occurred_at, AuditEvent.payload).where(
            recent, AuditEvent.event_type == EventType.CHAT_COMPLETED
        )
    ).all()
    per_day = Counter(occurred_at.date() for occurred_at, _ in chats)
    latencies = [payload["latency_ms"] for _, payload in chats if "latency_ms" in payload]
    # Splits the sorted values into 20 equal parts: the 10th cut is the median, the 19th the 95th percentile.
    cuts = quantiles(latencies, n=20, method="inclusive") if len(latencies) > 1 else latencies * 19
    open_gaps = select(func.count()).select_from(KnowledgeGap).where(KnowledgeGap.status == "open")
    return ActivitySummary(
        days=days,
        answers=len(chats),
        per_day=[DayCount(day=day, count=per_day[day]) for day in (first_day + timedelta(days=n) for n in range(days))],
        by_outcome=_count(chats, "outcome"),
        by_intent=_count(chats, "intent"),
        median_latency_ms=round(cuts[9]) if cuts else None,
        p95_latency_ms=round(cuts[18]) if cuts else None,
        events=dict(sorted((event_type, count) for event_type, count in events)),
        open_knowledge_gaps=session.scalar(open_gaps) or 0,
    )


def _count(chats, field: str) -> dict[str, int]:
    """Most frequent first. A question that was blocked before it was classified has no intent."""
    return dict(Counter(payload.get(field) or "none" for _, payload in chats).most_common())
