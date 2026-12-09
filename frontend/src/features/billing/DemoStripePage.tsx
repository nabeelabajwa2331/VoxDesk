import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { errorMessage } from '../../api';
import { demoStripe } from '../../mocks/mockApi';
import { Wordmark } from '../../components/ui/Logo';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/States';

/**
 * Demo-mode stand-in for Safepay's hosted checkout page. Only registered when
 * VITE_USE_MOCKS=true; in production the backend returns a real Safepay checkout URL.
 * (The file keeps its old name so the demo route stays unchanged.)
 */
export function DemoStripePage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const session = params.get('session') ?? '';
  const back = params.get('return') ?? '/owner/settings';
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(undefined);

  const returnTo = (status: 'success' | 'cancelled') => {
    const url = new URL(back, window.location.origin);
    url.searchParams.set('billing', status);
    if (status === 'success') url.searchParams.set('tracker', session);
    navigate(`${url.pathname}${url.search}`, { replace: true });
  };

  async function pay() {
    setPending(true);
    setError(undefined);
    try {
      await demoStripe.pay(session);
      returnTo('success');
    } catch (e) {
      setError(e);
      setPending(false);
    }
  }

  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="flex w-full max-w-md flex-col gap-6">
        <Wordmark />
        <section className="flex flex-col gap-5 rounded-lg border border-line bg-raised p-6">
          <Banner tone="warning">Demo only. This is not Safepay, and no card is charged.</Banner>
          <div>
            <h1 className="type-heading-md">Checkout: VoxDesk Pro, Rs 4,999 for one month</h1>
            <p className="mt-1 text-ink-muted">In production this is Safepay’s secure payment page, where the owner enters their card.</p>
          </div>
          {error !== undefined && <Banner tone="danger">{errorMessage(error)}</Banner>}
          <div className="flex flex-col gap-3">
            <Button variant="primary" loading={pending} onClick={pay}>
              Simulate successful payment
            </Button>
            <Button disabled={pending} onClick={() => returnTo('cancelled')}>
              Cancel and go back
            </Button>
          </div>
        </section>
      </div>
    </main>
  );
}
