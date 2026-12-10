import { useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { api, errorMessage, isApiError, type ContactTopic } from '../../api';
import { LEGAL, isPlaceholder } from '../../config/legal';
import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { useMutation } from '../../lib/query';
import { CheckField, SelectField, TextAreaField, TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';
import { CopyButton } from '../../components/ui/CopyButton';
import { Clock, Mail } from '../../components/icons';
import { EmailLink, Fill } from './parts';
import { ConsentField, EMAIL_RE, SentPanel, focusFirstError } from './forms';

const TOPICS: { value: ContactTopic; label: string }[] = [
  { value: 'QUESTION', label: 'A question about VoxDesk' },
  { value: 'BILLING', label: 'Billing or a refund' },
  { value: 'PRIVACY', label: 'Privacy or my data' },
  { value: 'OTHER', label: 'Something else' },
];

const MAX_MESSAGE = 2000;

export function ContactPage() {
  useDocumentTitle('Contact us');
  const formRef = useRef<HTMLFormElement>(null);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [topic, setTopic] = useState<ContactTopic>('QUESTION');
  const [message, setMessage] = useState('');
  const [adult, setAdult] = useState(false);
  const [consent, setConsent] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [reference, setReference] = useState<string | null>(null);
  const send = useMutation(() => api.public.contact({ name: name.trim(), email: email.trim(), topic, message: message.trim(), adult: true, consent: true }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!name.trim()) local.name = 'Enter your name so we know who to reply to.';
    if (!EMAIL_RE.test(email.trim())) local.email = 'Enter an email address like name@example.com. We reply to it.';
    if (message.trim().length < 10) local.message = 'Tell us a little more: at least 10 characters.';
    if (!adult) local.adult = 'You must be 18 or older to contact us. Under 18? Ask a parent or guardian to write to us for you.';
    if (!consent) local.consent = 'Tick this box so we may use your details to reply. We cannot send your message without it.';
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

  function reset() {
    setReference(null);
    setMessage('');
    setTopic('QUESTION');
    send.reset();
  }

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex max-w-2xl flex-col gap-6">
        <header className="flex flex-col gap-2">
          <h1 className="type-heading-lg">Contact us</h1>
          <p className="type-body-lg text-ink-muted">Questions, billing, refunds or privacy: a person reads every message and replies within {LEGAL.responseTime}.</p>
        </header>

        {reference ? (
          <SentPanel title="Message sent" reference={reference} onReset={reset} resetLabel="Send another message">
            <p>
              We will reply to <strong className="font-semibold">{email.trim()}</strong> within {LEGAL.responseTime}. Keep your reference in case you need to follow up.
            </p>
          </SentPanel>
        ) : (
          <form ref={formRef} onSubmit={submit} noValidate className="flex flex-col gap-5 rounded-lg border border-line bg-raised p-6">
            <p className="type-body-sm text-ink-muted">All fields are required. We only ask for what we need to reply.</p>
            {send.error !== undefined && !(isApiError(send.error) && send.error.fields) && (
              <Banner tone="danger">
                Your message was not sent: {errorMessage(send.error)} Try again, or email <EmailLink email={LEGAL.supportEmail} />.
              </Banner>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField label="Your name" autoComplete="name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
              <TextField label="Email" type="email" autoComplete="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
            </div>
            <SelectField label="What is it about?" value={topic} onChange={(e) => setTopic(e.target.value as ContactTopic)}>
              {TOPICS.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </SelectField>
            {topic === 'PRIVACY' && (
              <p className="-mt-2 type-body-sm text-ink-muted">
                To delete, download or correct your data, the <Link to="/data-request">data request form</Link> is quicker.
              </p>
            )}
            <TextAreaField
              label="Message"
              rows={6}
              maxLength={MAX_MESSAGE}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              error={errors.message}
              hint={`${message.length} of ${MAX_MESSAGE} characters. Please do not include card numbers or passwords.`}
            />
            <div className="flex flex-col">
              <CheckField checked={adult} onChange={(e) => setAdult(e.target.checked)} error={errors.adult} label="I am 18 or older." />
              <ConsentField checked={consent} onChange={setConsent} error={errors.consent} purpose="to reply to this message" />
            </div>
            <Button type="submit" variant="primary" className="self-start" loading={send.pending}>
              {send.pending ? 'Sending…' : 'Send message'}
            </Button>
          </form>
        )}
      </div>

      <aside aria-label="Other ways to reach us" className="flex flex-col gap-4 lg:pt-24">
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-raised p-6">
          <h2 className="flex items-center gap-2 type-heading-sm">
            <Mail size={20} strokeWidth={1.75} aria-hidden="true" /> Email
          </h2>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <EmailLink email={LEGAL.supportEmail} />
            {!isPlaceholder(LEGAL.supportEmail) && <CopyButton value={LEGAL.supportEmail} label={`Copy email ${LEGAL.supportEmail}`} />}
          </div>
          <p className="type-body-sm text-ink-muted">
            Privacy questions: <EmailLink email={LEGAL.privacyEmail} />
          </p>
        </div>
        <div className="flex flex-col gap-2 rounded-lg border border-line bg-raised p-6">
          <h2 className="flex items-center gap-2 type-heading-sm">
            <Clock size={20} strokeWidth={1.75} aria-hidden="true" /> Response time
          </h2>
          <p>We reply to every message within {LEGAL.responseTime}.</p>
          <p className="type-body-sm text-ink-muted">
            Privacy requests are completed within {LEGAL.privacyRequestDays} days.
          </p>
        </div>
        <div className="flex flex-col gap-2 rounded-lg border border-line bg-raised p-6">
          <h2 className="type-heading-sm">Postal address</h2>
          <address className="not-italic">
            <Fill value={LEGAL.companyLegalName} />
            <br />
            <Fill value={LEGAL.registeredAddress} />
          </address>
        </div>
      </aside>
    </div>
  );
}
