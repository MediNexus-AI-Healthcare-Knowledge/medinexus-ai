import { useState } from "react";
import { number } from "../format";

const DAY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", timeZone: "UTC" });
const name = (day: string) => DAY.format(new Date(`${day}T00:00:00Z`));

/** One column for each day. Point at a day, or reach it with the keyboard, to read its number. */
export function DailyChart({ days, unit }: { days: { day: string; count: number }[]; unit: string }) {
  const [active, setActive] = useState<number | null>(null);
    const highest = Math.max(0, ...days.map((d) => d.count));
  const current = active === null ? undefined : days[active];
  return (
    <figure className="daily">
      <p className="daily-readout" aria-hidden="true">
        {current
          ? `${name(current.day)}: ${number(current.count)} ${unit}`
          : `Highest day: ${number(highest)} ${unit}`}
      </p>
      <ol onMouseLeave={() => setActive(null)}>
        {days.map((day, index) => (
          <li
            key={day.day}
            tabIndex={0}
            aria-label={`${name(day.day)}: ${day.count} ${unit}`}
            className={index === active ? "active" : undefined}
            onMouseEnter={() => setActive(index)}
            onFocus={() => setActive(index)}
            onBlur={() => setActive(null)}
          >
            <span className="column" style={{ height: `${(100 * day.count) / Math.max(1, highest)}%` }} />
          </li>
        ))}
      </ol>
      <div className="daily-axis muted" aria-hidden="true">
        {[days.at(0), days.at(-1)].map((day, index) => (
          <span key={index}>{day && name(day.day)}</span>
        ))}
      </div>
    </figure>
  );
}
