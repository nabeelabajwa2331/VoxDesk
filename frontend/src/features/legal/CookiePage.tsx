import { useState, type ReactNode } from 'react';
import { LEGAL } from '../../config/legal';
import { resetTheme } from '../../lib/theme';
import { USING_MOCKS } from '../../api';
import { Button } from '../../components/ui/Button';
import { DataTable, Fill, PolicyDoc } from './parts';

const DEMO_ROW: [ReactNode, ReactNode, ReactNode] = [
  <code key="d">voxdesk-demo-user</code>,
  'Demo version only: remembers which demo account you signed in with. Stored in this tab only.',
  'Until you close the tab',
];

export function CookiePage() {
  return (
    <PolicyDoc
      policy="cookies"
      title="Cookie Policy"
      summary={
        <>
          {LEGAL.productName} stores only what it needs to work: one sign-in cookie and your light or dark theme choice. We use no analytics, advertising or tracking
          cookies, which is why we do not show a cookie banner.
        </>
      }
      sections={[
        {
          id: 'what-we-store',
          title: 'What we store on your device',
          body: (
            <DataTable
              caption="Cookies and storage we use"
              head={['Name and type', 'What it does', 'How long it lasts']}
              rows={[
                [
                  <>
                    <Fill value={LEGAL.sessionCookie.name} /> (cookie)
                  </>,
                  'Keeps you signed in. Strictly necessary: the dashboard cannot work without it. It cannot be read by scripts on the page.',
                  <>
                    Until you sign out, or <Fill value={LEGAL.sessionCookie.lifetime} />
                  </>,
                ],
                [
                  <code key="t">voxdesk-theme</code>,
                  'Remembers whether you chose the light or dark theme. Stored in your browser only, never sent to us.',
                  'Until you clear it',
                ],
                ...(USING_MOCKS ? [DEMO_ROW] : []),
              ]}
            />
          ),
        },
        {
          id: 'third-parties',
          title: 'Third parties',
          body: (
            <p>
              When an owner upgrades to Pro, they go to Stripe’s payment page. Stripe sets its own cookies there to prevent fraud, under Stripe’s cookie policy. No
              third-party cookies are set on {LEGAL.productName} pages.
            </p>
          ),
        },
        {
          id: 'consent',
          title: 'Why there is no cookie banner',
          body: (
            <p>
              The law requires consent for cookies that are not needed to provide the service you asked for. Everything above is needed for sign-in or remembers a
              choice you made, so there is nothing to consent to. If we ever add optional cookies, we will ask first, with equally clear Accept, Reject and Customize
              options, and nothing optional will be set until you choose.
            </p>
          ),
        },
        {
          id: 'control',
          title: 'Your choices',
          body: (
            <>
              <p>
                You can block or delete cookies in your browser settings. If you block the sign-in cookie, you will not be able to use the dashboard. You can clear the
                theme choice here:
              </p>
              <ClearTheme />
            </>
          ),
        },
      ]}
    />
  );
}

function ClearTheme() {
  const [done, setDone] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button
        size="sm"
        onClick={() => {
          resetTheme();
          setDone(true);
        }}
      >
        Forget my theme choice
      </Button>
      <span role="status" className="type-body-sm font-semibold text-success-fg">
        {done && 'Cleared. The theme now follows your device setting.'}
      </span>
    </div>
  );
}
