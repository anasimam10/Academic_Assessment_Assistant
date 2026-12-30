"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { HealthResponse } from "@/lib/types";

export function HealthBadge() {
  const [state, setState] = useState<"loading" | "online" | "offline">("loading");
  const [detail, setDetail] = useState<string>("Checking API...");

  useEffect(() => {
    let active = true;
    apiFetch<HealthResponse>("/api/health")
      .then((data) => {
        if (!active) return;
        if (data.status === "ok" && data.database === "connected") {
          setState("online");
          setDetail(
            `API connected · SQLite ready · ${
              data.gemini_configured ? "Gemini configured" : "Gemini key unset"
            }`
          );
        } else {
          setState("offline");
          setDetail(`API status: ${data.status} (DB: ${data.database})`);
        }
      })
      .catch(() => {
        if (!active) return;
        setState("offline");
        setDetail("Backend unreachable at localhost:8000");
      });

    return () => {
      active = false;
    };
  }, []);

  const dotClass =
    state === "online"
      ? "bg-accent"
      : state === "offline"
      ? "bg-terracotta"
      : "bg-muted";

  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-muted">
      <span className={`h-2 w-2 rounded-full ${dotClass}`} />
      <span>{detail}</span>
    </span>
  );
}
