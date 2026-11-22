"""core schema: tenants, identity, staff, services, customers, appointments, receptionist, billing

Revision ID: 0001
Revises:
Create Date: 2026-11-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of app/db/enums.py at this revision.
ENUMS: list[tuple[str, tuple[str, ...]]] = [
    ('user_role', ('OWNER', 'RECEPTIONIST', 'STAFF')),
    ('appointment_status', ('PENDING', 'CONFIRMED', 'COMPLETED', 'CANCELLED', 'NO_SHOW')),
    ('booking_source', ('AI_CALL', 'RECEPTION', 'ONLINE', 'OWNER')),
    ('cancellation_status', ('OPEN', 'APPROVED', 'RETAINED')),
    ('plan', ('FREE', 'PRO')),
    ('subscription_status', ('NONE', 'ACTIVE', 'TRIALING', 'PAST_DUE', 'CANCELED', 'INCOMPLETE')),
    ('integration_status', ('CONNECTED', 'DISCONNECTED', 'ERROR')),
    ('notify_channel', ('EMAIL', 'WHATSAPP', 'SMS')),
    ('date_format', ('medium', 'dmy', 'iso')),
    ('activity_kind', ('BOOKED', 'CANCELLED', 'CANCEL_REQUESTED', 'RESCHEDULED', 'TRANSFERRED', 'ANSWERED', 'CONFIRMED')),
    ('activity_actor', ('AI', 'RECEPTION', 'OWNER', 'ONLINE', 'STAFF', 'SYSTEM')),
    ('after_hours_mode', ('TAKE_MESSAGE', 'BOOK_ONLY')),
]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")  # gen_random_uuid()
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")  # case-insensitive email
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")  # staff_id = in the no-overlap EXCLUDE constraint
    for name, values in ENUMS:
        labels = ", ".join(f"'{v}'" for v in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({labels})")

    op.create_table('businesses',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('email', postgresql.CITEXT(), nullable=True),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('time_zone', sa.String(length=64), server_default='Asia/Karachi', nullable=False),
    sa.Column('currency', sa.CHAR(length=3), server_default='PKR', nullable=False),
    sa.Column('default_country', sa.CHAR(length=2), server_default='PK', nullable=False),
    sa.Column('locale', sa.String(length=16), server_default='en-PK', nullable=False),
    sa.Column('date_format', postgresql.ENUM('medium', 'dmy', 'iso', name='date_format', create_type=False), server_default='medium', nullable=False),
    sa.Column('cancel_notice_hours', sa.Integer(), nullable=True),
    sa.Column('cancel_allow_retain', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('cancel_policy_note', sa.Text(), server_default='', nullable=False),
    sa.Column('notify_new_booking', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('notify_cancellation', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('notify_daily_summary', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('notify_channel', postgresql.ENUM('EMAIL', 'WHATSAPP', 'SMS', name='notify_channel', create_type=False), server_default='EMAIL', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f('ck_businesses_currency_iso')),
    sa.CheckConstraint("default_country ~ '^[A-Z]{2}$'", name=op.f('ck_businesses_default_country_iso')),
    sa.CheckConstraint('cancel_notice_hours IS NULL OR cancel_notice_hours >= 0', name=op.f('ck_businesses_cancel_notice_hours_nonneg')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_businesses'))
    )
    op.create_table('stripe_events',
    sa.Column('event_id', sa.String(length=255), nullable=False),
    sa.Column('type', sa.String(length=100), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_stripe_events'))
    )
    op.create_table('users',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('business_hours',
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('weekday', sa.SmallInteger(), nullable=False),
    sa.Column('opens_at', sa.Time(), nullable=False),
    sa.Column('closes_at', sa.Time(), nullable=False),
    sa.CheckConstraint('closes_at > opens_at', name=op.f('ck_business_hours_closes_after_opens')),
    sa.CheckConstraint('weekday BETWEEN 0 AND 6', name=op.f('ck_business_hours_weekday_range')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_business_hours_business_id_businesses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('business_id', 'weekday', name=op.f('pk_business_hours'))
    )
    op.create_table('business_integrations',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('provider', sa.String(length=40), nullable=False),
    sa.Column('status', postgresql.ENUM('CONNECTED', 'DISCONNECTED', 'ERROR', name='integration_status', create_type=False), server_default='DISCONNECTED', nullable=False),
    sa.Column('account_label', sa.String(length=255), nullable=True),
    sa.Column('access_token_enc', sa.LargeBinary(), nullable=True),
    sa.Column('refresh_token_enc', sa.LargeBinary(), nullable=True),
    sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("provider ~ '^[a-z0-9-]+$'", name=op.f('ck_business_integrations_provider_slug')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_business_integrations_business_id_businesses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_integrations')),
    sa.UniqueConstraint('business_id', 'provider', name=op.f('uq_business_integrations_business_id_provider'))
    )
    op.create_table('customers',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=False),
    sa.Column('phone_e164', sa.String(length=16), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("phone_e164 ~ '^\\+[1-9][0-9]{7,14}$'", name=op.f('ck_customers_phone_e164_format')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_customers_business_id_businesses')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_customers')),
    sa.UniqueConstraint('business_id', 'phone_e164', name=op.f('uq_customers_business_id_phone_e164')),
    sa.UniqueConstraint('id', 'business_id', name=op.f('uq_customers_id_business_id'))
    )
    op.create_table('idempotency_keys',
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('operation', sa.String(length=40), nullable=False),
    sa.Column('key', sa.String(length=100), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('resource_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_idempotency_keys_business_id_businesses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_idempotency_keys_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('business_id', 'operation', 'key', name=op.f('pk_idempotency_keys'))
    )
    op.create_table('receptionist_configs',
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('agent_name', sa.String(length=60), nullable=False),
    sa.Column('greeting', sa.Text(), nullable=False),
    sa.Column('languages', postgresql.ARRAY(sa.Text()), server_default=sa.text("ARRAY['English']::text[]"), nullable=False),
    sa.Column('allow_booking', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('require_confirmation', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('min_notice_hours', sa.Integer(), server_default=sa.text('2'), nullable=False),
    sa.Column('max_days_ahead', sa.Integer(), server_default=sa.text('30'), nullable=False),
    sa.Column('allow_cancellation', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('send_cancellation_to_reception', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('transfer_number', sa.String(length=32), nullable=True),
    sa.Column('transfer_on_request', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('transfer_keywords', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('after_hours', postgresql.ENUM('TAKE_MESSAGE', 'BOOK_ONLY', name='after_hours_mode', create_type=False), server_default='TAKE_MESSAGE', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('cardinality(languages) >= 1', name=op.f('ck_receptionist_configs_languages_not_empty')),
    sa.CheckConstraint('max_days_ahead > 0', name=op.f('ck_receptionist_configs_max_days_ahead_positive')),
    sa.CheckConstraint('min_notice_hours >= 0', name=op.f('ck_receptionist_configs_min_notice_hours_nonneg')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_receptionist_configs_business_id_businesses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('business_id', name=op.f('pk_receptionist_configs'))
    )
    op.create_table('services',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), server_default='', nullable=False),
    sa.Column('duration_min', sa.Integer(), nullable=False),
    sa.Column('price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('duration_min > 0 AND duration_min <= 1440', name=op.f('ck_services_duration_range')),
    sa.CheckConstraint('price >= 0', name=op.f('ck_services_price_nonneg')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_services_business_id_businesses')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_services')),
    sa.UniqueConstraint('id', 'business_id', name=op.f('uq_services_id_business_id'))
    )
    op.create_table('staff',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('title', sa.String(length=80), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_staff_business_id_businesses')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff')),
    sa.UniqueConstraint('id', 'business_id', name=op.f('uq_staff_id_business_id'))
    )
    op.create_table('subscriptions',
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('plan', postgresql.ENUM('FREE', 'PRO', name='plan', create_type=False), server_default='FREE', nullable=False),
    sa.Column('status', postgresql.ENUM('NONE', 'ACTIVE', 'TRIALING', 'PAST_DUE', 'CANCELED', 'INCOMPLETE', name='subscription_status', create_type=False), server_default='NONE', nullable=False),
    sa.Column('stripe_customer_id', sa.String(length=255), nullable=True),
    sa.Column('stripe_subscription_id', sa.String(length=255), nullable=True),
    sa.Column('stripe_price_id', sa.String(length=255), nullable=True),
    sa.Column('price_label', sa.String(length=60), nullable=True),
    sa.Column('current_period_end', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_at_period_end', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_subscriptions_business_id_businesses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('business_id', name=op.f('pk_subscriptions')),
    sa.UniqueConstraint('stripe_customer_id', name=op.f('uq_subscriptions_stripe_customer_id')),
    sa.UniqueConstraint('stripe_subscription_id', name=op.f('uq_subscriptions_stripe_subscription_id'))
    )
    op.create_table('appointments',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', postgresql.ENUM('PENDING', 'CONFIRMED', 'COMPLETED', 'CANCELLED', 'NO_SHOW', name='appointment_status', create_type=False), nullable=False),
    sa.Column('source', postgresql.ENUM('AI_CALL', 'RECEPTION', 'ONLINE', 'OWNER', name='booking_source', create_type=False), nullable=False),
    sa.Column('price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by_user_id', sa.UUID(), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    postgresql.ExcludeConstraint((sa.column('staff_id'), '='), (sa.text("tstzrange(starts_at, ends_at, '[)')"), '&&'), where=sa.text("status <> 'CANCELLED'"), using='gist', name='ex_appointments_staff_no_overlap'),
    sa.CheckConstraint("(status = 'CANCELLED') = (cancelled_at IS NOT NULL)", name=op.f('ck_appointments_cancelled_at_matches_status')),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_appointments_ends_after_starts')),
    sa.CheckConstraint('price >= 0', name=op.f('ck_appointments_price_nonneg')),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_appointments_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_id', 'business_id'], ['customers.id', 'customers.business_id'], name=op.f('fk_appointments_customer_id_customers')),
    sa.ForeignKeyConstraint(['service_id', 'business_id'], ['services.id', 'services.business_id'], name=op.f('fk_appointments_service_id_services')),
    sa.ForeignKeyConstraint(['staff_id', 'business_id'], ['staff.id', 'staff.business_id'], name=op.f('fk_appointments_staff_id_staff')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_appointments')),
    sa.UniqueConstraint('id', 'business_id', name=op.f('uq_appointments_id_business_id'))
    )
    op.create_table('business_memberships',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('role', postgresql.ENUM('OWNER', 'RECEPTIONIST', 'STAFF', name='user_role', create_type=False), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(role = 'STAFF') = (staff_id IS NOT NULL)", name=op.f('ck_business_memberships_staff_link_matches_role')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_business_memberships_business_id_businesses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['staff_id', 'business_id'], ['staff.id', 'staff.business_id'], name=op.f('fk_business_memberships_staff_id_staff')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_business_memberships_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_memberships')),
    sa.UniqueConstraint('business_id', 'user_id', name=op.f('uq_business_memberships_business_id_user_id')),
    sa.UniqueConstraint('id', 'business_id', name=op.f('uq_business_memberships_id_business_id')),
    sa.UniqueConstraint('staff_id', name=op.f('uq_business_memberships_staff_id'))
    )
    op.create_table('receptionist_faqs',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('answer', sa.Text(), nullable=False),
    sa.Column('position', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['business_id'], ['receptionist_configs.business_id'], name=op.f('fk_receptionist_faqs_business_id_receptionist_configs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_receptionist_faqs'))
    )
    op.create_table('staff_breaks',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('weekday', sa.SmallInteger(), nullable=True),
    sa.Column('starts_at', sa.Time(), nullable=False),
    sa.Column('ends_at', sa.Time(), nullable=False),
    sa.Column('label', sa.String(length=60), server_default='Break', nullable=False),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_staff_breaks_ends_after_starts')),
    sa.CheckConstraint('weekday IS NULL OR weekday BETWEEN 0 AND 6', name=op.f('ck_staff_breaks_weekday_range')),
    sa.ForeignKeyConstraint(['staff_id'], ['staff.id'], name=op.f('fk_staff_breaks_staff_id_staff'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_breaks'))
    )
    op.create_table('staff_invitations',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=False),
    sa.Column('token_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('invited_by_user_id', sa.UUID(), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('accepted_at IS NULL OR revoked_at IS NULL', name=op.f('ck_staff_invitations_not_accepted_and_revoked')),
    sa.CheckConstraint('expires_at > created_at', name=op.f('ck_staff_invitations_expires_after_created')),
    sa.ForeignKeyConstraint(['invited_by_user_id'], ['users.id'], name=op.f('fk_staff_invitations_invited_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['staff_id', 'business_id'], ['staff.id', 'staff.business_id'], name=op.f('fk_staff_invitations_staff_id_staff'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_invitations')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_staff_invitations_token_hash'))
    )
    op.create_table('staff_services',
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['service_id', 'business_id'], ['services.id', 'services.business_id'], name=op.f('fk_staff_services_service_id_services'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['staff_id', 'business_id'], ['staff.id', 'staff.business_id'], name=op.f('fk_staff_services_staff_id_staff'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('staff_id', 'service_id', name=op.f('pk_staff_services'))
    )
    op.create_table('staff_time_off',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_staff_time_off_ends_after_starts')),
    sa.ForeignKeyConstraint(['staff_id', 'business_id'], ['staff.id', 'staff.business_id'], name=op.f('fk_staff_time_off_staff_id_staff'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_staff_time_off'))
    )
    op.create_table('staff_working_hours',
    sa.Column('staff_id', sa.UUID(), nullable=False),
    sa.Column('weekday', sa.SmallInteger(), nullable=False),
    sa.Column('opens_at', sa.Time(), nullable=False),
    sa.Column('closes_at', sa.Time(), nullable=False),
    sa.CheckConstraint('closes_at > opens_at', name=op.f('ck_staff_working_hours_closes_after_opens')),
    sa.CheckConstraint('weekday BETWEEN 0 AND 6', name=op.f('ck_staff_working_hours_weekday_range')),
    sa.ForeignKeyConstraint(['staff_id'], ['staff.id'], name=op.f('fk_staff_working_hours_staff_id_staff'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('staff_id', 'weekday', name=op.f('pk_staff_working_hours'))
    )
    op.create_table('activity_events',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('kind', postgresql.ENUM('BOOKED', 'CANCELLED', 'CANCEL_REQUESTED', 'RESCHEDULED', 'TRANSFERRED', 'ANSWERED', 'CONFIRMED', name='activity_kind', create_type=False), nullable=False),
    sa.Column('actor', postgresql.ENUM('AI', 'RECEPTION', 'OWNER', 'ONLINE', 'STAFF', 'SYSTEM', name='activity_actor', create_type=False), nullable=False),
    sa.Column('actor_user_id', sa.UUID(), nullable=True),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('appointment_id', sa.UUID(), nullable=True),
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], name=op.f('fk_activity_events_actor_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['appointment_id', 'business_id'], ['appointments.id', 'appointments.business_id'], name=op.f('fk_activity_events_appointment_id_appointments')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('fk_activity_events_business_id_businesses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['customer_id', 'business_id'], ['customers.id', 'customers.business_id'], name=op.f('fk_activity_events_customer_id_customers')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_activity_events'))
    )
    op.create_table('cancellation_requests',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.UUID(), nullable=False),
    sa.Column('appointment_id', sa.UUID(), nullable=False),
    sa.Column('channel', postgresql.ENUM('AI_CALL', 'RECEPTION', 'ONLINE', 'OWNER', name='booking_source', create_type=False), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('status', postgresql.ENUM('OPEN', 'APPROVED', 'RETAINED', name='cancellation_status', create_type=False), server_default='OPEN', nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by_user_id', sa.UUID(), nullable=True),
    sa.Column('resolution_note', sa.Text(), nullable=True),
    sa.CheckConstraint("(status = 'OPEN') = (resolved_at IS NULL)", name=op.f('ck_cancellation_requests_resolved_at_matches_status')),
    sa.ForeignKeyConstraint(['appointment_id', 'business_id'], ['appointments.id', 'appointments.business_id'], name=op.f('fk_cancellation_requests_appointment_id_appointments')),
    sa.ForeignKeyConstraint(['resolved_by_user_id'], ['users.id'], name=op.f('fk_cancellation_requests_resolved_by_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cancellation_requests'))
    )
    op.create_table('notification_preferences',
    sa.Column('membership_id', sa.UUID(), nullable=False),
    sa.Column('new_booking', sa.Boolean(), nullable=False),
    sa.Column('cancellation', sa.Boolean(), nullable=False),
    sa.Column('daily_summary', sa.Boolean(), nullable=False),
    sa.Column('channel', postgresql.ENUM('EMAIL', 'WHATSAPP', 'SMS', name='notify_channel', create_type=False), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['membership_id'], ['business_memberships.id'], name=op.f('fk_notification_preferences_membership_id_business_memberships'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('membership_id', name=op.f('pk_notification_preferences'))
    )
    op.create_table('notifications',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('membership_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('href', sa.String(length=255), nullable=True),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['membership_id'], ['business_memberships.id'], name=op.f('fk_notifications_membership_id_business_memberships'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications'))
    )
    op.create_table('user_sessions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('membership_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.CHAR(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ip', postgresql.INET(), nullable=True),
    sa.Column('user_agent', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['membership_id'], ['business_memberships.id'], name=op.f('fk_user_sessions_membership_id_business_memberships'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_sessions')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_user_sessions_token_hash'))
    )
    op.create_index(op.f('ix_idempotency_keys_created_at'), 'idempotency_keys', ['created_at'], unique=False)
    op.create_index('uq_services_business_id_lower_name', 'services', ['business_id', sa.literal_column('lower(name)')], unique=True)
    op.create_index(op.f('ix_staff_business_id'), 'staff', ['business_id'], unique=False)
    op.create_index(op.f('ix_appointments_business_id_starts_at'), 'appointments', ['business_id', 'starts_at'], unique=False)
    op.create_index(op.f('ix_appointments_customer_id_starts_at'), 'appointments', ['customer_id', 'starts_at'], unique=False)
    op.create_index(op.f('ix_appointments_staff_id_starts_at'), 'appointments', ['staff_id', 'starts_at'], unique=False)
    op.create_index(op.f('ix_business_memberships_user_id'), 'business_memberships', ['user_id'], unique=False)
    op.create_index(op.f('ix_receptionist_faqs_business_id_position'), 'receptionist_faqs', ['business_id', 'position'], unique=False)
    op.create_index(op.f('ix_staff_breaks_staff_id'), 'staff_breaks', ['staff_id'], unique=False)
    op.create_index('uq_staff_invitations_live_staff_id', 'staff_invitations', ['staff_id'], unique=True, postgresql_where=sa.text('accepted_at IS NULL AND revoked_at IS NULL'))
    op.create_index(op.f('ix_staff_services_service_id'), 'staff_services', ['service_id'], unique=False)
    op.create_index(op.f('ix_staff_time_off_staff_id_starts_at'), 'staff_time_off', ['staff_id', 'starts_at'], unique=False)
    op.create_index(op.f('ix_activity_events_business_id_created_at'), 'activity_events', ['business_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_cancellation_requests_business_id_status_requested_at'), 'cancellation_requests', ['business_id', 'status', 'requested_at'], unique=False)
    op.create_index('uq_cancellation_requests_open_appointment_id', 'cancellation_requests', ['appointment_id'], unique=True, postgresql_where=sa.text("status = 'OPEN'"))
    op.create_index(op.f('ix_notifications_membership_id_created_at'), 'notifications', ['membership_id', 'created_at'], unique=False)
    op.create_index('ix_notifications_unread_membership_id', 'notifications', ['membership_id'], unique=False, postgresql_where=sa.text('read_at IS NULL'))
    op.create_index(op.f('ix_user_sessions_membership_id'), 'user_sessions', ['membership_id'], unique=False)


def downgrade() -> None:
    op.drop_table('user_sessions')
    op.drop_table('notifications')
    op.drop_table('notification_preferences')
    op.drop_table('cancellation_requests')
    op.drop_table('activity_events')
    op.drop_table('staff_working_hours')
    op.drop_table('staff_time_off')
    op.drop_table('staff_services')
    op.drop_table('staff_invitations')
    op.drop_table('staff_breaks')
    op.drop_table('receptionist_faqs')
    op.drop_table('business_memberships')
    op.drop_table('appointments')
    op.drop_table('subscriptions')
    op.drop_table('staff')
    op.drop_table('services')
    op.drop_table('receptionist_configs')
    op.drop_table('idempotency_keys')
    op.drop_table('customers')
    op.drop_table('business_integrations')
    op.drop_table('business_hours')
    op.drop_table('users')
    op.drop_table('stripe_events')
    op.drop_table('businesses')
    for name, _ in reversed(ENUMS):
        op.execute(f"DROP TYPE {name}")
    # Extensions are left installed; they may be used by other schemas.
