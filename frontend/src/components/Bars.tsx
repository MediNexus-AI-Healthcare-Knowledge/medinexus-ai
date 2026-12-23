import { number } from "../format";

interface Row {
  name: string;
  value: number;
}

/** Horizontal bars in a table, so that the numbers can be read without the bars. */
export function Bars({ rows, caption, nameHeading }: { rows: Row[]; caption: string; nameHeading: string }) {
  const most = Math.max(1, ...rows.map((row) => row.value));
  return (
    <table className="bars">
      <caption>{caption}</caption>
      <thead className="visually-hidden">
        <tr>
          <th>{nameHeading}</th>
          <th>Count</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.name}>
            <th scope="row">{row.name}</th>
            <td>
              <span className="bar" style={{ width: `calc((100% - 4rem) * ${row.value / most})` }} />
              <span className="bar-value">{number(row.value)}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
