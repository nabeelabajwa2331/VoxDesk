import { Suspense } from 'react';
import { Link, Outlet } from 'react-router';
import { cn } from '../../lib/cn';
import { prefersReducedMotion, useScroll } from '../../lib/useScroll';
import { Wordmark } from '../../components/ui/Logo';
import { buttonClass } from '../../components/ui/Button';
import { BackToTop } from '../../components/ui/BackToTop';
import { Loading } from '../../components/ui/States';
import { ThemeToggle } from '../../components/layout/Topbar';
import { SiteFooter } from '../../components/layout/SiteFooter';
import { Mail } from '../../components/icons';

/** Header for public pages: logo, Contact, theme and Sign in. Also used on the intro page. */
export function PublicHeaderActions() {
  return (
    <>
      {/* On phones the button shrinks to its icon; the word stays for screen readers. */}
      <Link to="/contact" title="Contact us" className={buttonClass('ghost', 'md', 'no-underline px-2.5 sm:px-3 print:hidden')}>
        <Mail size={20} strokeWidth={1.75} aria-hidden="true" />
        <span className="sr-only sm:not-sr-only">Contact</span>
      </Link>
      <ThemeToggle />
      <Link to="/login" className={buttonClass('outline', 'md', 'no-underline print:hidden')}>
        Sign in
      </Link>
    </>
  );
}

/** Layout for the policy, contact and data request pages. */
export function PublicLayout() {
  const { y } = useScroll();
  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-raised focus:px-4 focus:py-2 focus:shadow-raised"
      >
        Skip to content
      </a>
      <header className={cn('sticky top-0 z-30 border-b border-line bg-surface/95 transition-shadow duration-200 print:static print:border-0', y > 4 && 'shadow-raised')}>
        <div className="mx-auto flex min-h-16 max-w-6xl items-center gap-2 px-4 sm:gap-3 sm:px-10">
          <Link to="/" className="flex-1 no-underline" aria-label="VoxDesk AI home">
            <Wordmark size={32} />
          </Link>
          <PublicHeaderActions />
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 outline-none sm:px-10 lg:py-14">
        <Suspense fallback={<Loading label="Loading page" rows={8} />}>
          <Outlet />
        </Suspense>
      </main>
      <SiteFooter />
      <BackToTop
        visible={y > 600}
        onClick={() => {
          window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
          document.getElementById('main')?.focus({ preventScroll: true });
        }}
        className="bottom-6"
      />
    </div>
  );
}
