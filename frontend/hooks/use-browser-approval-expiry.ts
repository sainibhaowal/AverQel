"use client";

import { useEffect, useState } from "react";

type ExpiryCheck = { expiresAt: string; expired: boolean };

export function useBrowserApprovalExpiry(expiresAt: string | null | undefined) {
  const [check, setCheck] = useState<ExpiryCheck | null>(null);
  const expiresAtMs = expiresAt ? Date.parse(expiresAt) : Number.NaN;

  useEffect(() => {
    if (!expiresAt || !Number.isFinite(expiresAtMs)) return;

    const refresh = () => {
      setCheck({ expiresAt, expired: expiresAtMs <= Date.now() });
    };
    const initialTimer = window.setTimeout(refresh, 0);
    const expiryTimer = window.setTimeout(
      refresh,
      Math.max(0, expiresAtMs - Date.now()),
    );

    return () => {
      window.clearTimeout(initialTimer);
      window.clearTimeout(expiryTimer);
    };
  }, [expiresAt, expiresAtMs]);

  const currentCheck = check?.expiresAt === expiresAt ? check : null;
  const validExpiry = Boolean(expiresAt && Number.isFinite(expiresAtMs));

  return {
    expired: currentCheck?.expired ?? false,
    checking: validExpiry && currentCheck === null,
  };
}
