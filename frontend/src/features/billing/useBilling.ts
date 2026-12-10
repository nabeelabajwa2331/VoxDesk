import { useCallback, useState } from 'react';
import { api } from '../../api';
import type { PaidPlan } from '../../types/domain';

/**
 * Sends the owner to the hosted Safepay checkout the backend created. The button
 * stays locked until the browser leaves, so a double click cannot open two sessions.
 * Coming back from the payment page never changes the plan: the backend grants a plan only
 * after Safepay confirms the payment to it directly.
 */
export function useBillingRedirect() {
  const [pending, setPending] = useState<'checkout' | null>(null);
  const [error, setError] = useState<unknown>(undefined);

  const startCheckout = useCallback(
    async (plan: PaidPlan, returnPath = '/owner/settings') => {
      if (pending) return;
      setPending('checkout');
      setError(undefined);
      try {
        const { url } = await api.billing.createCheckout({ plan, method: 'SAFEPAY_CARD', returnPath });
        window.location.assign(url);
      } catch (e) {
        setError(e);
        setPending(null);
      }
    },
    [pending],
  );

  return { pending, error, startCheckout };
}
