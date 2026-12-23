import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api/client";

/** Reads from the API when the page opens and when the path changes. A null path reads nothing. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    if (path === null) return;
    try {
      const result = await api<T>("GET", path);
      // A slower answer to an earlier request must not replace a newer one.
      if (request === latest.current) {
        setData(result);
        setError(null);
      }
    } catch (problem) {
      if (request === latest.current) setError(problem);
    }
  }, [path]);

  useEffect(() => {
    void reload();
    return () => {
      latest.current++;
    };
  }, [reload]);

  return { data, error, reload, setData };
}
