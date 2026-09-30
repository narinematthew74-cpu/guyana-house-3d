"use client";

import type { ReactNode } from "react";
import styles from "./Shell.module.css";

/** Shared empty / loading / error states, so every page handles them the same way. */
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={styles.state} data-testid="state-empty">
      <b>{title}</b>
      {children && <p className={styles.muted}>{children}</p>}
      {action}
    </div>
  );
}

export function LoadingState({ label }: { label: string }) {
  return (
    <div className={styles.state} role="status" aria-live="polite" data-testid="state-loading">
      <p className={styles.muted}>{label}</p>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className={`${styles.state} ${styles.stateError}`} role="alert" data-testid="state-error">
      <b>Something went wrong.</b>
      <p className={styles.muted}>{message}</p>
      {onRetry && (
        <button type="button" className={styles.button} onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
