import { useCallback, useState } from "react";
import { isNotConnected } from "@/services";

// Общая обработка асинхронных действий авторизации: загрузка, ошибка, «сервис не подключён»
export function useAuthAction() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setLoading(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      if (isNotConnected(e)) setUnavailable(true);
      else setError(e instanceof Error ? e.message : "Что-то пошло не так");
      return undefined;
    } finally {
      setLoading(false);
    }
  }, []);

  return { loading, error, setError, unavailable, run };
}
