import { Suspense } from 'react';
import { Outlet, useLocation } from 'react-router';
import { findNavItem } from '../../config/navigation';
import { useSession } from '../../features/auth/AuthProvider';
import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { prefersReducedMotion, useScroll } from '../../lib/useScroll';
import { BackToTop } from '../ui/BackToTop';
import { Loading } from '../ui/States';
import { SiteFooter } from './SiteFooter';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { TabBar } from './TabBar';

export function AppShell() {
  const { user, business } = useSession();
  const { pathname } = useLocation();
  const page = findNavItem(user.role, pathname)?.label ?? 'Page not found';
  useDocumentTitle(`${page} · ${business.name}`);
  const { y } = useScroll();

  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-raised focus:px-4 focus:py-2 focus:shadow-raised"
      >
        Skip to content
      </a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main id="main" tabIndex={-1} className="w-full max-w-[1440px] flex-1 scroll-mt-24 px-4 pt-6 pb-28 outline-none sm:px-6 lg:px-10 lg:py-10 min-[1760px]:mx-auto">
          <Suspense fallback={<Loading label="Loading page" rows={6} />}>
            <Outlet />
          </Suspense>
          <SiteFooter compact className="mt-12" />
        </main>
      </div>
      <TabBar />
      {/* Above the phone tab bar; in the corner on desktop. */}
      <BackToTop
        visible={y > 600}
        onClick={() => {
          window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
          document.getElementById('main')?.focus({ preventScroll: true });
        }}
        className="bottom-[calc(80px+env(safe-area-inset-bottom))] lg:bottom-6"
      />
    </div>
  );
}
