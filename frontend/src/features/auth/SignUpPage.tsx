import { useState, type FormEvent } from 'react';
import { Link, Navigate } from 'react-router';
import { api, errorMessage, isApiError } from '../../api';
import { useAuth } from './AuthProvider';
import { homePath } from '../../config/navigation';
import { TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';
import { AuthLayout, DemoEmailLink } from './AuthLayout';

const EMAIL = /^\S+@\S+\.\S+$/;

/** Public sign-up: creates the salon and its owner; the dashboard opens after the emailed link. */
export function SignUpPage() {
  const { status, session } = useAuth();
  const [form, setForm] = useState({ businessName: '', name: '', email: '', phone: '', password: '', repeat: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [sent, setSent] = useState<{ email: string; demoLink?: string } | null>(null);

  if (status === 'authenticated' && session) return <Navigate to={homePath(session.user.role)} replace />;

  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    const local: Record<string, string> = {};
    if (!form.businessName.trim()) local.businessName = 'Enter your salon’s name.';
    if (!form.name.trim()) local.name = 'Enter your name.';
    if (!EMAIL.test(form.email.trim())) local.email = 'Enter a valid email address.';
    if (form.password.length < 8) local.password = 'Use at least 8 characters.';
    if (form.password !== form.repeat) local.repeat = 'The passwords do not match.';
    setErrors(local);
    setError(null);
    if (Object.keys(local).length) return;
    setPending(true);
    try {
      const res = await api.auth.signUp({
        businessName: form.businessName.trim(),
        name: form.name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || undefined,
        password: form.password,
      });
      setSent({ email: form.email.trim(), demoLink: res.demoLink });
    } catch (err) {
      if (isApiError(err) && err.fields) setErrors(err.fields);
      else setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  if (sent) return <CheckInbox email={sent.email} demoLink={sent.demoLink} />;

  return (
    <AuthLayout
      title="Create your salon"
      subtitle="Start free with 10 AI receptionist minutes. Choose a plan from Rs 6,999 a month whenever you like."
      footer={
        <>
          Already have an account? <Link to="/login">Sign in</Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error && <Banner tone="danger">{error}</Banner>}
        <TextField label="Salon name" value={form.businessName} onChange={set('businessName')} error={errors.businessName} autoComplete="organization" />
        <TextField label="Your name" value={form.name} onChange={set('name')} error={errors.name} autoComplete="name" />
        <TextField
          label="Email"
          type="email"
          value={form.email}
          onChange={set('email')}
          error={errors.email}
          autoComplete="email"
          hint="We’ll send a link to confirm it."
        />
        <TextField label="Phone (optional)" type="tel" value={form.phone} onChange={set('phone')} error={errors.phone} autoComplete="tel" />
        <TextField
          label="Password"
          type="password"
          value={form.password}
          onChange={set('password')}
          error={errors.password}
          autoComplete="new-password"
          hint="At least 8 characters."
        />
        <TextField label="Repeat password" type="password" value={form.repeat} onChange={set('repeat')} error={errors.repeat} autoComplete="new-password" />
        <Button type="submit" variant="primary" loading={pending}>
          Create salon
        </Button>
      </form>
    </AuthLayout>
  );
}

export function CheckInbox({ email, demoLink }: { email: string; demoLink?: string }) {
  const [state, setState] = useState<{ pending: boolean; note?: string; error?: string; demoLink?: string }>({ pending: false, demoLink });

  async function resend() {
    setState((s) => ({ ...s, pending: true, note: undefined, error: undefined }));
    try {
      const res = await api.auth.resendVerification(email);
      setState({ pending: false, note: 'If that address is waiting for confirmation, a new link is on its way.', demoLink: res.demoLink });
    } catch (err) {
      setState((s) => ({ ...s, pending: false, error: errorMessage(err) }));
    }
  }

  return (
    <AuthLayout
      title="Check your inbox"
      subtitle={
        <>
          We sent a confirmation link to <strong className="text-ink">{email}</strong>. Open it to finish setting up your salon. The link works
          for 24 hours.
        </>
      }
      footer={
        <>
          Confirmed already? <Link to="/login">Sign in</Link>
        </>
      }
    >
      {state.error && <Banner tone="danger">{state.error}</Banner>}
      {state.note && <Banner tone="success">{state.note}</Banner>}
      <DemoEmailLink href={state.demoLink} label="Open the confirmation link" />
      <p className="type-body-sm text-ink-muted">Nothing arrived after a few minutes? Check your spam folder, or send it again.</p>
      <Button loading={state.pending} onClick={resend}>
        Resend confirmation email
      </Button>
    </AuthLayout>
  );
}
