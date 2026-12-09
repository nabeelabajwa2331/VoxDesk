import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { api, errorMessage, isApiError } from '../../api';
import { invalidate, useMutation, useQuery } from '../../lib/query';
import type { Payment, PaymentMethod, PaymentStatus, Subscription } from '../../types/domain';
import { useAuth, useFormat } from '../auth/AuthProvider';
import { Card, CardHeader } from '../../components/ui/Card';
import { Badge, type BadgeTone } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { TextField } from '../../components/ui/Field';
import { Banner, ErrorState, Loading, Spinner } from '../../components/ui/States';
import { useToast } from '../../components/ui/Toast';
import { useBillingRedirect } from './useBilling';

const STATUS: Record<Subscription['status'], { label: string; tone: BadgeTone }> = {
  NONE: { label: 'Free plan', tone: 'neutral' },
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

export function BillingCard() {
  const fmt = useFormat();
  const { refresh } = useAuth();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const returned = params.get('billing');
  const q = useQuery(['billing'], () => api.billing.subscription(), []);
  const billing = useBillingRedirect();
  const [waiting, setWaiting] = useState(returned === 'success');
  const [bankOpen, setBankOpen] = useState(false);
  const polls = useRef(0);

  const sub = q.data;
  const isPro = sub?.plan === 'PRO';
  const pending = sub?.pendingPayment;

  useEffect(() => {
    if (location.hash === '#billing') document.getElementById('billing')?.scrollIntoView({ block: 'start' });
  }, [location.hash]);

  // Back from Safepay: the plan changes only once Safepay has confirmed the payment to the
  // backend, so poll for a short while instead of trusting the redirect.
  useEffect(() => {
    if (!waiting) return;
    if (isPro) {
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
  }, [waiting, isPro, sub, refresh]);

  // While a transfer is under review, check back now and then so approval shows up.
  const pendingId = pending?.id;
  useEffect(() => {
    if (!pendingId) return;
    const t = setInterval(() => invalidate('billing'), PENDING_POLL_MS);
    return () => clearInterval(t);
  }, [pendingId]);

  // A transfer approved while the page is open: refresh the session's plan too.
  const wasPro = useRef<boolean | undefined>(undefined);
  useEffect(() => {
    if (wasPro.current === false && isPro) {
      refresh().catch(() => undefined);
      invalidate('services');
    }
    if (sub) wasPro.current = isPro;
  }, [isPro, sub, refresh]);

  const dismiss = () => {
    const next = new URLSearchParams(params);
    next.delete('billing');
    next.delete('session_id');
    next.delete('tracker');
    setParams(next, { replace: true });
  };

  return (
    <Card id="billing">
      <CardHeader
        title="Plan and billing"
        description="Pay by card through Safepay or by bank transfer. VoxDesk never sees your card details."
      />
      <div className="flex flex-col gap-4 px-6 pb-6">
        {returned === 'success' && (
          <Banner tone={isPro ? 'success' : 'warning'}>
            {isPro ? (
              'Payment confirmed. You are on the Pro plan.'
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
          <Loading rows={2} />
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="type-heading-sm">{isPro ? 'Pro' : 'Free'}</p>
                <p className="text-ink-muted">{sub.priceLabel ?? 'Rs 4,999 / month'}</p>
              </div>
              <Badge tone={STATUS[sub.status].tone}>{STATUS[sub.status].label}</Badge>
            </div>
            {isPro && sub.currentPeriodEnd && (
              <p className="type-body-sm text-ink-muted">
                {sub.autoRenew
                  ? `Renews on ${fmt.date(sub.currentPeriodEnd)}.`
                  : `Pro is paid until ${fmt.date(sub.currentPeriodEnd)}. Renew before then to keep Pro features; an early payment adds a month to the end.`}
              </p>
            )}
            {sub.status === 'PAST_DUE' && (
              <Banner tone="danger">Your paid Pro period has ended. Renew in the next few days to keep Pro features.</Banner>
            )}
            {!isPro && <p className="text-ink-muted">Pro adds services and pricing management. Everything else stays available on Free.</p>}

            {pending ? (
              <Banner tone="warning">
                Bank transfer under review: {rupees(pending.amount)}, reference {pending.transactionReference}. The VoxDesk team checks it against
                our bank statement, usually within one working day. You&apos;ll get a notification once it&apos;s confirmed.
              </Banner>
            ) : (
              <div className="flex flex-wrap gap-3">
                <Button
                  variant="primary"
                  loading={billing.pending === 'checkout'}
                  disabled={!!billing.pending || waiting}
                  onClick={() => billing.startCheckout()}
                >
                  {isPro ? 'Renew by card' : 'Upgrade by card'}
                </Button>
                <Button disabled={!!billing.pending || waiting} aria-expanded={bankOpen} onClick={() => setBankOpen((o) => !o)}>
                  Pay by bank transfer
                </Button>
                {returned && (
                  <Button variant="ghost" onClick={dismiss}>
                    Dismiss
                  </Button>
                )}
              </div>
            )}

            {bankOpen && !pending && <BankTransferPanel onSubmitted={() => setBankOpen(false)} />}
            <PaymentHistory />
          </>
        )}
      </div>
    </Card>
  );
}

function BankTransferPanel({ onSubmitted }: { onSubmitted: () => void }) {
  const toast = useToast();
  const details = useQuery(['billing-bank'], () => api.billing.bankDetails(), []);
  const today = new Date().toISOString().slice(0, 10);
  const [reference, setReference] = useState('');
  const [paidOn, setPaidOn] = useState(today);
  const [payerName, setPayerName] = useState('');
  const [payerBank, setPayerBank] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const send = useMutation(
    () => api.billing.submitBankTransfer({ transactionReference: reference, paidOn, payerName, payerBank }),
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
    <div className="flex flex-col gap-4 border-t border-line pt-4">
      <h3 className="font-semibold">Pay by bank transfer</h3>
      <ol className="m-0 flex list-decimal flex-col gap-1 pl-5 text-ink-muted">
        <li>
          Transfer exactly <strong className="text-ink">{rupees(d.amount)}</strong> to the account below.
        </li>
        <li>
          Write <strong className="text-ink">{d.reference}</strong> in the transfer description.
        </li>
        <li>Enter your bank’s transaction ID below. Pro starts once we find the payment on our bank statement.</li>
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
        <dd className="m-0">{rupees(d.amount)}</dd>
        <dt className="type-label text-ink-muted">Reference</dt>
        <dd className="m-0 font-mono">{d.reference}</dd>
      </dl>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {send.error !== undefined && !(isApiError(send.error) && send.error.fields) && <Banner tone="danger">{errorMessage(send.error)}</Banner>}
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
                {rupees(p.amount)} · {METHOD[p.method]}
              </p>
              <p className="m-0 type-body-sm text-ink-muted">
                {fmt.date(p.createdAt)}
                {p.transactionReference && ` · Ref ${p.transactionReference}`}
                {p.status === 'SUCCEEDED' && p.periodEnd && ` · Pro until ${fmt.date(p.periodEnd)}`}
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
