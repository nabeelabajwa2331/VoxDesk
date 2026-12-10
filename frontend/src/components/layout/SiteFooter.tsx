import { Link } from 'react-router';
import { LEGAL, POLICY_LINKS } from '../../config/legal';
import { cn } from '../../lib/cn';
import { EmailLink, Fill } from '../../features/legal/parts';

const LINKS = [...POLICY_LINKS, { to: '/data-request', label: 'Delete or download my data' }];

/** Footer with policy links and contact details. `compact` is the one-line version inside the dashboard. */
export function SiteFooter({ compact, className }: { compact?: boolean; className?: string }) {
  const year = new Date().getFullYear();

  if (compact) {
    return (
      <footer className={cn('flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line pt-4 type-body-sm text-ink-muted print:hidden', className)}>
        <span>
          © {year} {LEGAL.productName}
        </span>
        <nav aria-label="Legal" className="contents">
          {[...POLICY_LINKS, { to: '/contact', label: 'Contact' }].map((l) => (
            <Link key={l.to} to={l.to} className="inline-flex min-h-9 items-center font-normal text-ink-muted hover:text-ink">
              {l.label}
            </Link>
          ))}
        </nav>
      </footer>
    );
  }

  return (
    <footer className={cn('border-t border-line bg-raised print:hidden', className)}>
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 sm:grid-cols-2 sm:px-10 lg:grid-cols-[1.4fr_1fr_1fr]">
        <div className="flex flex-col gap-3">
          <p className="font-display text-xl leading-7 font-bold">{LEGAL.productName}</p>
          <p className="max-w-sm text-ink-muted">AI receptionist and booking dashboards for salons.</p>
          <Link to="/contact" className="inline-flex min-h-11 items-center self-start rounded-md border border-line-strong px-4 no-underline hover:bg-surface">
            Contact us
          </Link>
        </div>
        <div className="flex flex-col gap-2">
          <h2 className="type-label text-ink-muted">Contact</h2>
          <p>
            <EmailLink email={LEGAL.supportEmail} />
          </p>
          <p className="type-body-sm text-ink-muted">We reply within {LEGAL.responseTime}.</p>
          <Link to="/contact" className="type-body-sm">
            Send us a message
          </Link>
        </div>
        <nav aria-label="Legal" className="flex flex-col gap-0.5">
          <h2 className="mb-1.5 type-label text-ink-muted">Policies and your data</h2>
          {LINKS.map((l) => (
            <Link key={l.to} to={l.to} className="inline-flex min-h-9 items-center font-normal text-ink hover:text-brand-strong">
              {l.label}
            </Link>
          ))}
        </nav>
      </div>
      <div className="border-t border-line">
        <p className="mx-auto max-w-6xl px-4 py-4 type-body-sm text-ink-muted sm:px-10">
          © {year} <Fill value={LEGAL.companyLegalName} />. All rights reserved.
        </p>
      </div>
    </footer>
  );
}
