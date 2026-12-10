import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { LEGAL, isPlaceholder, type PolicyId } from '../../config/legal';
import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { Banner } from '../../components/ui/States';

/** A value from LEGAL. Placeholders render highlighted so they are easy to spot and replace. */
export function Fill({ value }: { value: string | number }) {
  const v = String(value);
  if (!isPlaceholder(v)) return <>{v}</>;
  return (
    <mark className="rounded-sm bg-warning-bg px-1 text-warning-fg" title="Placeholder: set this in src/config/legal.ts">
      {v}
    </mark>
  );
}

/** Email address as a mailto link, or a highlighted placeholder while it is not set. */
export function EmailLink({ email, className }: { email: string; className?: string }) {
  if (isPlaceholder(email)) return <Fill value={email} />;
  return (
    <a href={`mailto:${email}`} className={className ?? 'break-all'}>
      {email}
    </a>
  );
}

export function formatPolicyDate(iso: string) {
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${iso}T00:00:00Z`));
}

export function DraftNotice() {
  if (LEGAL.reviewed) return null;
  return (
    <div className="print:hidden">
      <Banner tone="warning">
        Draft. Highlighted values are placeholders. This text has not been reviewed by a lawyer yet and must be before launch.
      </Banner>
    </div>
  );
}

export interface PolicySection {
  id: string;
  title: string;
  body: ReactNode;
}

/** Shared layout for the four policies: title, last updated date, contents list and numbered sections. */
export function PolicyDoc({ policy, title, summary, sections }: { policy: PolicyId; title: string; summary: ReactNode; sections: PolicySection[] }) {
  useDocumentTitle(title);
  const updated = LEGAL.lastUpdated[policy];

  return (
    <article className="grid gap-10 lg:grid-cols-[240px_minmax(0,1fr)]">
      <nav aria-label="On this page" className="lg:sticky lg:top-24 lg:self-start print:hidden">
        <h2 className="mb-2 type-label text-ink-muted">On this page</h2>
        <ol className="flex flex-col gap-0.5 border-l border-line">
          {sections.map((s, i) => (
            <li key={s.id}>
              <a href={`#${s.id}`} className="-ml-px flex min-h-9 items-center border-l-2 border-transparent pl-3 type-body-sm font-normal text-ink-muted hover:border-line-strong hover:text-ink hover:no-underline">
                {i + 1}. {s.title}
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <div className="flex max-w-3xl min-w-0 flex-col gap-8">
        <header className="flex flex-col gap-3">
          <h1 className="type-heading-lg">{title}</h1>
          <p className="type-body-sm text-ink-muted">
            Last updated: <time dateTime={updated}>{formatPolicyDate(updated)}</time>
          </p>
          <DraftNotice />
          <div className="type-body-lg text-ink-muted">{summary}</div>
        </header>

        {sections.map((s, i) => (
          <section key={s.id} id={s.id} aria-labelledby={`${s.id}-title`} className="flex scroll-mt-24 flex-col gap-3">
            <h2 id={`${s.id}-title`} className="type-heading-sm">
              {i + 1}. {s.title}
            </h2>
            <div className="policy-prose flex flex-col gap-3">{s.body}</div>
          </section>
        ))}

        <p className="border-t border-line pt-6 text-ink-muted">
          Questions about this policy? <Link to="/contact">Contact us</Link> or email <EmailLink email={policy === 'privacy' || policy === 'cookies' ? LEGAL.privacyEmail : LEGAL.supportEmail} />. We reply within {LEGAL.responseTime}.
        </p>
      </div>
    </article>
  );
}

/** Two-column table that becomes stacked cards on phones. */
export function DataTable({ caption, head, rows }: { caption: string; head: [string, string, string]; rows: [ReactNode, ReactNode, ReactNode][] }) {
  return (
    <div className="overflow-hidden rounded-lg border border-line">
      <table className="w-full border-collapse type-body-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="hidden bg-surface md:table-header-group">
          <tr>
            {head.map((h) => (
              <th key={h} scope="col" className="px-4 py-3 text-left type-label text-ink-muted">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="flex flex-col gap-1 border-t border-line px-4 py-3 first:border-t-0 md:table-row md:px-0 md:py-0 md:first:border-t">
              {r.map((cell, j) => (
                <td key={j} className="align-top md:px-4 md:py-3">
                  <span className="type-label text-ink-muted md:hidden">{head[j]}: </span>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
