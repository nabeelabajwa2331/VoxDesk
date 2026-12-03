import { useEffect, useState, type RefObject } from 'react';

export interface ScrollInfo {
  /** Pixels scrolled from the top. */
  y: number;
  /** 0 at the top, 1 at the bottom. */
  progress: number;
  /** Visible height of the scrolling area. */
  viewport: number;
}

/**
 * Tracks the scroll position of `target`, or of the window when it is left out.
 * Updates at most once per animation frame.
 */
export function useScroll(target?: RefObject<HTMLElement | null>): ScrollInfo {
  const [info, setInfo] = useState<ScrollInfo>({ y: 0, progress: 0, viewport: 0 });

  useEffect(() => {
    const el = target?.current ?? null;
    const source: HTMLElement | Window = el ?? window;
    let frame = 0;

    const measure = () => {
      frame = 0;
      const y = el ? el.scrollTop : window.scrollY;
      const viewport = el ? el.clientHeight : window.innerHeight;
      const max = (el ? el.scrollHeight : document.documentElement.scrollHeight) - viewport;
      const progress = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      setInfo((prev) => (prev.y === y && prev.progress === progress && prev.viewport === viewport ? prev : { y, progress, viewport }));
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(measure);
    };

    measure();
    source.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      source.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      cancelAnimationFrame(frame);
    };
  }, [target]);

  return info;
}

export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}
