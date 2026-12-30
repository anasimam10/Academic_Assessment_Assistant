"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import type { ModulePlaceholder, UserRole } from "@/lib/types";

export interface NavItem {
  id: string;
  label: string;
}

interface PortalShellProps {
  role: UserRole;
  userName: string;
  modules: ModulePlaceholder[];
  navItems?: NavItem[];
  activeNav?: string;
  onSelectNav?: (id: string) => void;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
}

export function PortalShell({
  role,
  userName,
  modules,
  navItems,
  activeNav,
  onSelectNav,
  headerRight,
  children,
}: PortalShellProps) {
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const portalLabel = role === "INSTRUCTOR" ? "Instructor Portal" : "Student Portal";
  const portalHref = role === "INSTRUCTOR" ? "/instructor" : "/student";

  async function confirmLogout() {
    setSigningOut(true);
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } finally {
      setConfirmOpen(false);
      router.push("/login");
      router.refresh();
    }
  }

  return (
    <div className="flex min-h-screen bg-canvas text-charcoal">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-border bg-sidebar md:flex">
        <div className="border-b border-border px-5 py-5">
          {onSelectNav ? (
            <button
              type="button"
              onClick={() => onSelectNav("overview")}
              className="block w-full text-left"
            >
              <p className="text-[11px] font-medium uppercase tracking-widest text-accent">
                Academic Assistant
              </p>
              <p className="mt-0.5 font-serif text-base font-semibold text-charcoal">
                {portalLabel}
              </p>
            </button>
          ) : (
            <Link href={portalHref} className="block">
              <p className="text-[11px] font-medium uppercase tracking-widest text-accent">
                Academic Assistant
              </p>
              <p className="mt-0.5 font-serif text-base font-semibold text-charcoal">
                {portalLabel}
              </p>
            </Link>
          )}
        </div>

        <nav className="flex-1 space-y-6 px-3 py-5">
          <div>
            <p className="px-2 text-[11px] font-medium uppercase tracking-wider text-muted">
              Workspace
            </p>
            <ul className="mt-2 space-y-1">
              {navItems && onSelectNav ? (
                navItems.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => onSelectNav(item.id)}
                      className={`w-full rounded-sm px-3 py-2 text-left text-sm transition-colors ${
                        activeNav === item.id
                          ? "bg-accent-soft font-medium text-accent"
                          : "text-charcoal hover:bg-canvas"
                      }`}
                    >
                      {item.label}
                    </button>
                  </li>
                ))
              ) : (
                <li>
                  <Link
                    href={portalHref}
                    className="block rounded-sm bg-accent-soft px-3 py-2 text-sm font-medium text-accent"
                  >
                    Overview
                  </Link>
                </li>
              )}
            </ul>
          </div>

          <div>
            <p className="px-2 text-[11px] font-medium uppercase tracking-wider text-muted">
              Assessment Modules
            </p>
            <ul className="mt-2 space-y-1">
              {modules.map((mod) => {
                const isActive = mod.status === "active";
                const canOpen = isActive && Boolean(onSelectNav);
                return (
                  <li key={mod.id}>
                    {canOpen ? (
                      <button
                        type="button"
                        onClick={() => onSelectNav?.(mod.id)}
                        className={`flex w-full items-center justify-between gap-2 rounded-sm px-3 py-1.5 text-left text-xs transition-colors ${
                          activeNav === mod.id
                            ? "bg-accent-soft font-medium text-accent"
                            : "text-charcoal hover:bg-canvas"
                        }`}
                        title={mod.title}
                      >
                        <span className="truncate">{mod.title}</span>
                      </button>
                    ) : (
                      <div
                        className="flex items-center justify-between gap-2 rounded-sm px-3 py-1.5 text-xs text-muted"
                        title={mod.title}
                      >
                        <span className={`truncate ${isActive ? "text-charcoal" : ""}`}>
                          {mod.title}
                        </span>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>

        <div className="border-t border-border p-4">
          <p className="truncate text-sm font-medium text-charcoal">{userName}</p>
          <p className="text-xs capitalize text-muted">{role.toLowerCase()}</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-border bg-surface px-6 py-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-wider text-muted">
              {portalLabel}
            </p>
            <h1 className="font-serif text-xl font-semibold text-charcoal">
              Welcome, {userName}
            </h1>
          </div>
          <div className="flex items-center gap-3">
            {headerRight}
            <button
              type="button"
              onClick={() => setConfirmOpen(true)}
              disabled={signingOut}
              className="rounded-sm border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-charcoal transition-colors hover:border-charcoal disabled:opacity-50"
            >
              Sign out
            </button>
          </div>
        </header>

        {navItems && onSelectNav && (
          <div className="flex gap-2 overflow-x-auto border-b border-border bg-surface px-4 py-2 md:hidden">
            {navItems.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectNav(item.id)}
                className={`shrink-0 rounded-sm px-3 py-1.5 text-xs font-medium ${
                  activeNav === item.id
                    ? "bg-accent text-white"
                    : "border border-border text-charcoal"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        )}

        <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">{children}</main>
      </div>

      {confirmOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="signout-dialog-title"
        >
          <div className="w-full max-w-sm rounded-md border border-border bg-surface p-6">
            <h2
              id="signout-dialog-title"
              className="font-serif text-lg font-semibold text-charcoal"
            >
              Sign out
            </h2>
            <p className="mt-2 text-sm text-muted">
              Are you sure you want to sign out?
            </p>
            <div className="mt-6 flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={() => setConfirmOpen(false)}
                disabled={signingOut}
                className="rounded-sm border border-border bg-surface px-4 py-1.5 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmLogout}
                disabled={signingOut}
                className="rounded-sm bg-terracotta px-4 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-60"
              >
                {signingOut ? "Signing out..." : "Sign out"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
