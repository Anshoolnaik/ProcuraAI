import { ACTION_LABELS, dateTime } from "@/lib/format";
import type { ApprovalEvent } from "@/lib/types";

// Audit trail, oldest first. Each entry is who did what, when, and why.
export function Timeline({ events }: { events: ApprovalEvent[] }) {
  if (!events.length) {
    return <p className="text-[13px] text-graphite">No activity yet. Actions taken on this record will be listed here.</p>;
  }
  return (
    <ol className="relative ml-1.5 border-l border-rule">
      {events.map((e) => (
        <li key={e.id} className="relative pb-4 pl-5 last:pb-0">
          <span className="absolute -left-[4.5px] top-[7px] h-2 w-2 rounded-full border border-graphite bg-sheet" />
          <div className="text-[13px]">
            <span className="font-medium text-ink">{ACTION_LABELS[e.action] ?? e.action}</span>
            <span className="text-graphite"> · {e.actor.full_name}</span>
          </div>
          <div className="figures text-[11.5px] text-faint">{dateTime(e.created_at)}</div>
          {e.comment && (
            <p className="mt-1.5 border-l-2 border-rule pl-2.5 text-[13px] text-graphite">{e.comment}</p>
          )}
        </li>
      ))}
    </ol>
  );
}
