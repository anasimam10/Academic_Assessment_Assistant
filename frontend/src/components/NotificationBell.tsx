"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { NotificationItem, NotificationListResponse } from "@/lib/types";

interface NotificationBellProps {
  onViewAssignment: (notification: NotificationItem) => void;
}

function formatReadableDate(raw: string | null | undefined): string {
  if (!raw) return "";
  const parsed = new Date(raw.length === 10 ? `${raw}T00:00:00` : raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export function NotificationBell({ onViewAssignment }: NotificationBellProps) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<NotificationListResponse>({
    unread_count: 0,
    total_count: 0,
    notifications: [],
  });
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch<NotificationListResponse>("/api/notifications");
      setData(res);
    } catch {
      // Keep quiet on transient poll failure
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    if (open) {
      document.addEventListener("mousedown", handleOutsideClick);
    }
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [open]);

  async function markRead(notificationId: number) {
    try {
      const updated = await apiFetch<NotificationItem>(`/api/notifications/${notificationId}/read`, {
        method: "PATCH",
      });
      setData((prev) => {
        const nextList = prev.notifications.map((n) => (n.id === notificationId ? updated : n));
        return {
          ...prev,
          unread_count: nextList.filter((n) => !n.is_read).length,
          notifications: nextList,
        };
      });
    } catch {
      // ignore
    }
  }

  async function markAllRead() {
    try {
      await apiFetch("/api/notifications/read-all", { method: "POST" });
      setData((prev) => ({
        ...prev,
        unread_count: 0,
        notifications: prev.notifications.map((n) => ({ ...n, is_read: true })),
      }));
    } catch {
      // ignore
    }
  }

  async function handleOpenAssignment(item: NotificationItem) {
    if (!item.is_read) {
      await markRead(item.id);
    }
    setOpen(false);
    onViewAssignment(item);
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) loadNotifications();
        }}
        aria-label="Notifications"
        className="relative flex items-center justify-center rounded-sm border border-border bg-surface p-2 text-charcoal transition-colors hover:border-charcoal"
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
        </svg>
        {data.unread_count > 0 && (
          <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-terracotta px-1 text-[10px] font-semibold text-white">
            {data.unread_count > 9 ? "9+" : data.unread_count}
          </span>
        )}
      </button>

      {open && (
        <div className="fixed inset-x-4 top-16 z-50 w-auto rounded-md border border-border bg-surface shadow-sm sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <div>
              <p className="font-serif text-sm font-semibold text-charcoal">Notifications</p>
              <p className="text-[11px] text-muted">
                {data.unread_count} unread · {data.total_count} total
              </p>
            </div>
            {data.unread_count > 0 && (
              <button
                type="button"
                onClick={markAllRead}
                className="text-xs font-medium text-accent hover:underline"
              >
                Mark all read
              </button>
            )}
          </div>

          <div className="max-h-96 overflow-y-auto divide-y divide-border">
            {loading && data.notifications.length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-muted">Loading notifications...</p>
            ) : data.notifications.length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-muted">
                No notifications yet. You will be notified when an instructor publishes an assignment.
              </p>
            ) : (
              data.notifications.map((item) => (
                <div
                  key={item.id}
                  className={`px-4 py-3 text-xs ${item.is_read ? "bg-surface" : "bg-accent-soft/40"}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-semibold text-charcoal">
                      {!item.is_read && (
                        <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-terracotta align-middle" />
                      )}
                      {item.title}
                    </p>
                    <span className="shrink-0 text-[10px] text-muted">
                      {formatReadableDate(item.created_at)}
                    </span>
                  </div>
                  <p className="mt-1 leading-relaxed text-charcoal">{item.message}</p>
                  {item.due_date && (
                    <p className="mt-1 text-[11px] text-muted">
                      Due Date: {formatReadableDate(item.due_date)}
                    </p>
                  )}
                  <div className="mt-2 flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => handleOpenAssignment(item)}
                      className="font-medium text-accent hover:underline"
                    >
                      View Assignment
                    </button>
                    {!item.is_read && (
                      <button
                        type="button"
                        onClick={() => markRead(item.id)}
                        className="text-muted hover:text-charcoal"
                      >
                        Mark as read
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
