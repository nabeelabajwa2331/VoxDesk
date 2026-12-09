import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api, errorMessage } from '../../api';
import { useAuth } from './AuthProvider';
import { homePath } from '../../config/navigation';
import { TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner, Spinner } from '../../components/ui/States';
import { AuthLayout, DemoEmailLink } from './AuthLayout';

/** Opened from the confirmation email: confirms the address and signs the owner in. */
export function VerifyEmailPage() {
  const { token = '' } = useParams();
  const { adoptSession } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // the link works once; don't send it twice in dev StrictMode
    started.current = true;
    api.auth.verifyEmail(token).then(
      (s) => {
        adoptSession(s);
        navigate(homePath(s.user.role), { replace: true });
      },
      (err: unknown) => setError(errorMessage(err)),
    );
  }, [token, adoptSession, navigate]);

  if (!error) {
    return (
      <AuthLayout title="Confirming your email">
        <p className="flex items-center gap-2 text-ink-muted">
          <Spinner size={16} /> One moment…
        </p>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout
      title="This link didn’t work"
      footer={
        <>
          Already confirmed? <Link to="/login">Sign in</Link>
        </>
      }
    >
      <Banner tone="danger">{error}</Banner>
      <ResendForm />
    </AuthLayout>
  );
}

function ResendForm() {
  const [email, setEmail] = useState('');
  const [state, setState] = useState<{ pending: boolean; note?: string; error?: string; demoLink?: string }>({ pending: false });

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    setState({ pending: true });
    try {
      const res = await api.auth.resendVerification(email.trim());
      setState({ pending: false, note: 'If that address is waiting for confirmation, a new link is on its way.', demoLink: res.demoLink });
    } catch (err) {
      setState({ pending: false, error: errorMessage(err) });
    }
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <p className="text-ink-muted">Confirmation links work once and expire after 24 hours. Get a new one:</p>
      {state.error && <Banner tone="danger">{state.error}</Banner>}
      {state.note && <Banner tone="success">{state.note}</Banner>}
      <DemoEmailLink href={state.demoLink} label="Open the new confirmation link" />
      <TextField label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <Button type="submit" loading={state.pending}>
        Send a new link
      </Button>
    </form>
  );
}
