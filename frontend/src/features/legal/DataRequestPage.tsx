import { useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { api, errorMessage, isApiError, type DataRequestKind, type DataRequesterRole } from '../../api';
import { LEGAL } from '../../config/legal';
import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { useMutation } from '../../lib/query';
import { cn } from '../../lib/cn';
import { TextAreaField, TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';
import { EmailLink } from './parts';
import { ConsentField, EMAIL_RE, SentPanel, focusFirstError } from './forms';

const KINDS: { value: DataRequestKind; label: string; body: string }[] = [
  { value: 'DELETE', label: 'Delete my data', body: 'Remove the personal data held about you.' },
  { value: 'ACCESS', label: 'Send me a copy', body: 'Get a copy of the personal data held about you.' },
  { value: 'CORRECT', label: 'Correct my data', body: 'Fix details that are wrong or out of date.' },
];

const ROLES: { value: DataRequesterRole; label: string }[] = [
  { value: 'SALON_CUSTOMER', label: 'I booked with a salon that uses VoxDesk' },
  { value: 'ACCOUNT_HOLDER', label: 'I own a salon account' },
  { value: 'STAFF', label: 'I work at a salon and have a VoxDesk sign-in' },
  { value: 'GUARDIAN', label: 'I am a parent or guardian asking for a child under 18' },
];

function RadioCards<T extends string>({
  legend,
  name,
  value,
  onChange,
  options,
}: {
  legend: string;
  name: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; body?: string }[];
}) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 type-label">{legend}</legend>
      {options.map((o) => (
        <label
          key={o.value}
          className={cn(
            'flex min-h-11 cursor-pointer items-start gap-3 rounded-md border px-4 py-3 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-focus',
            value === o.value ? 'border-brand bg-surface' : 'border-line-strong hover:bg-surface',
          )}
        >
          <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-magenta)] focus-visible:outline-none" />
          <span className="flex flex-col">
            <span className="font-semibold">{o.label}</span>
            {o.body && <span className="type-body-sm text-ink-muted">{o.body}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

export function DataRequestPage() {
  useDocumentTitle('Delete or download your data');
  const formRef = useRef<HTMLFormElement>(null);
  const [kind, setKind] = useState<DataRequestKind>('DELETE');
  const [role, setRole] = useState<DataRequesterRole>('SALON_CUSTOMER');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [salonName, setSalonName] = useState('');
  const [details, setDetails] = useState('');
  const [consent, setConsent] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [reference, setReference] = useState<string | null>(null);
  const isCustomer = role === 'SALON_CUSTOMER' || role === 'GUARDIAN';

  const send = useMutation(() =>
    api.public.dataRequest({
      kind,
      role,
      name: name.trim(),
      email: email.trim(),
      // Optional fields are left out when empty, so nothing extra is stored.
      phone: phone.trim() || undefined,
      salonName: (isCustomer && salonName.trim()) || undefined,
      details: details.trim() || undefined,
      consent: true,
    }),
  );

  async function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!name.trim()) local.name = 'Enter your full name, as the salon or account knows it.';
    if (!EMAIL_RE.test(email.trim())) local.email = 'Enter an email address like name@example.com. We use it to confirm the request is yours.';
    if (phone.trim() && phone.replace(/\D/g, '').length < 10) local.phone = 'Enter the full phone number you booked with, or leave it empty.';
    if (role === 'GUARDIAN' && !details.trim()) local.details = 'Enter your child’s full name so we can find their records.';
    else if (kind === 'CORRECT' && !details.trim()) local.details = 'Tell us which details are wrong and what they should be.';
    if (!consent) local.consent = 'Tick this box so we may use these details to handle your request.';
    setErrors(local);
    if (Object.keys(local).length) return focusFirstError(formRef.current);
    try {
      const res = await send.run();
      if (res) setReference(res.reference);
    } catch (err) {
      if (isApiError(err) && err.fields) {
        setErrors(err.fields);
        focusFirstError(formRef.current);
      }
    }
  }

  const action = kind === 'DELETE' ? 'deletion' : kind === 'ACCESS' ? 'copy of your data' : 'correction';

  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <header className="flex flex-col gap-2">
        <h1 className="type-heading-lg">Delete or download your data</h1>
        <p className="type-body-lg text-ink-muted">
          Ask us to delete, send you a copy of, or correct the personal data {LEGAL.productName} holds about you. It is free. We confirm within {LEGAL.responseTime}{' '}
          and finish within {LEGAL.privacyRequestDays} days.
        </p>
      </header>

      {reference ? (
        <SentPanel title="Request received" reference={reference} onReset={() => { setReference(null); send.reset(); }} resetLabel="Make another request">
          <p>What happens next:</p>
          <ol className="flex list-decimal flex-col gap-1 pl-5">
            <li>
              We email <strong className="font-semibold">{email.trim()}</strong> within {LEGAL.responseTime} to confirm the request is yours.
            </li>
            <li>
              Once you confirm, we complete the {action} within {LEGAL.privacyRequestDays} days and email you when it is done.
            </li>
            {kind === 'DELETE' && <li>Billing records we must keep by law are kept until that period ends, then deleted.</li>}
          </ol>
        </SentPanel>
      ) : (
        <form ref={formRef} onSubmit={submit} noValidate className="flex flex-col gap-6 rounded-lg border border-line bg-raised p-6">
          {send.error !== undefined && !(isApiError(send.error) && send.error.fields) && (
            <Banner tone="danger">
              Your request was not sent: {errorMessage(send.error)} Try again, or email <EmailLink email={LEGAL.privacyEmail} />.
            </Banner>
          )}
          <RadioCards legend="What would you like us to do?" name="kind" value={kind} onChange={setKind} options={KINDS} />
          <RadioCards legend="Which describes you?" name="role" value={role} onChange={setRole} options={ROLES} />
          {role === 'ACCOUNT_HOLDER' && (
            <p className="-mt-3 type-body-sm text-ink-muted">
              Deleting a salon account also deletes its customer records. Cancel any Pro subscription in Settings first, so you are not charged again.
            </p>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              label={role === 'GUARDIAN' ? 'Your full name' : 'Full name'}
              autoComplete="name"
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={errors.name}
            />
            <TextField
              label={role === 'GUARDIAN' ? 'Your email' : 'Email'}
              type="email"
              autoComplete="email"
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              error={errors.email}
            />
          </div>
          {isCustomer && (
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField
                label="Phone used for bookings (optional)"
                type="tel"
                autoComplete="tel"
                maxLength={32}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                error={errors.phone}
                hint="Salons find customers by phone number."
              />
              <TextField label="Salon name (optional)" maxLength={120} value={salonName} onChange={(e) => setSalonName(e.target.value)} hint="Helps if you booked with more than one." />
            </div>
          )}
          <TextAreaField
            label={
              role === 'GUARDIAN'
                ? 'Your child’s full name, and anything else we should know'
                : kind === 'CORRECT'
                  ? 'What needs correcting?'
                  : 'Anything else we should know? (optional)'
            }
            rows={4}
            maxLength={2000}
            value={details}
            onChange={(e) => setDetails(e.target.value)}
            error={errors.details}
          />
          <ConsentField checked={consent} onChange={setConsent} error={errors.consent} purpose="to check who I am and handle this request" />
          <Button type="submit" variant="primary" className="self-start" loading={send.pending}>
            {send.pending ? 'Sending…' : 'Send request'}
          </Button>
        </form>
      )}

      <p className="type-body-sm text-ink-muted">
        Read how we handle data in the <Link to="/privacy">Privacy Policy</Link>. Prefer email? Write to <EmailLink email={LEGAL.privacyEmail} />.
      </p>
    </div>
  );
}
