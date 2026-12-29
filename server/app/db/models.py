from datetime import datetime

from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class District(Base):
    __tablename__ = "districts"
    lgd_code: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(120), index=True)
    state: Mapped[str] = mapped_column(String(120))
    geom = mapped_column(Geometry("MULTIPOLYGON", srid=4326), nullable=False)


class Alert(Base):
    """One row per SACHET chain. Updates and cancellations reuse the feed id, so they overwrite."""

    __tablename__ = "alerts"
    feed_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    identifier: Mapped[str] = mapped_column(String(80))
    sender: Mapped[str] = mapped_column(String(120))
    msg_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # active | cancelled | ignored
    event: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20))
    urgency: Mapped[str] = mapped_column(String(20))
    certainty: Mapped[str] = mapped_column(String(20))
    sent_at: Mapped[datetime] = mapped_column(TS)
    effective_at: Mapped[datetime | None] = mapped_column(TS)
    expires_at: Mapped[datetime] = mapped_column(TS)
    area_desc: Mapped[str] = mapped_column(Text, default="")
    # Issuer's own words per language: {"en": {"headline": ..., "instruction": ...}, "hi": ...}
    texts: Mapped[dict] = mapped_column(JSONB)
    geom = mapped_column(Geometry("MULTIPOLYGON", srid=4326), nullable=True)
    feed_published: Mapped[str] = mapped_column(String(60))
    raw_xml: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_alerts_live", "status", "expires_at"),)


class AlertDistrict(Base):
    # No FK to districts: the feed may use codes newer than our boundary file.
    __tablename__ = "alert_districts"
    feed_id: Mapped[str] = mapped_column(ForeignKey("alerts.feed_id", ondelete="CASCADE"), primary_key=True)
    lgd_code: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=False)


class AlertEmbedding(Base):
    """Meaning of an alert's official English text, for search by description."""

    __tablename__ = "alert_embeddings"
    feed_id: Mapped[str] = mapped_column(ForeignKey("alerts.feed_id", ondelete="CASCADE"), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))  # model + text, so changes are re-embedded
    embedding = mapped_column(Vector(1024), nullable=False)  # bge-m3
    __table_args__ = (
        Index(
            "ix_alert_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class FeedStatus(Base):
    __tablename__ = "feed_status"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_success_at: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    secret_hash: Mapped[str] = mapped_column(String(64))
    push_token: Mapped[str | None] = mapped_column(String(200))
    lang: Mapped[str] = mapped_column(String(8), default="en")
    min_severity: Mapped[str] = mapped_column(String(20), default="Moderate")
    quiet_start: Mapped[int | None]  # IST hour, 0-23
    quiet_end: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class DevicePlace(Base):
    __tablename__ = "device_places"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120))
    point = mapped_column(Geometry("POINT", srid=4326), nullable=False)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    feed_id: Mapped[str] = mapped_column(ForeignKey("alerts.feed_id", ondelete="CASCADE"))
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    severity: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # pending | sent | failed | dry_run
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    # A chain notifies a device again only if it escalates to a new severity.
    __table_args__ = (UniqueConstraint("feed_id", "device_id", "severity"),)


class Conversation(Base):
    """A saved chat. The text lives in the LangGraph checkpoint tables, keyed by the same id."""

    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the token held by the app
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    last_used_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), index=True)
