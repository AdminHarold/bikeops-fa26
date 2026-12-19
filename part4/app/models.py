from sqlalchemy import BigInteger, Integer, String, Text, LargeBinary, Boolean, DateTime, Numeric, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase): pass
ID = BigInteger().with_variant(Integer, 'sqlite')

class Ticket(Base):
    __tablename__ = 'maintenance_ticket'
    ticket_id: Mapped[int] = mapped_column(ID, primary_key=True)
    bicycle_id: Mapped[int] = mapped_column(ID)
    status: Mapped[str] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(Text)

class Technician(Base):
    __tablename__ = 'technician'
    technician_id: Mapped[int] = mapped_column(ID, primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120))
    active_status: Mapped[bool] = mapped_column(Boolean)

class Attachment(Base):
    __tablename__ = 'ticket_attachment'
    attachment_id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('maintenance_ticket.ticket_id'))
    object_uri: Mapped[str] = mapped_column(Text)
    media_type: Mapped[str] = mapped_column(String(100))
    checksum: Mapped[str] = mapped_column(String(64))
    captured_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('ticket_id','object_uri'),)

class Prediction(Base):
    __tablename__ = 'maintenance_note_prediction'
    prediction_id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    attachment_id: Mapped[int] = mapped_column(ForeignKey('ticket_attachment.attachment_id'))
    model_version: Mapped[str] = mapped_column(String(80))
    source_sha256: Mapped[str] = mapped_column(String(64))
    model_sha256: Mapped[str] = mapped_column(String(64))
    predicted_label: Mapped[str] = mapped_column(String(10))
    safety_score = mapped_column(Numeric(9,8), nullable=False)
    scored_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    review_status: Mapped[str] = mapped_column(String(12), default='pending')
    reviewer_id = mapped_column(ForeignKey('technician.technician_id'), nullable=True)
    reviewed_at = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint('attachment_id','model_version','source_sha256','model_sha256'),)

class Model(Base):
    __tablename__ = 'p4_model'
    version: Mapped[str] = mapped_column(String(80), primary_key=True)
    training_hash: Mapped[str] = mapped_column(String(64), unique=True)
    artifact_hash: Mapped[str] = mapped_column(String(64))
    artifact: Mapped[bytes] = mapped_column(LargeBinary)
    state: Mapped[str] = mapped_column(String(12))
    metrics: Mapped[str] = mapped_column(Text)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())

class Note(Base):
    __tablename__ = 'p4_note'
    attachment_id: Mapped[int] = mapped_column(ForeignKey('ticket_attachment.attachment_id'), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(80), unique=True)
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    observed_text: Mapped[str] = mapped_column(Text)
    current_prediction_id = mapped_column(ForeignKey('maintenance_note_prediction.prediction_id'), unique=True, nullable=True)
    coverage = mapped_column(Numeric(9,8), nullable=True)
    priority_rank = mapped_column(Integer, nullable=True)
    reason = mapped_column(Text, nullable=True)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())

class Review(Base):
    __tablename__ = 'p4_review'
    attachment_id: Mapped[int] = mapped_column(ForeignKey('p4_note.attachment_id'), primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey('maintenance_note_prediction.prediction_id'), unique=True)
    technician_id: Mapped[int] = mapped_column(ForeignKey('technician.technician_id'))
    label: Mapped[str] = mapped_column(String(10))
    rationale: Mapped[str] = mapped_column(Text)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
