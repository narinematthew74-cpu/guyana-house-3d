"use client";

import { useCallback, useEffect, useState } from "react";
import type { ProjectSummary } from "@/lib/projectRepository";
import type { AppServices } from "./AppShell";

/** The saved projects, with loading and error states and a reload. */
export function useProjects(services: AppServices) {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    setError(null);
    try {
      setProjects(await services.repo.list());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Your projects couldn't be read.");
    }
  }, [services]);
  useEffect(() => {
    let cancelled = false;
    services.repo
      .list()
      .then((list) => {
        if (!cancelled) setProjects(list);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : "Your projects couldn't be read.");
      });
    return () => {
      cancelled = true;
    };
  }, [services]);
  return { projects, error, reload };
}

export function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
