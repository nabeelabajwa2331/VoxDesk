import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { api, errorMessage, isApiError } from '../../api';
import { invalidate, useMutation, useQuery } from '../../lib/query';
import type { MinutesBalance, PaidPlan, Payment, PaymentMethod, PaymentStatus, Plans, Subscription } from '../../types/domain';
import { useAuth, useFormat } from '../auth/AuthProvider';
import { Card, CardHeader } from '../../components/ui/Card';
import { Badge, type BadgeTone } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { TextField } from '../../components/ui/Field';
import { Banner, ErrorState, Loading, Spinner } from '../../components/ui/States';
import { useToast } from '../../components/ui/Toast';
import { cn } from '../../lib/cn';
import { PLAN_NAMES } from './plans';
import { useBillingRedirect } from './useBilling';

const STATUS: Record<Subscription['status'], { label: string; tone: BadgeTone }> = {
  NONE: { label: 'Free', tone: 'neutral' },
  ACTIVE: { label: 'Active', tone: 'success' },
  TRIALING: { label: 'Trial', tone: 'success' },
  PAST_DUE: { label: 'Payment overdue', tone: 'danger' },
  CANCELED: { label: 'Ended', tone: 'neutral' },
  INCOMPLETE: { label: 'Payment incomplete', tone: 'warning' },
};

const PAYMENT_STATUS: Record<PaymentStatus, { label: string; tone: BadgeTone }> = {
  CREATED: { label: 'Not completed', tone: 'neutral' },
  PENDING_REVIEW: { label: 'Under review', tone: 'warning' },
  SUCCEEDED: { label: 'Paid', tone: 'success' },
  FAILED: { label: 'Failed', tone: 'danger' },
  REJECTED: { label: 'Not confirmed', tone: 'danger' },
  EXPIRED: { label: 'Not completed', tone: 'neutral' },
};

const METHOD: Record<PaymentMethod, string> = {
  SAFEPAY_CARD: 'Card (Safepay)',
  SAFEPAY_RECURRING: 'Card, auto-renew (Safepay)',
  BANK_TRANSFER: 'Bank transfer',
};


const POLL_MS = 3000;
const POLL_LIMIT = 20;
const PENDING_POLL_MS = 15000;

const rupees = (amount: number) => `Rs ${amount.toLocaleString('en-PK', { maximumFractionDigits: 2 })}`;

/** What the owner is about to pay for. */
type Item = { purpose: 'PLAN'; plan: PaidPlan } | { purpose: 'MINUTES'; minutes: number };

function itemLabel(item: Item): string {
  return item.purpose === 'PLAN' ? `${PLAN_NAMES[item.plan]} plan, 1 month` : `${item.minutes.toLocaleString('en-PK')} extra minutes`;
}

function itemPrice(item: Item, plans: Plans): number {
  if (item.purpose === 'MINUTES') return item.minutes * plans.extraMinutePrice;
  return plans.plans.find((p) => p.plan === item.plan)?.price ?? 0;
}

export function paymentLabel(p: Payment): string {
  if (p.purpose === 'MINUTES' && p.minutes) return `${p.minutes.toLocaleString('en-PK')} extra minutes`;
  return `${PLAN_NAMES[p.plan ?? 'PRO']} plan`;
}

export function BillingCard() {
  const fmt = useFormat();
  const { refresh } = useAuth();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const returned = params.get('billing');
  const q = useQuery(['billing'], () => api.billing.subscription(), []);
  const plans = useQuery(['billing-plans'], () => api.billing.plans(), []);
  const billing = useBillingRedirect();
  const [waiting, setWaiting] = useState(returned === 'success');
  const [buying, setBuying] = useState<Item | null>(null);
  const polls = useRef(0);

  const sub = q.data;
  const isPaid = !!sub && sub.plan !== 'FREE';
  const pending = sub?.pendingPayment;

  useEffect(() => {
    if (location.hash === '#billing') document.getElementById('billing')?.scrollIntoView({ block: 'start' });
  }, [location.hash]);

  // Back from Safepay: the plan changes only once Safepay has confirmed the payment to the
  // backend, so poll for a short while instead of trusting the redirect.
  useEffect(() => {
    if (!waiting) return;
    if (isPaid) {
      refresh().catch(() => undefined);
      invalidate('services');
      const t = setTimeout(() => setWaiting(false), 0);
      return () => clearTimeout(t);
    }
    if (polls.current >= POLL_LIMIT) {
      const t = setTimeout(() => setWaiting(false), 0);
      return () => clearTimeout(t);
    }
    const t = setTimeout(() => {
      polls.current += 1;
      invalidate('billing');
    }, POLL_MS);
    return () => clearTimeout(t);
  }, [waiting, isPaid, sub, refresh]);

  // While a transfer is under review, check back now and then so approval shows up.
  const pendingId = pending?.id;
  useEffect(() => {
    if (!pendingId) return;
    const t = setInterval(() => invalidate('billing'), PENDING_POLL_MS);
    return () => clearInterval(t);
  }, [pendingId]);

  // A plan approved while the page is open: refresh the session's plan too.
  const wasPaid = useRef<boolean | undefined>(undefined);
  useEffect(() => {
    if (wasPaid.current === false && isPaid) {
      refresh().catch(() => undefined);
      invalidate('services');
    }
    if (sub) wasPaid.current = isPaid;
  }, [isPaid, sub, refresh]);

  const dismiss = () => {
    const next = new URLSearchParams(params);
    next.delete('billing');
    next.delete('session_id');
    next.delete('tracker');
    setParams(next, { replace: true });
  };

  const choose = (item: Item) => {
    setBuying(item);
    setTimeout(() => document.getElementById('billing-pay')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 0);
  };

  return (
    <Card id="billing">
      <CardHeader
        title="Plan and AI minutes"
        description="Each plan includes AI receptionist minutes every month. Extra minutes never expire. VoxDesk never sees your card details."
      />
      <div className="flex flex-col gap-5 px-6 pb-6">
        {returned === 'success' && (
          <Banner tone={isPaid ? 'success' : 'warning'}>
            {isPaid ? (
              `Payment confirmed. You are on the ${PLAN_NAMES[sub!.plan]} plan.`
            ) : waiting ? (
              <span className="flex items-center gap-2">
                <Spinner size={16} /> Waiting for Safepay to confirm your payment. This usually takes a few seconds.
              </span>
            ) : (
              'Safepay has not confirmed the payment yet. Refresh this page in a minute, or contact us if it does not update.'
            )}
          </Banner>
        )}
        {returned === 'cancelled' && <Banner tone="warning">Payment was cancelled. Nothing was charged.</Banner>}
        {billing.error !== undefined && <Banner tone="danger">{errorMessage(billing.error)}</Banner>}

        {q.error && !sub ? (
          <ErrorState error={q.error} onRetry={q.reload} />
        ) : !sub ? (
          <Loading rows={3} />
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="type-heading-sm">{PLAN_NAMES[sub.plan]} plan</p>
                {isPaid && sub.priceLabel && <p className="text-ink-muted">{sub.priceLabel}</p>}
              </div>
              <Badge tone={STATUS[sub.status].tone}>{STATUS[sub.status].label}</Badge>
            </div>
            {isPaid && sub.currentPeriodEnd && (
              <p className="type-body-sm text-ink-muted">
                {sub.autoRenew
                  ? `Renews on ${fmt.date(sub.currentPeriodEnd)}.`
                  : `Paid until ${fmt.date(sub.currentPeriodEnd)}. Paying early adds a month to the end.`}
                {sub.nextPlan && ` Your ${PLAN_NAMES[sub.nextPlan]} plan starts when this period ends.`}
              </p>
            )}
            {sub.status === 'PAST_DUE' && (
              <Banner tone="danger">Your paid period has ended. Renew in the next few days to keep your minutes and paid features.</Banner>
            )}

            <MinutesMeter minutes={sub.minutes} />

            {pending && (
              <Banner tone="warning">
                Bank transfer under review: {paymentLabel(pending)}, {rupees(pending.amount)}, reference {pending.transactionReference}. The VoxDesk
                team checks it against our bank statement, usually within one working day. You&apos;ll get a notification once it&apos;s confirmed.
              </Banner>
            )}

            {plans.error && !plans.data ? (
              <ErrorState error={plans.error} onRetry={plans.reload} />
            ) : !plans.data ? (
              <Loading rows={2} />
            ) : (
              <>
                <PlanPicker
                  plans={plans.data}
                  current={sub.plan}
                  disabled={!!pending || !!billing.pending || waiting}
                  selected={buying?.purpose === 'PLAN' ? buying.plan : undefined}
                  onChoose={(plan) => choose({ purpose: 'PLAN', plan })}
                />
                <ExtraMinutes plans={plans.data} disabled={!!pending || waiting} onBuy={(minutes) => choose({ purpose: 'MINUTES', minutes })} />
                {buying && !pending && (
                  <div id="billing-pay" className="flex flex-col gap-4 border-t border-line pt-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <p className="m-0">
                        <span className="font-semibold">{itemLabel(buying)}</span> · {rupees(itemPrice(buying, plans.data))}
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {buying.purpose === 'PLAN' && (
                          <Button
                            loading={billing.pending === 'checkout'}
                            disabled={!!billing.pending || waiting}
                            onClick={() => billing.startCheckout(buying.plan)}
                          >
                            Pay by card
                          </Button>
                        )}
                        <Button variant="ghost" onClick={() => setBuying(null)}>
                          Cancel
                        </Button>
                      </div>
                    </div>
                    <BankTransferPanel item={buying} amount={itemPrice(buying, plans.data)} onSubmitted={() => setBuying(null)} />
                  </div>
                )}
              </>
            )}
            {returned && (
              <Button variant="ghost" className="self-start" onClick={dismiss}>
                Dismiss
              </Button>
            )}
            <PaymentHistory />
          </>
        )}
      </div>
    </Card>
  );
}

export function MinutesMeter({ minutes }: { minutes: MinutesBalance }) {
  const fmt = useFormat();
  const share = minutes.included ? Math.min(1, minutes.used / minutes.included) : 0;
  return (
    <section aria-label="AI receptionist minutes" className="flex flex-col gap-2 rounded-md border border-line bg-surface p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="m-0 font-semibold">AI receptionist minutes</h3>
        <p className="m-0 type-heading-sm">
          {minutes.remaining.toLocaleString('en-PK')} <span className="type-body-sm text-ink-muted">minutes left</span>
        </p>
      </div>
      {minutes.included > 0 && (
        <>
          <span
            role="meter"
            aria-valuemin={0}
            aria-valuemax={minutes.included}
            aria-valuenow={minutes.used}
            aria-label="Plan minutes used"
            className="h-2 overflow-hidden rounded-full bg-raised ring-1 ring-inset ring-line"
          >
            <span className={cn('block h-full rounded-full', share >= 0.8 ? 'bg-danger-fg' : 'bg-brand')} style={{ width: `${Math.round(share * 100)}%` }} />
          </span>
          <p className="m-0 type-body-sm text-ink-muted">
            {minutes.used.toLocaleString('en-PK')} of {minutes.included.toLocaleString('en-PK')} plan minutes used
            {minutes.periodEnd && `, resets ${fmt.date(minutes.periodEnd)}`}.
          </p>
        </>
      )}
      <p className="m-0 type-body-sm text-ink-muted">
        {minutes.extraLeft.toLocaleString('en-PK')} extra minutes{minutes.included > 0 ? ', used after the plan minutes' : ''}. They never expire.
      </p>
      {minutes.messageOnly && (
        <Banner tone="danger">
          You&apos;re out of minutes, so the AI receptionist only takes messages and keeps calls short. Choose a plan or buy extra minutes to
          turn booking back on.
        </Banner>
      )}
    </section>
  );
}

function PlanPicker({
  plans,
  current,
  selected,
  disabled,
  onChoose,
}: {
  plans: Plans;
  current: Subscription['plan'];
  selected?: PaidPlan;
  disabled: boolean;
  onChoose: (plan: PaidPlan) => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="m-0 font-semibold">Monthly plans</h3>
      <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-3">
        {plans.plans.map((p) => {
          const isCurrent = p.plan === current;
          return (
            <li
              key={p.plan}
              className={cn('flex flex-col gap-2 rounded-md border p-4', selected === p.plan ? 'border-brand ring-1 ring-brand' : 'border-line')}
            >
              <div className="flex items-center justify-between gap-2">
                <p className="m-0 font-semibold">{p.name}</p>
                {isCurrent && <Badge tone="success">Current</Badge>}
              </div>
              <p className="m-0">
                <span className="type-heading-sm">{rupees(p.price)}</span> <span className="type-body-sm text-ink-muted">/ month</span>
              </p>
              <p className="m-0 type-body-sm text-ink-muted">{p.minutes.toLocaleString('en-PK')} AI minutes a month</p>
              <Button variant={isCurrent ? 'outline' : 'primary'} size="sm" className="mt-auto" disabled={disabled} onClick={() => onChoose(p.plan)}>
                {isCurrent ? 'Renew' : `Choose ${p.name}`}
              </Button>
            </li>
          );
        })}
      </ul>
      <p className="m-0 type-body-sm text-ink-muted">
        Any plan unlocks services and pricing. A new plan bought during a paid month starts when that month ends.
      </p>
    </div>
  );
}

function ExtraMinutes({ plans, disabled, onBuy }: { plans: Plans; disabled: boolean; onBuy: (minutes: number) => void }) {
  const [value, setValue] = useState(String(Math.max(plans.minExtraMinutes, 100)));
  const [error, setError] = useState<string>();
  const n = Number(value);
  const valid = Number.isInteger(n) && n >= plans.minExtraMinutes && n <= plans.maxExtraMinutes;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!valid) {
      setError(`Enter between ${plans.minExtraMinutes} and ${plans.maxExtraMinutes.toLocaleString('en-PK')} minutes.`);
      return;
    }
    setError(undefined);
    onBuy(n);
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-2 border-t border-line pt-4">
      <h3 className="m-0 font-semibold">Extra minutes</h3>
      <p className="m-0 type-body-sm text-ink-muted">
        {rupees(plans.extraMinutePrice)} a minute. Buy as many as you need; they&apos;re used after your plan minutes and never expire.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <TextField
          label="Minutes"
          type="number"
          inputMode="numeric"
          min={plans.minExtraMinutes}
          max={plans.maxExtraMinutes}
          step={10}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          error={error}
          className="w-36"
        />
        <p className="m-0 mb-3 type-body">Total {valid ? rupees(n * plans.extraMinutePrice) : '–'}</p>
        <Button type="submit" className="mb-1" disabled={disabled}>
          Buy extra minutes
        </Button>
      </div>
    </form>
  );
}

function BankTransferPanel({ item, amount, onSubmitted }: { item: Item; amount: number; onSubmitted: () => void }) {
  const toast = useToast();
  const details = useQuery(['billing-bank'], () => api.billing.bankDetails(), []);
  const today = new Date().toISOString().slice(0, 10);
  const [reference, setReference] = useState('');
  const [paidOn, setPaidOn] = useState(today);
  const [payerName, setPayerName] = useState('');
  const [payerBank, setPayerBank] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const send = useMutation(
    () =>
      api.billing.submitBankTransfer({
        ...(item.purpose === 'PLAN' ? { purpose: 'PLAN', plan: item.plan } : { purpose: 'MINUTES', minutes: item.minutes }),
        transactionReference: reference,
        paidOn,
        payerName,
        payerBank,
      }),
    { invalidates: ['billing'] },
  );

  async function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!reference.trim()) local.transactionReference = 'Enter the transaction ID / reference from your bank.';
    if (!paidOn) local.paidOn = 'Enter the date you made the transfer.';
    if (!payerName.trim()) local.payerName = 'Enter the account holder’s name.';
    if (!payerBank.trim()) local.payerBank = 'Enter the bank you paid from.';
    setErrors(local);
    if (Object.keys(local).length) return;
    try {
      await send.run();
      toast.success('Transfer submitted', 'We’ll confirm it once it shows on our bank statement.');
      onSubmitted();
    } catch (err) {
      if (isApiError(err) && err.fields) setErrors(err.fields);
    }
  }

  if (details.error && !details.data) return <ErrorState error={details.error} onRetry={details.reload} />;
  if (!details.data) return <Loading rows={3} />;
  const d = details.data;

  return (
    <div className="flex flex-col gap-4">
      <h3 className="m-0 font-semibold">Pay by bank transfer</h3>
      <ol className="m-0 flex list-decimal flex-col gap-1 pl-5 text-ink-muted">
        <li>
          Transfer exactly <strong className="text-ink">{rupees(amount)}</strong> to the account below.
        </li>
        <li>
          Write <strong className="text-ink">{d.reference}</strong> in the transfer description.
        </li>
        <li>
          Enter your bank’s transaction ID below. {item.purpose === 'PLAN' ? 'Your plan starts' : 'The minutes are added'} once we find the payment on
          our bank statement.
        </li>
      </ol>
      <dl className="m-0 grid grid-cols-[130px_1fr] gap-y-2 rounded-md border border-line bg-surface p-4">
        <dt className="type-label text-ink-muted">Account title</dt>
        <dd className="m-0">{d.accountTitle}</dd>
        {d.bankName && (
          <>
            <dt className="type-label text-ink-muted">Bank</dt>
            <dd className="m-0">{d.bankName}</dd>
          </>
        )}
        {d.iban && (
          <>
            <dt className="type-label text-ink-muted">IBAN</dt>
            <dd className="m-0 break-all font-mono">{d.iban}</dd>
          </>
        )}
        {d.accountNumber && (
          <>
            <dt className="type-label text-ink-muted">Account no.</dt>
            <dd className="m-0 break-all font-mono">{d.accountNumber}</dd>
          </>
        )}
        <dt className="type-label text-ink-muted">Amount</dt>
        <dd className="m-0">{rupees(amount)}</dd>
        <dt className="type-label text-ink-muted">Reference</dt>
        <dd className="m-0 font-mono">{d.reference}</dd>
      </dl>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {send.error !== undefined && !(isApiError(send.error) && send.error.fields) && <Banner tone="danger">{errorMessage(send.error)}</Banner>}
        {errors.request && <Banner tone="danger">{errors.request}</Banner>}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            label="Transaction ID / reference"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            error={errors.transactionReference}
            hint="As shown on your bank receipt or app."
            autoComplete="off"
          />
          <TextField label="Date of transfer" type="date" max={today} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} error={errors.paidOn} />
          <TextField label="Paid from (account holder)" value={payerName} onChange={(e) => setPayerName(e.target.value)} error={errors.payerName} autoComplete="name" />
          <TextField label="Paid from (bank)" value={payerBank} onChange={(e) => setPayerBank(e.target.value)} error={errors.payerBank} />
        </div>
        <p className="type-body-sm text-ink-muted">
          We confirm every transfer against our bank statement. Screenshots aren’t accepted as proof of payment.
        </p>
        <Button type="submit" variant="primary" className="self-start" loading={send.pending}>
          Submit transfer
        </Button>
      </form>
    </div>
  );
}

function PaymentHistory() {
  const fmt = useFormat();
  const q = useQuery(['billing'], () => api.billing.payments(), []);
  const shown = (q.data ?? []).filter((p) => p.status !== 'CREATED' && p.status !== 'EXPIRED');
  if (!shown.length) return null;

  return (
    <div className="flex flex-col gap-2 border-t border-line pt-4">
      <h3 className="font-semibold">Payment history</h3>
      <ul className="m-0 flex list-none flex-col p-0">
        {shown.map((p: Payment) => (
          <li key={p.id} className="flex flex-wrap items-start justify-between gap-3 border-t border-line py-3 first:border-t-0">
            <div className="min-w-0">
              <p className="m-0">
                {paymentLabel(p)} · {rupees(p.amount)} · {METHOD[p.method]}
              </p>
              <p className="m-0 type-body-sm text-ink-muted">
                {fmt.date(p.createdAt)}
                {p.transactionReference && ` · Ref ${p.transactionReference}`}
                {p.status === 'SUCCEEDED' && p.periodStart && p.periodEnd && ` · ${fmt.date(p.periodStart)} to ${fmt.date(p.periodEnd)}`}
              </p>
              {p.reason && <p className="m-0 type-body-sm text-danger-fg">{p.reason}</p>}
            </div>
            <Badge tone={PAYMENT_STATUS[p.status].tone}>{PAYMENT_STATUS[p.status].label}</Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}
