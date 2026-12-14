import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";

export function useSystemStatus() {
  const [health, setHealth] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const [h, n] = await Promise.all([
        api.health(),
        api.listNotifications().catch(() => ({ notifications: [] })),
      ]);
      setHealth(h);
      setNotifications(Array.isArray(n) ? n : n?.notifications || n?.items || []);
      setError(null);
    } catch (err) {
      setError(err.message || "Backend unreachable");
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 15000);
    return () => window.clearInterval(id);
  }, [refresh]);

  return { health, notifications, error, refresh };
}
