import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api, errorMessage, isApiError } from '../../api';
import { useQuery } from '../../lib/query';
import { useAuth } from './AuthProvider';
import { homePath } from '../../config/navigation';
import { TextField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { Banner, Loading } from '../../components/ui/States';
import { AuthLayout } from './AuthLayout';

const ROLE: Record<string, string> = { RECEPTIONIST: 'receptionist', STAFF: 'team member', OWNER: 'owner' };

/** Opened from an invitation email: the person sets their own password (or confirms an
 *  existing VoxDesk account) and lands on their dashboard. */
export function AcceptInvitePage() {
  const { token = '' } = useParams();
  const { adoptSession } = useAuth();
  const navigate = useNavigate();
  const preview = useQuery(['invitation'], () => api.invitations.preview(token), [token]);
  const [name, setName] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  if (preview.error && !preview.data) {
    return (
      <AuthLayout title="This invitation can’t be used" footer={<Link to="/login">Go to sign in</Link>}>
        <Banner tone="danger">{errorMessage(preview.error)}</Banner>
        <p className="text-ink-muted">Ask the salon owner to send you a new invitation from their Team settings.</p>
      </AuthLayout>
    );
  }
  if (!preview.data) {
    return (
      <AuthLayout title="Opening your invitation">
        <Loading rows={3} />
      </AuthLayout>
    );
  }

  const inv = preview.data;
  const shownName = name ?? inv.name ?? '';

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    const local: Record<string, string> = {};
    if (!inv.hasAccount) {
      if (!shownName.trim()) local.name = 'Enter your name.';
      if (password.length < 8) local.password = 'Use at least 8 characters.';
      if (password !== repeat) local.repeat = 'The passwords do not match.';
    } else if (!password) {
      local.password = 'Enter your password.';
    }
    setErrors(local);
    setError(null);
    if (Object.keys(local).length) return;
    setPending(true);
    try {
      const s = await api.invitations.accept(token, inv.hasAccount ? { password } : { name: shownName.trim(), password });
      adoptSession(s);
      navigate(homePath(s.user.role), { replace: true });
    } catch (err) {
      if (isApiError(err) && err.fields) setErrors(err.fields);
      else setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <AuthLayout
      title={`Join ${inv.businessName}`}
      subtitle={
        <>
          {inv.invitedBy ? `${inv.invitedBy} invited you` : 'You’re invited'} to join as a {ROLE[inv.role] ?? 'team member'}.{' '}
          {inv.hasAccount ? 'Confirm with your VoxDesk password.' : 'Choose a password to set up your login.'}
        </>
      }
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error && <Banner tone="danger">{error}</Banner>}
        <TextField label="Email" type="email" value={inv.email} readOnly disabled autoComplete="username" />
        {!inv.hasAccount && <TextField label="Your name" value={shownName} onChange={(e) => setName(e.target.value)} error={errors.name} autoComplete="name" />}
        <TextField
          label={inv.hasAccount ? 'Your VoxDesk password' : 'Choose a password'}
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={errors.password}
          autoComplete={inv.hasAccount ? 'current-password' : 'new-password'}
          hint={inv.hasAccount ? 'The password you already use to sign in to VoxDesk.' : 'At least 8 characters.'}
        />
        {!inv.hasAccount && (
          <TextField label="Repeat password" type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} error={errors.repeat} autoComplete="new-password" />
        )}
        <Button type="submit" variant="primary" loading={pending}>
          Accept and sign in
        </Button>
      </form>
    </AuthLayout>
  );
}
