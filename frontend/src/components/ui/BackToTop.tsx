import { cn } from '../../lib/cn';
import { ChevronUp } from '../icons';

/**
 * Floating "Back to top" button. It stays in the DOM and is hidden with `inert`
 * while not needed, so it never takes keyboard focus when it cannot be seen.
 */
export function BackToTop({ visible, onClick, className }: { visible: boolean; onClick: () => void; className?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      inert={!visible}
      aria-label="Back to top"
      title="Back to top"
      className={cn(
        'fixed right-4 z-20 inline-flex size-12 items-center justify-center rounded-full border border-line-strong bg-raised text-ink shadow-raised transition-[opacity,transform,background-color] duration-200 hover:bg-surface sm:right-6 print:hidden',
        visible ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-2 opacity-0',
        className,
      )}
    >
      <ChevronUp size={22} strokeWidth={1.75} aria-hidden="true" />
    </button>
  );
}
