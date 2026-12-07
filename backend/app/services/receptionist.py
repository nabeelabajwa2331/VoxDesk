"""AI receptionist settings (one config per business) and the settings-page test chat."""

import re

from sqlalchemy.orm import Session

from app.models import ReceptionistConfig, ReceptionistFaq
from app.schemas.workspace import (
    BookingRules,
    CancellationRules,
    EscalationRules,
    FaqOut,
    ReceptionistConfigIn,
    ReceptionistConfigOut,
    TestReplyOut,
)
from app.services.auth import AuthContext
from app.services.business import default_receptionist_config


def _config(db: Session, ctx: AuthContext) -> ReceptionistConfig:
    config = db.get(ReceptionistConfig, ctx.business_id)
    if config is None:  # businesses created before configs existed
        config = default_receptionist_config(ctx.business)
        db.add(config)
        db.commit()
    return config


def _out(config: ReceptionistConfig) -> ReceptionistConfigOut:
    return ReceptionistConfigOut(
        active=config.is_active,
        name=config.agent_name,
        greeting=config.greeting,
        languages=list(config.languages),
        faqs=[FaqOut(id=f.id, question=f.question, answer=f.answer) for f in config.faqs],
        booking=BookingRules(
            allow_booking=config.allow_booking,
            require_confirmation=config.require_confirmation,
            min_notice_hours=config.min_notice_hours,
            max_days_ahead=config.max_days_ahead,
        ),
        cancellation=CancellationRules(
            allow_cancellation=config.allow_cancellation, send_to_reception=config.send_cancellation_to_reception
        ),
        escalation=EscalationRules(
            transfer_number=config.transfer_number or "",
            transfer_on_request=config.transfer_on_request,
            transfer_keywords=list(config.transfer_keywords),
            after_hours=config.after_hours,
        ),
    )


def get_config(db: Session, ctx: AuthContext) -> ReceptionistConfigOut:
    return _out(_config(db, ctx))


def update_config(db: Session, ctx: AuthContext, body: ReceptionistConfigIn) -> ReceptionistConfigOut:
    """Full replace (PUT). FAQs keep their ids when the browser sends a known id; others are new."""
    config = _config(db, ctx)
    config.is_active = body.active  # also Business.receptionistActive
    config.agent_name = body.name
    config.greeting = body.greeting
    config.languages = body.languages
    config.allow_booking = body.booking.allow_booking
    config.require_confirmation = body.booking.require_confirmation
    config.min_notice_hours = body.booking.min_notice_hours
    config.max_days_ahead = body.booking.max_days_ahead
    config.allow_cancellation = body.cancellation.allow_cancellation
    config.send_cancellation_to_reception = body.cancellation.send_to_reception
    config.transfer_number = body.escalation.transfer_number.strip() or None
    config.transfer_on_request = body.escalation.transfer_on_request
    config.transfer_keywords = list(dict.fromkeys(k for k in body.escalation.transfer_keywords if k))
    config.after_hours = body.escalation.after_hours

    existing = {str(f.id): f for f in config.faqs}
    faqs = []
    for position, item in enumerate(body.faqs):
        faq = existing.get(item.id or "") or ReceptionistFaq()
        faq.question, faq.answer, faq.position = item.question, item.answer, position
        faqs.append(faq)
    config.faqs = faqs  # FAQs left out are deleted (delete-orphan)
    db.commit()
    db.refresh(config)
    return _out(config)


def test_reply(db: Session, ctx: AuthContext, message: str) -> TestReplyOut:
    """Rule-based preview from the saved settings (same rules as the demo). The live voice
    agent (step 7) will use an LLM with these settings and the booking services."""
    config = _config(db, ctx)
    m = message.lower()
    note = "Preview worked out from your saved settings. Live calls are answered by the AI voice service."

    def words(text: str) -> list[str]:
        return [w for w in re.split(r"\W+", text.lower()) if len(w) > 4]

    faq = next((f for f in config.faqs if any(w in m for w in words(f.question))), None)
    if not config.is_active:
        return TestReplyOut(intent="PAUSED", reply="The receptionist is paused, so calls go straight to your transfer number.", note=note)
    if re.search(r"book|appointment|slot|available", m):
        reply = (
            "Of course. Which service would you like, and do you have a preferred stylist? I will check what is free before booking anything."
            if config.allow_booking
            else f"I can take your details and someone from {ctx.business.name} will call you back to book."
        )
        return TestReplyOut(intent="BOOK", reply=reply, note=note)
    if "cancel" in m:
        reply = (
            "I can pass your cancellation request to reception. Could you tell me the name the booking is under?"
            if config.send_cancellation_to_reception
            else "I can cancel that for you. Could you tell me the name the booking is under?"
        )
        return TestReplyOut(intent="CANCEL", reply=reply, note=note)
    keywords = ["manager", "person", "human", "complain", *[k.lower() for k in config.transfer_keywords]]
    if any(k in m for k in keywords):
        number = f" on {config.transfer_number}" if config.transfer_number else ""
        return TestReplyOut(intent="TRANSFER", reply=f"Let me connect you to {ctx.business.name} now{number}.", note=note)
    if faq:
        return TestReplyOut(intent="FAQ", reply=faq.answer, note=note)
    return TestReplyOut(
        intent="GENERAL", reply=f"I can help with bookings, changes and questions about {ctx.business.name}. What would you like to do?", note=note
    )
