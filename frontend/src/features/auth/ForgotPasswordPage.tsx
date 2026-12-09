import { useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { api, errorMessage } from '../../api';
import { TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';
import { AuthLayout, DemoEmailLink } from './AuthLayout';

const EMAIL = /^\S+@\S+\.\S+$/;

/** Asks for an email and sends a reset link. Same answer whether or not the address has an account. */
export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [sent, setSent] = useState<{ demoLink?: string } | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    if (!EMAIL.test(email.trim())) {
      setFieldError('Enter the email you sign in with.');
      return;
    }
    setFieldError(undefined);
    setError(null);
    setPending(true);
    try {
      const res = await api.auth.forgotPassword(email.trim());
      setSent({ demoLink: res.demoLink });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  if (sent) {
    return (
      <AuthLayout
        title="Check your inbox"
        subtitle={
          <>
            If <strong className="text-ink">{email.trim()}</strong> has a VoxDesk account, we’ve sent it a link to choose a new password. The link
            works for 1 hour.
          </>
        }
        footer={<Link to="/login">Back to sign in</Link>}
      >
        <DemoEmailLink href={sent.demoLink} label="Open the reset link" />
        <p className="type-body-sm text-ink-muted">Nothing arrived after a few minutes? Check your spam folder, or try again.</p>
        <Button onClick={() => setSent(null)}>Send another link</Button>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Forgot your password?"
      subtitle="Enter the email you sign in with and we’ll send you a link to choose a new one."
      footer={
        <>
          Remembered it? <Link to="/login">Sign in</Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error && <Banner tone="danger">{error}</Banner>}
        <TextField label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={fieldError} />
        <Button type="submit" variant="primary" loading={pending}>
          Send reset link
        </Button>
      </form>
    </AuthLayout>
  );
}
