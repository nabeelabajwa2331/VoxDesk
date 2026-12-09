import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Wordmark } from '../../components/ui/Logo';

/** Centered card layout shared by the public account pages (same look as the login page). */
export function AuthLayout({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="flex w-full max-w-md flex-col gap-6">
        <div className="flex items-center justify-between gap-3">
          <Link to="/" className="no-underline" aria-label="Back to the VoxDesk AI introduction">
            <Wordmark />
          </Link>
          <Link to="/" className="min-h-11 content-center type-body-sm">
            What is VoxDesk?
          </Link>
        </div>
        <section className="flex flex-col gap-5 rounded-lg border border-line bg-raised p-6">
          <div>
            <h1 className="type-heading-md">{title}</h1>
            {subtitle && <p className="mt-1 text-ink-muted">{subtitle}</p>}
          </div>
          {children}
        </section>
        {footer && <p className="text-center type-body-sm text-ink-muted">{footer}</p>}
      </div>
    </main>
  );
}

/** Demo mode only: stands in for the email the real server sends. */
export function DemoEmailLink({ href, label }: { href?: string; label: string }) {
  if (!href) return null;
  return (
    <p className="rounded-md border border-dashed border-line-strong p-3 type-body-sm">
      Demo mode: no email is sent. <Link to={href}>{label}</Link>
    </p>
  );
}
