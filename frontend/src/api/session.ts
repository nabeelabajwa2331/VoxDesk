/** Lets the HTTP layer tell the app that the backend no longer accepts the session. */
type Listener = () => void;

const listeners = new Set<Listener>();

export function onUnauthenticated(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function notifyUnauthenticated() {
  listeners.forEach((l) => l());
}
