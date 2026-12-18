"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface DashboardResource<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/**
 * Independent request state for one dashboard resource. Each resource owns its
 * loading, error, and retry state so one failing endpoint cannot hide others.
 */
export function useDashboardResource<T>(load: () => Promise<T>): DashboardResource<T> {
  const loadRef = useRef(load);
  const mountedRef = useRef(true);
  const requestIdRef = useRef(0);
  const hasDataRef = useRef(false);
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadRef.current = load;
  });

  const reload = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    if (!hasDataRef.current) setLoading(true);
    setError(null);
    try {
      const result = await loadRef.current();
      if (!mountedRef.current || requestId !== requestIdRef.current) return;
      hasDataRef.current = true;
      setData(result);
      setError(null);
    } catch (cause) {
      if (!mountedRef.current || requestId !== requestIdRef.current) return;
      setError(cause instanceof Error ? cause.message : "Request failed");
    } finally {
      if (mountedRef.current && requestId === requestIdRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    queueMicrotask(() => {
      if (mountedRef.current) void reload();
    });
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
    };
  }, [reload]);

  const retry = useCallback(() => {
    void reload();
  }, [reload]);

  return {
    data,
    loading,
    error,
    reload: retry,
  };
}
