import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

type ButtonVariant = "primary" | "secondary" | "danger" | "ghost";

const BUTTON: Record<ButtonVariant, string> = {
  primary: "bg-ballpoint text-white hover:bg-ballpoint-deep border-transparent",
  secondary: "bg-sheet text-ink border-rule hover:border-graphite",
  danger: "bg-sheet text-stamp-red border-stamp-red/40 hover:border-stamp-red",
  ghost: "bg-transparent text-graphite border-transparent hover:text-ink",
};

export function Button({ variant = "secondary", className = "", ...props }:
  ComponentProps<"button"> & { variant?: ButtonVariant }) {
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md border px-3.5 py-1.5 text-[13px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${BUTTON[variant]} ${className}`}
      {...props}
    />
  );
}

export function ButtonLink({ variant = "secondary", className = "", ...props }:
  ComponentProps<typeof Link> & { variant?: ButtonVariant }) {
  return (
    <Link
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md border px-3.5 py-1.5 text-[13px] font-medium transition-colors ${BUTTON[variant]} ${className}`}
      {...props}
    />
  );
}

export function PageHeader({ eyebrow, title, meta, actions }: {
  eyebrow?: ReactNode; title: ReactNode; meta?: ReactNode; actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-[12px] text-graphite">{eyebrow}</div>}
        <h1 className="font-display text-[28px] font-bold leading-tight tracking-[-0.01em] text-ink">
          {title}
        </h1>
        {meta && <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-graphite">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Sheet({ title, aside, children, className = "", flush = false }: {
  title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; flush?: boolean;
}) {
  return (
    <section className={`rounded-lg border border-rule bg-sheet ${className}`}>
      {title && (
        <div className="flex items-center justify-between gap-3 border-b border-rule-soft px-5 py-3">
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {aside && <div className="text-[12px] text-graphite">{aside}</div>}
        </div>
      )}
      <div className={flush ? "" : "px-5 py-4"}>{children}</div>
    </section>
  );
}

export function Field({ label, hint, error, children }: {
  label: string; hint?: string; error?: string; children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[12px] font-medium text-graphite">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[12px] text-faint">{hint}</span>}
      {error && <span className="mt-1 block text-[12px] text-stamp-red">{error}</span>}
    </label>
  );
}

const CONTROL =
  "rounded-md border border-rule bg-sheet px-3 py-1.5 text-[14px] text-ink placeholder:text-faint focus:border-ballpoint focus:outline-none";

/** Full width unless a width class is passed (e.g. w-24). */
function widthOr(className: string | undefined) {
  return /(^|\s)w-/.test(className ?? "") ? "" : "w-full";
}

export function Input(props: ComponentProps<"input">) {
  return <input {...props} className={`${CONTROL} ${widthOr(props.className)} ${props.className ?? ""}`} />;
}

export function Select(props: ComponentProps<"select">) {
  return <select {...props} className={`${CONTROL} ${widthOr(props.className)} ${props.className ?? ""}`} />;
}

export function Textarea(props: ComponentProps<"textarea">) {
  return <textarea {...props} className={`${CONTROL} w-full ${props.className ?? ""}`} />;
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="rounded-md border border-stamp-red/30 bg-stamp-red/5 px-3 py-2 text-[13px] text-stamp-red">
      {children}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-5 py-10 text-center">
      <p className="text-[14px] font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-[13px] text-graphite">{children}</div>}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="px-5 py-10 text-center text-[13px] text-faint">{label}…</div>;
}

/* Table primitives: quiet rules, tabular figures in numeric columns. */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-[13.5px]">{children}</table>
    </div>
  );
}

export function Th({ children, right = false, className = "" }: {
  children?: ReactNode; right?: boolean; className?: string;
}) {
  return (
    <th className={`border-b border-rule px-4 py-2.5 text-[11.5px] font-medium uppercase tracking-wider text-graphite ${right ? "text-right" : ""} ${className}`}>
      {children}
    </th>
  );
}

export function Td({ children, right = false, className = "" }: {
  children?: ReactNode; right?: boolean; className?: string;
}) {
  return (
    <td className={`border-b border-rule-soft px-4 py-2.5 align-middle ${right ? "text-right" : ""} ${className}`}>
      {children}
    </td>
  );
}

export function Pager({ total, limit, offset, onChange }: {
  total: number; limit: number; offset: number; onChange: (offset: number) => void;
}) {
  if (total <= limit) return null;
  const end = Math.min(offset + limit, total);
  return (
    <div className="flex items-center justify-between px-4 py-3 text-[12.5px] text-graphite">
      <span className="figures">{offset + 1}–{end} of {total}</span>
      <div className="flex gap-2">
        <Button variant="ghost" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          Previous
        </Button>
        <Button variant="ghost" disabled={end >= total} onClick={() => onChange(offset + limit)}>
          Next
        </Button>
      </div>
    </div>
  );
}
