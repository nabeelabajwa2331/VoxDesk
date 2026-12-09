import { useState, type FormEvent } from 'react';
import { api, errorMessage, isApiError } from '../../api';
import { invalidate, useMutation } from '../../lib/query';
import type { Invitation } from '../../types/domain';
import { Dialog } from '../../components/ui/Dialog';
import { Button } from '../../components/ui/Button';
import { TextField } from '../../components/ui/Field';
import { Banner } from '../../components/ui/States';
import { useToast } from '../../components/ui/Toast';
import { DemoEmailLink } from '../auth/AuthLayout';

const EMAIL = /^\S+@\S+\.\S+$/;

interface InviteDialogProps {
  open: boolean;
  onClose: () => void;
  role: 'RECEPTIONIST' | 'STAFF';
  /** For STAFF: the staff profile this login belongs to. */
  staff?: { id: string; name: string; email: string };
}

/** Sends an email invitation; the person sets their own password from the link. */
export function InviteDialog({ open, onClose, role, staff }: InviteDialogProps) {
  const toast = useToast();
  const [email, setEmail] = useState(staff?.email ?? '');
  const [name, setName] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [sent, setSent] = useState<Invitation | null>(null);
  const send = useMutation(
    () => api.team.invite({ email: email.trim(), role, staffId: staff?.id, name: role === 'RECEPTIONIST' ? name.trim() || undefined : undefined }),
    { invalidates: ['team', 'staff'] },
  );

  function close() {
    setSent(null);
    setErrors({});
    onClose();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!EMAIL.test(email.trim())) {
      setErrors({ email: 'Enter a valid email address.' });
      return;
    }
    setErrors({});
    try {
      const inv = await send.run();
      if (!inv) return;
      toast.success('Invitation sent', `We emailed ${inv.email} a link to set up their login.`);
      if (inv.demoLink) setSent(inv);
      else close();
    } catch (err) {
      if (isApiError(err) && err.fields) setErrors(err.fields);
    }
  }

  const who = role === 'STAFF' ? staff?.name ?? 'this staff member' : 'a receptionist';
  return (
    <Dialog
      open={open}
      onClose={close}
      title={role === 'STAFF' ? `Invite ${who} to sign in` : 'Invite a receptionist'}
      description="They’ll get an email with a link to set their own password. The link works for 7 days."
      footer={
        sent ? (
          <Button onClick={close}>Done</Button>
        ) : (
          <>
            <Button onClick={close} disabled={send.pending}>
              Cancel
            </Button>
            <Button type="submit" form="invite-form" variant="primary" loading={send.pending}>
              Send invitation
            </Button>
          </>
        )
      }
    >
      {sent ? (
        <DemoEmailLink href={sent.demoLink} label="Open the invitation as the invited person (use a private window)" />
      ) : (
        <form id="invite-form" onSubmit={submit} noValidate className="flex flex-col gap-4">
          {send.error !== undefined && !(isApiError(send.error) && send.error.fields) && <Banner tone="danger">{errorMessage(send.error)}</Banner>}
          <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} autoComplete="off" />
          {role === 'RECEPTIONIST' && (
            <TextField label="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} autoComplete="off" />
          )}
        </form>
      )}
    </Dialog>
  );
}

export function refreshTeam() {
  invalidate('team', 'staff');
}
