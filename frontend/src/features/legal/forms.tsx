import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { LEGAL } from '../../config/legal';
import { CheckField } from '../../components/ui/Field';
import { Button } from '../../components/ui/Button';
import { CircleCheck } from '../../components/icons';

export const EMAIL_RE = /^\S+@\S+\.\S+$/;

/** "I agree to the Privacy Policy". Forms must not submit without it. */
export function ConsentField({ checked, onChange, error, purpose }: { checked: boolean; onChange: (v: boolean) => void; error?: string; purpose: string }) {
  return (
    <CheckField
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      error={error}
      label={
        <>
          I agree to the{' '}
          <Link to="/privacy" target="_blank" rel="noopener">
            Privacy Policy
            <span className="sr-only"> (opens in a new tab)</span>
          </Link>{' '}
          and to {LEGAL.productName} using these details {purpose}.
        </>
      }
    />
  );
}

/** Green confirmation shown after a public form is sent. */
export function SentPanel({ title, reference, children, onReset, resetLabel }: { title: string; reference: string; children: ReactNode; onReset: () => void; resetLabel: string }) {
  return (
    <div role="status" className="flex flex-col items-start gap-4 rounded-lg border border-success-fg/30 bg-success-bg p-6 text-success-fg">
      <CircleCheck size={32} strokeWidth={1.75} aria-hidden="true" />
      <div className="flex flex-col gap-1">
        <p className="type-heading-sm">{title}</p>
        <p>
          Your reference: <strong className="font-semibold">{reference}</strong>
        </p>
      </div>
      <div className="flex flex-col gap-2 text-ink">{children}</div>
      <Button onClick={onReset}>{resetLabel}</Button>
    </div>
  );
}

/** Puts keyboard focus on the first field with an error, so the user lands on what to fix. */
export function focusFirstError(form: HTMLFormElement | null) {
  requestAnimationFrame(() => form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
}
