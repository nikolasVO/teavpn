import { useCallback, useEffect, useRef, useState } from "react";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { isNotConnected, type VpnService } from "@/services";

export type QueryState<T> =
  | { status: "loading" }
  | { status: "success"; data: T }
  | { status: "unavailable" }
  | { status: "error"; error: unknown };

export type QueryResult<T> = QueryState<T> & { retry: () => void; refresh: () => Promise<void> };

export function useServiceQuery<T>(fetcher: (s: VpnService) => Promise<T>, deps: unknown[] = []): QueryResult<T> {
  const { service } = useDemoMode();
  const [state, setState] = useState<QueryState<T>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const toState = (error: unknown): QueryState<T> => (isNotConnected(error) ? { status: "unavailable" } : { status: "error", error });

  useEffect(() => {
    let alive = true;
    setState({ status: "loading" });
    fetcherRef.current(service)
      .then((data) => alive && setState({ status: "success", data }))
      .catch((error: unknown) => alive && setState(toState(error)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [service, nonce, ...deps]);

  const retry = useCallback(() => setNonce((n) => n + 1), []);
  const refresh = useCallback(async () => {
    try {
      const data = await fetcherRef.current(service);
      setState({ status: "success", data });
    } catch (error) {
      setState(toState(error));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [service]);

  return { ...state, retry, refresh };
}
