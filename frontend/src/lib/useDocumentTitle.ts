import { useEffect } from 'react';

const SITE = 'VoxDesk AI';

/** Sets the browser tab title as "Page · VoxDesk AI", or the full `title` when `exact` is set. */
export function useDocumentTitle(title: string | undefined, exact = false) {
  useEffect(() => {
    if (!title) return;
    document.title = exact ? title : `${title} · ${SITE}`;
  }, [title, exact]);
}
