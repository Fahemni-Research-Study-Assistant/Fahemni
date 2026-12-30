'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { CircleCheck, Trash2, TriangleAlert } from 'lucide-react';

export type ConfirmOptions = {
  title: string;
  message?: string;
  lost?: string;
  kept?: string;
  note?: string;
  confirmLabel: string;
  cancelLabel?: string;
  tone: 'danger' | 'warning';
};

// Use instead of window.confirm: render `dialog` once, then `if (await ask({...}))`.
export function useConfirm() {
  const [options, setOptions] = useState<ConfirmOptions | null>(null);
  const resolver = useRef<((confirmed: boolean) => void) | null>(null);

  const ask = useCallback(
    (next: ConfirmOptions) =>
      new Promise<boolean>((resolve) => {
        resolver.current?.(false);
        resolver.current = resolve;
        setOptions(next);
      }),
    []
  );

  const answer = (confirmed: boolean) => {
    resolver.current?.(confirmed);
    resolver.current = null;
    setOptions(null);
  };

  return {
    ask,
    dialog: options && <ConfirmDialog options={options} onAnswer={answer} />,
  };
}

function ConfirmDialog({
  options,
  onAnswer,
}: {
  options: ConfirmOptions;
  onAnswer: (confirmed: boolean) => void;
}) {
  const element = useRef<HTMLDialogElement>(null);
  const danger = options.tone === 'danger';
  const Icon = danger ? Trash2 : TriangleAlert;

  // A native modal keeps the focus inside, closes on Escape and gives the focus back.
  useEffect(() => {
    if (!element.current?.open) element.current?.showModal();
  }, []);

  return (
    <dialog
      ref={element}
      className="fa-dialog"
      aria-labelledby="confirm-title"
      aria-describedby="confirm-details"
      onClose={(e) => onAnswer(e.currentTarget.returnValue === 'confirm')}
      onClick={(e) => {
        // The content fills the dialog, so only the backdrop is the dialog itself.
        if (e.target === e.currentTarget) e.currentTarget.close();
      }}
    >
      <form method="dialog" className="fa-dialog-body">
        <div className="flex items-start gap-4">
          <div className={`fa-dialog-icon ${danger ? 'fa-dialog-icon-danger' : 'fa-dialog-icon-warning'}`}>
            <Icon size={22} strokeWidth={1.7} aria-hidden="true" />
          </div>
          <h2 id="confirm-title" className="fa-heading min-w-0 flex-1 self-center break-words text-xl">
            {options.title}
          </h2>
        </div>

        <div id="confirm-details" className="mt-4 space-y-3 text-sm leading-relaxed text-[#25364a]">
          {options.message && <p>{options.message}</p>}

          {options.lost && (
            <p className="flex gap-3 rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-[#943743]">
              <Trash2 size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span><strong>Deleted: </strong>{options.lost}</span>
            </p>
          )}

          {options.kept && (
            <p className="flex gap-3 rounded-xl border border-[#c5dcd4] bg-[#edf6f1] p-3 text-[#245c4a]">
              <CircleCheck size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span><strong>Kept: </strong>{options.kept}</span>
            </p>
          )}

          {options.note && <p className="text-xs text-[#596779]">{options.note}</p>}
        </div>

        {/* Cancel comes first, so it has the focus when the dialog opens. */}
        <div className="fa-dialog-actions">
          <button value="cancel" className="fa-button fa-button-secondary">
            {options.cancelLabel ?? 'Cancel'}
          </button>
          <button value="confirm" className={`fa-button ${danger ? 'fa-button-danger' : 'fa-button-primary'}`}>
            {options.confirmLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}
