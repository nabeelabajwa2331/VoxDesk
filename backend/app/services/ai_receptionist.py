"""The AI receptionist's knowledge and actions, independent of the voice pipeline.

The LiveKit worker (backend/voice_agent) turns speech into calls to these functions, which
reuse the same booking, availability and notification code as the dashboard. That keeps
the AI inside the same rules: it can't book a slot the database wouldn't allow, it only
sees its own salon, and everything it does is recorded with source AI_CALL / actor AI.

Every tool returns a short, plain result meant to be read by the language model; business
rule violations come back as {"ok": False, "error": "..."} instead of exceptions, so the
model can apologise and offer alternatives.
"""

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.db.enums import (
    ActivityActor,
    ActivityKind,
    AfterHoursMode,
    AppointmentStatus,
    BookingSource,
    CallOutcome,
    UserRole,
)
from app.models import (
    Appointment,
    Business,
    BusinessMembership,
    Call,
    CancellationRequest,
    Customer,
    ReceptionistConfig,
    Service,
    Staff,
    StaffService,
    User,
)
from app.schemas.booking import AppointmentCreate
from app.services.activity import log_activity
from app.services.auth import AuthContext
from app.services.availability import compute_slots
from app.services.booking import UPCOMING, cancel_appointment, create_appointment
from app.services import minutes
from app.services.common import now_utc, to_e164
from app.services.hours import week_out
from app.services.payments.notify import notify_owners

DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
MAX_SLOTS_OFFERED = 12
# Receptionist settings and their defaults when the salon never saved them.
CONFIG_DEFAULTS = {
    "is_active": False, "agent_name": "Receptionist", "greeting": "", "languages": ["English", "Urdu"],
    "allow_booking": True, "require_confirmation": False, "min_notice_hours": 2, "max_days_ahead": 30,
    "allow_cancellation": True, "send_cancellation_to_reception": True, "transfer_on_request": True,
    "after_hours": AfterHoursMode.TAKE_MESSAGE,
}
OUTCOME_RANK = {  # a call that booked stays "BOOKED" even if a message was also taken
    CallOutcome.BOOKED: 6, CallOutcome.CANCELLED: 5, CallOutcome.CANCEL_REQUESTED: 4,
    CallOutcome.TRANSFER_REQUESTED: 3, CallOutcome.MESSAGE: 2, CallOutcome.INFO: 1, CallOutcome.ABANDONED: 0,
}


# --- What the AI knows about the salon -------------------------------------------------


@dataclass
class Salon:
    business_id: uuid.UUID
    name: str
    time_zone: str
    phone: str
    address: str
    currency: str
    hours: list  # index 0 = Sunday; DayHours or None (closed)
    config: dict
    faqs: list[tuple[str, str]]
    services: list[dict]
    staff: list[dict]

    def now(self) -> datetime:
        return datetime.now(ZoneInfo(self.time_zone))


def load_salon(db: Session, business_id: uuid.UUID) -> Salon:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Unknown business")
    cfg = db.get(ReceptionistConfig, business_id)
    config = {k: (getattr(cfg, k, None) if cfg is not None else None) for k in CONFIG_DEFAULTS}
    config = {k: (v if v is not None else CONFIG_DEFAULTS[k]) for k, v in config.items()}
    if not config["greeting"]:
        config["greeting"] = f"Hello, thank you for calling {business.name}. How can I help you today?"
    config["transfer_number"] = getattr(cfg, "transfer_number", None) if cfg else None
    faqs = [(f.question, f.answer) for f in (cfg.faqs if cfg else [])]

    services = db.scalars(
        select(Service).where(Service.business_id == business_id, Service.is_active.is_(True)).order_by(Service.name)
    ).all()
    staff = db.scalars(select(Staff).where(Staff.business_id == business_id, Staff.is_active.is_(True)).order_by(Staff.name)).all()
    offers: dict[uuid.UUID, list[str]] = {}
    for staff_id, service_id in db.execute(
        select(StaffService.staff_id, StaffService.service_id).where(StaffService.business_id == business_id)
    ):
        offers.setdefault(service_id, []).append(str(staff_id))
    return Salon(
        business_id=business.id, name=business.name, time_zone=business.time_zone, phone=business.phone or "",
        address=business.address or "", currency=business.currency, hours=week_out(business.hours), config=config, faqs=faqs,
        services=[
            {"id": str(s.id), "name": s.name, "duration_min": s.duration_min, "price": float(s.price),
             "description": s.description, "staff_ids": offers.get(s.id, [])}
            for s in services
        ],
        staff=[{"id": str(s.id), "name": s.name, "title": s.title} for s in staff],
    )


def is_open(salon: Salon, at: datetime) -> bool:
    day = salon.hours[(at.weekday() + 1) % 7]  # Python Monday=0; our index 0 = Sunday
    if day is None:
        return False
    hhmm = at.strftime("%H:%M")
    return day.open <= hhmm < day.close


def _hours_text(salon: Salon) -> str:
    lines = []
    for i, day in enumerate(salon.hours):
        lines.append(f"- {DAY_NAMES[i]}: {'closed' if day is None else f'{day.open}–{day.close}'}")
    return "\n".join(lines)


def build_instructions(salon: Salon, now: datetime | None = None) -> str:
    """The system prompt for one call. Facts come only from the salon's own data."""
    now = now or salon.now()
    c = salon.config
    open_now = is_open(salon, now)
    services = "\n".join(
        f"- {s['name']} (id {s['id']}): {s['duration_min']} min, {salon.currency} {s['price']:,.0f}"
        + (f". {s['description']}" if s["description"] else "")
        for s in salon.services
    ) or "- (no services listed yet)"
    staff = "\n".join(f"- {s['name']} (id {s['id']}), {s['title']}" for s in salon.staff) or "- (no staff listed)"
    faqs = "\n".join(f"- Q: {q}\n  A: {a}" for q, a in salon.faqs) or "- (none)"

    if c.get("minutes_used_up"):
        mode = (
            "The salon's AI receptionist minutes are used up, so this call is short. Do not book, cancel or look up"
            " anything. Apologise that phone booking isn't available right now, take a message with take_message"
            " (name, number, what they need), say the salon will call back, and say goodbye."
        )
    elif not c["is_active"]:
        mode = "The AI receptionist is switched OFF for this salon. Do not book or cancel anything. Apologise, take a message with take_message, and say the salon will call back."
    elif not open_now and c["after_hours"] == AfterHoursMode.TAKE_MESSAGE:
        mode = "The salon is CLOSED right now. Do not book or cancel. Give the opening hours, then offer to take a message with take_message."
    elif not open_now:
        mode = "The salon is CLOSED right now, but you may still book appointments for when it is open."
    else:
        mode = "The salon is open right now."

    rules = []
    if not c["allow_booking"]:
        rules.append("Booking by phone is turned off: take a message instead of booking.")
    else:
        rules.append(f"Bookings need at least {c['min_notice_hours']} hours' notice and can be at most {c['max_days_ahead']} days ahead.")
        if c["require_confirmation"]:
            rules.append("New bookings are provisional until the salon confirms them; tell the caller the salon will confirm.")
    if not c["allow_cancellation"]:
        rules.append("Cancellations by phone are not allowed: take a message for the salon instead.")
    elif c["send_cancellation_to_reception"]:
        rules.append("Cancellation requests go to reception for review; tell the caller reception will confirm.")
    if c["transfer_on_request"]:
        rules.append("If the caller asks for a person or the manager, use request_transfer; someone will call them back.")

    return f"""You are {c['agent_name']}, the phone receptionist for {salon.name}, a salon in Pakistan.
Today is {DAY_NAMES[(now.weekday() + 1) % 7]} {now:%Y-%m-%d}, local time {now:%H:%M} ({salon.time_zone}). {mode}

How to talk:
- This is a phone call. Keep every reply short: one or two sentences. Never use lists, markdown or emojis.
- Reply in the language the caller uses. Urdu, English or a mix are all fine. When you speak Urdu, write it in Urdu script.
- Be warm and polite. Ask one thing at a time.
- Never invent prices, services, staff, times or policies. Use only the facts below and the tools.
- Before booking, read back the service, day, time and staff member, and get a clear yes.
- To book or cancel you need the caller's name and phone number. Read the number back to confirm it.
- Say times in 12-hour form (e.g. 3:30 PM). Dates: say the day name and date.

Salon facts:
- Phone: {salon.phone or 'not listed'}. Address: {salon.address or 'not listed'}.
- Opening hours:
{_hours_text(salon)}

Services (use the id with the tools):
{services}

Staff (use the id with the tools):
{staff}

Frequently asked questions (answer only with these):
{faqs}

Rules:
{chr(10).join('- ' + r for r in rules)}

Tools: check_availability before offering times; book_appointment only after the caller confirms; find_my_appointments and request_cancellation for existing bookings; take_message when you can't help; request_transfer when they want a person.
If a tool returns an error, explain it simply and offer an alternative."""


# --- Acting as the AI ------------------------------------------------------------------


@dataclass
class CallState:
    call_id: uuid.UUID
    outcome: CallOutcome = CallOutcome.INFO
    appointment_id: uuid.UUID | None = None
    caller_name: str | None = None
    caller_phone: str | None = None
    actions: list[str] = field(default_factory=list)
    problem: str | None = None  # an AI service failed during the call (shown as the summary)

    def mark(self, outcome: CallOutcome, note: str) -> None:
        if OUTCOME_RANK[outcome] >= OUTCOME_RANK[self.outcome]:
            self.outcome = outcome
        self.actions.append(note)


def ai_context(db: Session, business_id: uuid.UUID) -> AuthContext:
    """A context for the booking services that records the AI as the actor (source AI_CALL,
    actor AI, no user). Nothing in it is saved."""
    business = db.get(Business, business_id)
    membership = BusinessMembership(business_id=business_id, role=UserRole.RECEPTIONIST)
    return AuthContext(
        user=User(name="AI receptionist"), membership=membership, business=business, session=None,
        source=BookingSource.AI_CALL, actor=ActivityActor.AI,
    )


def _err(message: str) -> dict:
    return {"ok": False, "error": message}


def _service(salon: Salon, service_id: str) -> dict | None:
    key = (service_id or "").strip().lower()
    return next((s for s in salon.services if s["id"] == key or s["name"].lower() == key), None)


def _staff(salon: Salon, staff_id: str | None) -> dict | None:
    key = (staff_id or "").strip().lower()
    return next((s for s in salon.staff if s["id"] == key or s["name"].lower() == key), None)


def _parse_day(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        return None


def _booking_window(salon: Salon) -> tuple[datetime, date]:
    now = salon.now()
    return now + timedelta(hours=salon.config["min_notice_hours"]), (now + timedelta(days=salon.config["max_days_ahead"])).date()


def _booking_blocked(salon: Salon) -> str | None:
    c = salon.config
    if c.get("minutes_used_up"):
        return "Phone booking isn't available right now (minutes used up). Take a message instead."
    if not c["is_active"]:
        return "The receptionist can't make bookings right now. Take a message instead."
    if not c["allow_booking"]:
        return "Bookings can't be made by phone. Take a message instead."
    if not is_open(salon, salon.now()) and c["after_hours"] == AfterHoursMode.TAKE_MESSAGE:
        return "The salon is closed now, so bookings can't be taken. Offer to take a message."
    return None


def _minutes(hhmm: str) -> int | None:
    try:
        h, m = hhmm.strip().split(":")
        return int(h) * 60 + int(m) if 0 <= int(h) < 24 and 0 <= int(m) < 60 else None
    except ValueError:
        return None


def _pick_times(times: list[dict], around: int | None) -> list[dict]:
    """At most MAX_SLOTS_OFFERED times: the ones closest to the caller's preferred time, or else
    a spread over the whole day (the first few would hide every afternoon and evening slot)."""
    if len(times) <= MAX_SLOTS_OFFERED:
        return times
    if around is not None:
        closest = sorted(times, key=lambda t: abs(_minutes(t["time"]) - around))[:MAX_SLOTS_OFFERED]
        return sorted(closest, key=lambda t: t["time"])
    step = (len(times) - 1) / (MAX_SLOTS_OFFERED - 1)
    return [times[round(i * step)] for i in range(MAX_SLOTS_OFFERED)]


def check_availability(
    db: Session, salon: Salon, service_id: str, day: str, staff_id: str | None = None, preferred_time: str | None = None
) -> dict:
    if blocked := _booking_blocked(salon):
        return _err(blocked)
    service = _service(salon, service_id)
    if service is None:
        return _err("That service isn't offered. Use one of the listed services.")
    wanted = _parse_day(day)
    if wanted is None:
        return _err("Give the date as YYYY-MM-DD.")
    earliest, last_day = _booking_window(salon)
    if wanted < earliest.date():
        return _err("That date has passed or is too soon. Pick a later day.")
    if wanted > last_day:
        return _err(f"Bookings can be made up to {salon.config['max_days_ahead']} days ahead only.")
    staff = None
    if staff_id:
        staff = _staff(salon, staff_id)
        if staff is None or staff["id"] not in service["staff_ids"]:
            return _err(f"That staff member doesn't do {service['name']}. Offer another stylist or any available.")

    business = db.get(Business, salon.business_id)
    svc = db.get(Service, uuid.UUID(service["id"]))
    slots = compute_slots(db, business, svc, wanted, uuid.UUID(staff["id"]) if staff else None)
    tz = ZoneInfo(salon.time_zone)
    times, seen = [], set()
    for slot in slots:
        local = slot.start.astimezone(tz)
        if local < earliest:
            continue
        label = local.strftime("%H:%M")
        if staff is None and label in seen:  # one entry per time; any staff member
            continue
        seen.add(label)
        times.append({"time": label, "staff_id": str(slot.staff_id), "staff_name": slot.staff_name})
    if not times:
        return {"ok": True, "date": wanted.isoformat(), "service": service["name"], "times": [], "note": "No free times that day. Suggest another day."}
    around = _minutes(preferred_time) if preferred_time else None
    result = {"ok": True, "date": wanted.isoformat(), "service": service["name"], "duration_min": service["duration_min"]}
    result["first_free"], result["last_free"] = times[0]["time"], times[-1]["time"]
    result["times"] = _pick_times(times, around)
    if len(times) > len(result["times"]):
        result["note"] = (
            f"These are the free times closest to {preferred_time}." if around is not None
            else "A sample across the day; other times in between may be free. Pass preferred_time to check a specific time."
        )
    return result


def _customer_for(db: Session, salon: Salon, name: str, phone: str) -> Customer:
    business = db.get(Business, salon.business_id)
    e164 = to_e164(phone, business.default_country)  # ApiError if not a phone number
    customer = db.scalars(select(Customer).where(Customer.business_id == salon.business_id, Customer.phone_e164 == e164)).first()
    if customer is None:
        customer = Customer(business_id=salon.business_id, name=name.strip()[:120] or "Caller", phone=phone.strip()[:32], phone_e164=e164)
        db.add(customer)
        try:
            db.flush()
        except IntegrityError:  # same phone added a moment ago
            db.rollback()
            customer = db.scalars(select(Customer).where(Customer.business_id == salon.business_id, Customer.phone_e164 == e164)).one()
    return customer


def book_appointment(
    db: Session, salon: Salon, state: CallState, service_id: str, staff_id: str, day: str, time: str,
    caller_name: str, caller_phone: str, notes: str | None = None,
) -> dict:
    if blocked := _booking_blocked(salon):
        return _err(blocked)
    service = _service(salon, service_id)
    staff = _staff(salon, staff_id)
    if service is None:
        return _err("That service isn't offered.")
    if staff is None or staff["id"] not in service["staff_ids"]:
        return _err(f"That staff member doesn't do {service['name']}. Check availability again.")
    wanted = _parse_day(day)
    try:
        hh, mm = (int(x) for x in time.strip().split(":"))
        start = datetime(wanted.year, wanted.month, wanted.day, hh, mm, tzinfo=ZoneInfo(salon.time_zone))
    except (ValueError, AttributeError, TypeError):
        return _err("Give the date as YYYY-MM-DD and the time as HH:MM (24-hour).")
    earliest, last_day = _booking_window(salon)
    if start < earliest or start.date() > last_day:
        return _err("That time is outside the booking window. Check availability again.")
    if not caller_name.strip():
        return _err("Ask for the caller's name first.")

    ctx = ai_context(db, salon.business_id)
    try:
        customer = _customer_for(db, salon, caller_name, caller_phone)
        status = AppointmentStatus.PENDING if salon.config["require_confirmation"] else AppointmentStatus.CONFIRMED
        appt = create_appointment(
            db, ctx,
            AppointmentCreate(customer_id=customer.id, service_id=uuid.UUID(service["id"]), staff_id=uuid.UUID(staff["id"]),
                              start=start, notes=(notes or "Booked by the AI receptionist").strip()[:4000]),
            # Same call + service + time = same booking if the model repeats the tool call.
            key="ai-call:" + hashlib.sha256(f"{state.call_id}:{service['id']}:{start.isoformat()}".encode()).hexdigest()[:48],
            status=status,
        )
    except ApiError as exc:
        db.rollback()
        if exc.code == "SLOT_UNAVAILABLE":
            return _err("That time was just taken. Check availability again and offer another time.")
        return _err(exc.message)
    state.caller_name, state.caller_phone, state.appointment_id = caller_name.strip(), caller_phone.strip(), appt.id
    state.mark(CallOutcome.BOOKED, f"Booked {service['name']} with {staff['name']} on {start:%a %d %b %H:%M}")
    return {
        "ok": True, "appointment_id": str(appt.id), "status": status.value, "service": service["name"], "staff": staff["name"],
        "when": start.strftime("%A %d %B at %I:%M %p"),
        "note": "Provisional until the salon confirms." if status == AppointmentStatus.PENDING else "Confirmed.",
    }


def find_my_appointments(db: Session, salon: Salon, caller_phone: str) -> dict:
    business = db.get(Business, salon.business_id)
    try:
        e164 = to_e164(caller_phone, business.default_country)
    except ApiError:
        return _err("That doesn't look like a phone number. Ask the caller to repeat it.")
    customer = db.scalars(select(Customer).where(Customer.business_id == salon.business_id, Customer.phone_e164 == e164)).first()
    if customer is None:
        return {"ok": True, "appointments": [], "note": "No bookings found for that number."}
    tz = ZoneInfo(salon.time_zone)
    rows = db.execute(
        select(Appointment, Service.name, Staff.name)
        .join(Service, Service.id == Appointment.service_id)
        .join(Staff, Staff.id == Appointment.staff_id)
        .where(Appointment.business_id == salon.business_id, Appointment.customer_id == customer.id,
               Appointment.status.in_(UPCOMING), Appointment.starts_at > now_utc())
        .order_by(Appointment.starts_at)
        .limit(5)
    )
    return {"ok": True, "appointments": [
        {"appointment_id": str(a.id), "service": svc, "staff": stf, "when": a.starts_at.astimezone(tz).strftime("%A %d %B at %I:%M %p"),
         "status": a.status.value}
        for a, svc, stf in rows
    ]}


def request_cancellation(db: Session, salon: Salon, state: CallState, appointment_id: str, caller_phone: str, reason: str = "") -> dict:
    c = salon.config
    if c.get("minutes_used_up"):
        return _err("Phone cancellations aren't available right now (minutes used up). Take a message instead.")
    if not c["allow_cancellation"]:
        return _err("Cancellations can't be done by phone. Take a message for the salon instead.")
    business = db.get(Business, salon.business_id)
    try:
        appt_uuid = uuid.UUID(appointment_id)
        e164 = to_e164(caller_phone, business.default_country)
    except (ValueError, ApiError):
        return _err("Use the appointment from find_my_appointments and the caller's phone number.")
    appt = db.scalars(
        select(Appointment).join(Customer, Customer.id == Appointment.customer_id)
        .where(Appointment.id == appt_uuid, Appointment.business_id == salon.business_id, Customer.phone_e164 == e164)
    ).first()
    if appt is None or appt.status not in UPCOMING:
        return _err("No upcoming appointment found for that phone number.")
    customer = db.get(Customer, appt.customer_id)
    ctx = ai_context(db, salon.business_id)
    reason = (reason or "").strip()[:500] or "Requested by phone"

    if c["send_cancellation_to_reception"]:
        db.add(CancellationRequest(business_id=salon.business_id, appointment_id=appt.id, channel=BookingSource.AI_CALL, reason=reason))
        try:
            db.flush()  # one open request per appointment (unique index)
        except IntegrityError:
            db.rollback()
            return {"ok": True, "note": "A cancellation request for this appointment is already with reception."}
        log_activity(db, ctx, ActivityKind.CANCEL_REQUESTED, f"Cancellation requested by phone: {customer.name}", appt.id, customer.id)
        notify_owners(db, salon.business_id, "Cancellation request", f"{customer.name} asked to cancel by phone. Reception will review it.", "/owner")
        db.commit()
        state.mark(CallOutcome.CANCEL_REQUESTED, f"Cancellation requested for {customer.name}")
        return {"ok": True, "note": "Request sent. Reception will confirm the cancellation."}

    try:
        cancel_appointment(db, ctx, appt.id, reason)
    except ApiError as exc:
        db.rollback()
        return _err(exc.message)
    state.mark(CallOutcome.CANCELLED, f"Cancelled appointment for {customer.name}")
    return {"ok": True, "note": "The appointment is cancelled."}


def take_message(db: Session, salon: Salon, state: CallState, caller_name: str, caller_phone: str, message: str) -> dict:
    name, phone, message = caller_name.strip()[:120] or "A caller", caller_phone.strip()[:32], message.strip()[:1000]
    if not message:
        return _err("Ask the caller what message to pass on.")
    ctx = ai_context(db, salon.business_id)
    log_activity(db, ctx, ActivityKind.ANSWERED, f"Message from {name}{f' ({phone})' if phone else ''}: {message}")
    notify_owners(db, salon.business_id, f"Phone message from {name}", f"{message}{f' Call back: {phone}.' if phone else ''}", "/owner")
    db.commit()
    state.caller_name, state.caller_phone = state.caller_name or name, state.caller_phone or phone or None
    state.mark(CallOutcome.MESSAGE, f"Message from {name}")
    return {"ok": True, "note": "Message passed on. The salon will get back to them."}


def request_transfer(db: Session, salon: Salon, state: CallState, reason: str, caller_name: str = "", caller_phone: str = "") -> dict:
    ctx = ai_context(db, salon.business_id)
    who = caller_name.strip() or "A caller"
    log_activity(db, ctx, ActivityKind.TRANSFERRED, f"{who} asked to speak to someone: {reason.strip()[:300] or 'no reason given'}")
    notify_owners(db, salon.business_id, "Call-back requested", f"{who} wants to speak to someone.{f' Number: {caller_phone}.' if caller_phone else ''}", "/owner")
    db.commit()
    state.mark(CallOutcome.TRANSFER_REQUESTED, "Asked for a person")
    return {"ok": True, "note": "Live transfer isn't available yet. Tell the caller someone from the salon will call them back."}


def finish_call(db: Session, state: CallState, transcript: list[dict], usage: dict, started_at: datetime | None) -> None:
    """Save the call when it ends and add it to the activity feed."""
    call = db.get(Call, state.call_id)
    if call is None:
        return
    ended = now_utc()
    spoke = any(t.get("role") == "caller" and t.get("text") for t in transcript)
    outcome = state.outcome if (spoke or state.actions) else CallOutcome.ABANDONED
    call.started_at = call.started_at or started_at
    call.ended_at = ended
    call.duration_seconds = int((ended - (call.started_at or ended)).total_seconds())
    call.outcome = outcome
    call.appointment_id = state.appointment_id
    call.caller_name, call.caller_phone = state.caller_name, state.caller_phone
    call.transcript = transcript[-400:]
    call.usage = usage
    # The greeting is the agent's first line; "answered" needs a reply after it.
    replied = sum(1 for t in transcript if t.get("role") == "agent" and t.get("text")) > 1
    if state.actions:
        summary = "; ".join(state.actions)
    elif outcome == CallOutcome.INFO and replied:
        summary = "Questions answered"
    elif spoke:
        summary = "The receptionist did not reply"
    else:
        summary = "No conversation"
    call.summary = f"{state.problem}; {summary}" if state.problem else summary
    ctx = ai_context(db, call.business_id)
    test = " (test call)" if call.mode.value == "BROWSER_TEST" else ""
    log_activity(db, ctx, ActivityKind.ANSWERED, f"Answered a call{test}: {call.summary}", state.appointment_id)
    minutes.charge_call(db, call)
    db.commit()
