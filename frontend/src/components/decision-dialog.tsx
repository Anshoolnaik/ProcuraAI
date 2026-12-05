"use client";

import { useEffect, useRef, useState } from "react";
import { Button, ErrorNote, Field, Textarea } from "@/components/ui";

// Confirmation for decisions (approve, reject, request changes...). Uses the native <dialog>,
// which handles focus trapping and Escape. A comment can be required (e.g. a rejection reason).
export function DecisionDialog({ open, title, description, confirmLabel, variant = "primary",
  commentRequired = false, commentLabel = "Comment", onConfirm, onClose }: {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel: string;
  variant?: "primary" | "danger";
  commentRequired?: boolean;
  commentLabel?: string;
  onConfirm: (comment: string) => Promise<void>;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      setComment("");
      setError(null);
      d.showModal();
    }
    if (!open && d.open) d.close();
  }, [open]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (commentRequired && !comment.trim()) {
      setError(`${commentLabel} is required.`);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onConfirm(comment.trim());
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      className="m-auto w-[min(440px,calc(100vw-2rem))] rounded-lg border border-rule bg-sheet p-0 text-ink shadow-xl backdrop:bg-ink/30"
    >
      <form onSubmit={submit} className="space-y-4 p-5">
        <div>
          <h2 className="font-display text-[19px] font-bold">{title}</h2>
          {description && <p className="mt-1 text-[13px] text-graphite">{description}</p>}
        </div>
        <Field label={commentRequired ? commentLabel : `${commentLabel} (optional)`}>
          <Textarea rows={3} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} autoFocus />
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant={variant === "danger" ? "danger" : "primary"} disabled={busy}>
            {busy ? "Saving…" : confirmLabel}
          </Button>
        </div>
      </form>
    </dialog>
  );
}
