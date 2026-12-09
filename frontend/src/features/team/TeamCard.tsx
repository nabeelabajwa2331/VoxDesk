import { useState } from 'react';
import { api, errorMessage } from '../../api';
import { useQuery } from '../../lib/query';
import type { Invitation, Role, TeamMember } from '../../types/domain';
import { useFormat } from '../auth/AuthProvider';
import { Card, CardHeader } from '../../components/ui/Card';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { ConfirmDialog } from '../../components/ui/Dialog';
import { Banner, ErrorState, Loading } from '../../components/ui/States';
import { useToast } from '../../components/ui/Toast';
import { InviteDialog, refreshTeam } from './InviteDialog';

const ROLE: Record<Role, string> = { OWNER: 'Owner', RECEPTIONIST: 'Receptionist', STAFF: 'Staff' };

/** Owner settings: who can sign in to this salon, open invitations, and removing access. */
export function TeamCard() {
  const fmt = useFormat();
  const toast = useToast();
  const q = useQuery(['team'], () => api.team.get(), []);
  const [inviting, setInviting] = useState(false);
  const [removing, setRemoving] = useState<TeamMember | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(undefined);

  async function act(key: string, fn: () => Promise<unknown>, done: string) {
    setBusy(key);
    setError(undefined);
    try {
      await fn();
      toast.success(done);
      refreshTeam();
      return true;
    } catch (err) {
      setError(err);
      return false;
    } finally {
      setBusy(null);
    }
  }

  const team = q.data;
  return (
    <Card id="team">
      <CardHeader
        title="Team"
        description="Everyone who can sign in to your salon. Staff logins are sent from the Staff page."
        action={
          <Button size="sm" variant="primary" onClick={() => setInviting(true)}>
            Invite receptionist
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-6 pb-6">
        {error !== undefined && <Banner tone="danger">{errorMessage(error)}</Banner>}
        {q.error && !team ? (
          <ErrorState error={q.error} onRetry={q.reload} />
        ) : !team ? (
          <Loading rows={3} />
        ) : (
          <>
            <ul className="m-0 flex list-none flex-col p-0">
              {team.members.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line py-3 first:border-t-0">
                  <div className="min-w-0">
                    <p className="m-0 font-semibold">
                      {m.name}
                      {m.isYou && <span className="font-normal text-ink-muted"> (you)</span>}
                    </p>
                    <p className="m-0 break-all type-body-sm text-ink-muted">
                      {ROLE[m.role]} · {m.email}
                      {m.lastLoginAt && ` · last signed in ${fmt.date(m.lastLoginAt)}`}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {!m.active && <Badge tone="neutral">Access removed</Badge>}
                    {!m.isYou &&
                      (m.active ? (
                        <Button size="sm" variant="ghost" onClick={() => setRemoving(m)}>
                          Remove access
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          loading={busy === m.id}
                          onClick={() => act(m.id, () => api.team.setMemberActive(m.id, true), `${m.name} can sign in again`)}
                        >
                          Restore access
                        </Button>
                      ))}
                  </div>
                </li>
              ))}
            </ul>

            {team.invitations.length > 0 && (
              <div className="flex flex-col gap-2 border-t border-line pt-4">
                <h3 className="font-semibold">Waiting to accept</h3>
                <ul className="m-0 flex list-none flex-col p-0">
                  {team.invitations.map((inv: Invitation) => (
                    <li key={inv.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line py-3 first:border-t-0">
                      <div className="min-w-0">
                        <p className="m-0 break-all">{inv.name ? `${inv.name} · ${inv.email}` : inv.email}</p>
                        <p className="m-0 type-body-sm text-ink-muted">
                          {ROLE[inv.role]} · sent {fmt.date(inv.sentAt)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge tone={inv.expired ? 'danger' : 'warning'}>{inv.expired ? 'Expired' : 'Invited'}</Badge>
                        <Button
                          size="sm"
                          loading={busy === `resend-${inv.id}`}
                          onClick={() => act(`resend-${inv.id}`, () => api.team.resendInvitation(inv.id), `Invitation sent again to ${inv.email}`)}
                        >
                          Resend
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          loading={busy === `revoke-${inv.id}`}
                          onClick={() => act(`revoke-${inv.id}`, () => api.team.revokeInvitation(inv.id), 'Invitation cancelled')}
                        >
                          Cancel
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </div>

      <InviteDialog open={inviting} onClose={() => setInviting(false)} role="RECEPTIONIST" />
      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title={`Remove ${removing?.name ?? ''}’s access?`}
        body="They’re signed out right away and can’t sign in to your salon until you restore access. Their past work stays in your records."
        confirmLabel="Remove access"
        pending={removing !== null && busy === removing.id}
        onConfirm={async () => {
          if (!removing) return;
          const ok = await act(removing.id, () => api.team.setMemberActive(removing.id, false), `${removing.name} can no longer sign in`);
          if (ok) setRemoving(null);
        }}
      />
    </Card>
  );
}
