import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, onUnauthenticated } from '../../api';
import type { Business, Session } from '../../types/domain';
import { createFormatter, type Formatter } from '../../lib/format';

type Status = 'loading' | 'authenticated' | 'anonymous' | 'error';

interface AuthContextValue {
  status: Status;
  session: Session | null;
  /** The session ended on the server while the app was open. */
  expired: boolean;
  login: (email: string, password: string) => Promise<Session>;
  /** Use a session the server just opened (email confirmation link, accepted invitation). */
  adoptSession: (session: Session) => void;
  logout: () => Promise<void>;
  retry: () => void;
  refresh: () => Promise<void>;
  updateBusiness: (business: Business) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<Status>('loading');
  const [attempt, setAttempt] = useState(0);
  const [expired, setExpired] = useState(false);
  const signedIn = useRef(false);

  useEffect(() => {
    signedIn.current = session !== null;
  }, [session]);

  useEffect(() => {
    let active = true;
    api.auth.getSession().then(
      (s) => {
        if (!active) return;
        setSession(s);
        setStatus(s ? 'authenticated' : 'anonymous');
      },
      () => active && setStatus('error'),
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  // A request was refused with 401. Ask the server before signing out, so a late reply to a
  // request from an earlier session cannot end the current one.
  useEffect(() => {
    let checking = false;
    return onUnauthenticated(() => {
      if (checking || !signedIn.current) return;
      checking = true;
      api.auth
        .getSession()
        .then(
          (s) => {
            if (s || !signedIn.current) return;
            setSession(null);
            setStatus('anonymous');
            setExpired(true);
          },
          () => undefined, // Could not ask. The failed request already shows its own error.
        )
        .finally(() => {
          checking = false;
        });
    });
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const s = await api.auth.login(email, password);
    setSession(s);
    setStatus('authenticated');
    setExpired(false);
    return s;
  }, []);

  const adoptSession = useCallback((s: Session) => {
    setSession(s);
    setStatus('authenticated');
    setExpired(false);
  }, []);

  const logout = useCallback(async () => {
    signedIn.current = false; // Requests still in flight will get a 401; that is not an expiry.
    try {
      await api.auth.logout();
    } catch (e) {
      signedIn.current = true;
      throw e;
    }
    setSession(null);
    setStatus('anonymous');
  }, []);

  const retry = useCallback(() => {
    setStatus('loading');
    setAttempt((a) => a + 1);
  }, []);

  const refresh = useCallback(async () => {
    const s = await api.auth.getSession();
    setSession(s);
    setStatus(s ? 'authenticated' : 'anonymous');
  }, []);

  const updateBusiness = useCallback((business: Business) => {
    setSession((s) => (s ? { ...s, business } : s));
  }, []);

  const value = useMemo(
    () => ({ status, session, expired, login, adoptSession, logout, retry, refresh, updateBusiness }),
    [status, session, expired, login, adoptSession, logout, retry, refresh, updateBusiness],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

/** The signed-in session. Only call below a route guard that guarantees one. */
export function useSession(): Session {
  const { session } = useAuth();
  if (!session) throw new Error('useSession called without a session');
  return session;
}

export function useFormat(): Formatter {
  const { business } = useSession();
  const { timeZone, currency, locale, dateFormat } = business;
  return useMemo(() => createFormatter({ timeZone, currency, locale, dateFormat }), [timeZone, currency, locale, dateFormat]);
}
