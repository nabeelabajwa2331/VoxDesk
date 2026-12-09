import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api, errorMessage, isApiError } from '../../api';
import { useAuth } from './AuthProvider';
import { homePath } from '../../config/navigation';
import { TextField } from '../../components/ui/Field';
import { Button, ButtonLink } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';
import { AuthLayout } from './AuthLayout';

/** Opened from the reset email: choose a new password, then you're signed in (and signed out elsewhere). */
export function ResetPasswordPage() {
  const { token = '' } = useParams();
  const { adoptSession } = useAuth();
  const navigate = useNavigate();
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(undefined);
  const [pending, setPending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    const local: Record<string, string> = {};
    if (password.length < 8) local.password = 'Use at least 8 characters.';
    if (password !== repeat) local.repeat = 'The passwords do not match.';
    setErrors(local);
    setError(undefined);
    if (Object.keys(local).length) return;
    setPending(true);
    try {
      const s = await api.auth.resetPassword(token, password);
      adoptSession(s);
      navigate(homePath(s.user.role), { replace: true });
    } catch (err) {
      if (isApiError(err) && err.fields) setErrors(err.fields);
      else setError(err);
      setPending(false);
    }
  }

  if (isApiError(error, 'INVALID_LINK')) {
    return (
      <AuthLayout title="This link didn’t work" footer={<Link to="/login">Back to sign in</Link>}>
        <Banner tone="danger">{errorMessage(error)}</Banner>
        <p className="text-ink-muted">Reset links work once and expire after 1 hour.</p>
        <ButtonLink to="/forgot-password" variant="primary">
          Get a new link
        </ButtonLink>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Choose a new password" subtitle="You’ll be signed out on every other device.">
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error !== undefined && <Banner tone="danger">{errorMessage(error)}</Banner>}
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={errors.password}
          hint="At least 8 characters."
        />
        <TextField label="Repeat new password" type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} error={errors.repeat} />
        <Button type="submit" variant="primary" loading={pending}>
          Save password and sign in
        </Button>
      </form>
    </AuthLayout>
  );
}
