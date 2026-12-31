"use client";

import { useEffect, useId, useRef } from "react";
import { AlertTriangle, X } from "lucide-react";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirmar",
  cancelLabel = "Cancelar",
  destructive = false,
  loading = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={descId}
      onCancel={(e) => {
        e.preventDefault();
        if (!loading) onCancel();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && !loading) {
          onCancel();
        }
      }}
      className="m-auto w-full max-w-md rounded-xl border border-[#2b4560] bg-[#0d1824] p-0 text-[#eef4fa] shadow-2xl"
    >
      <div className="flex items-start justify-between gap-4 border-b border-[#1e3247] px-5 py-4">
        <div className="flex items-center gap-3">
          <div
            className={
              destructive
                ? "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-rose-500/15 text-rose-300"
                : "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-300"
            }
          >
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 id={titleId} className="text-base font-semibold text-[#eef4fa]">
            {title}
          </h2>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={loading}
          aria-label="Fechar diálogo"
          className="rounded-lg p-1 text-[#98aec4] transition hover:bg-[#132232] hover:text-[#eef4fa] disabled:opacity-50"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <p id={descId} className="px-5 py-4 text-sm leading-relaxed text-[#b9c9da]">
        {description}
      </p>

      <div className="flex items-center justify-end gap-2.5 border-t border-[#1e3247] bg-[#0a141e] px-5 py-3.5">
        <button
          type="button"
          onClick={onCancel}
          disabled={loading}
          className="rounded-lg border border-[#2b4560] bg-transparent px-3.5 py-2 text-sm font-medium text-[#d4e0ec] transition hover:bg-[#132232] disabled:opacity-50"
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={loading}
          className={
            destructive
              ? "rounded-lg bg-rose-600 px-3.5 py-2 text-sm font-medium text-white transition hover:bg-rose-500 disabled:opacity-60"
              : "rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
          }
        >
          {loading ? "Processando..." : confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
