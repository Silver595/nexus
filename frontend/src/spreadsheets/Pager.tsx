export function Pager({
  offset,
  limit,
  total,
  change,
  label,
}: {
  offset: number;
  limit: number;
  total: number;
  change: (offset: number) => void;
  label: string;
}) {
  if (offset === 0 && total <= limit) return null;
  return (
    <nav className="pagination" aria-label={label}>
      <button
        className="secondary"
        disabled={offset === 0}
        onClick={() => change(Math.max(0, offset - limit))}
      >
        Previous
      </button>
      <span>
        {offset + 1}–{Math.min(offset + limit, total)} of {total}
      </span>
      <button
        className="secondary"
        disabled={offset + limit >= total}
        onClick={() => change(offset + limit)}
      >
        Next
      </button>
    </nav>
  );
}
