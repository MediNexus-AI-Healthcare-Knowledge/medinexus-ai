import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** One number with its name. With a link, the whole tile can be clicked. */
export function Tile({ label, value, note, to }: { label: string; value: ReactNode; note?: string; to?: string }) {
  const content = (
    <>
      <span className="tile-label">{label}</span>
      <strong>{value}</strong>
      {note && <small className="muted">{note}</small>}
    </>
  );
  return to ? (
    <Link className="tile" to={to}>
      {content}
    </Link>
  ) : (
    <div className="tile">{content}</div>
  );
}
