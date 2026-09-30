"use client";

import { useState } from "react";
import type { ProjectModel, SiteModel } from "@/lib/projectModel";
import type { DesignObjectRef } from "@/lib/designObjects";
import { type FieldValue, type InspectorField, applyField, inspectorFor } from "@/lib/inspector";
import styles from "./HouseViewer.module.css";

/**
 * The right-hand object inspector. It renders whatever fields
 * lib/inspector.ts defines for the selected object: editable fields apply
 * straight to the project (and so to the 3D view); the rest are read-only.
 */
export function Inspector({
  selected,
  project,
  site,
  editable,
  onChange,
  onClose,
}: {
  selected: DesignObjectRef;
  project: ProjectModel;
  site: SiteModel;
  editable: boolean;
  onChange: (next: ProjectModel) => void;
  onClose: () => void;
}) {
  const model = inspectorFor(selected, project, site);
  const [error, setError] = useState<{ key: string; message: string } | null>(null);

  if (!model) {
    return (
      <aside className={styles.inspector} aria-label="Inspector" data-testid="inspector">
        <div className={styles.inspectorHead}>
          <b>Nothing selected</b>
          <button type="button" className={styles.iconButton} onClick={onClose} aria-label="Close inspector">
            ×
          </button>
        </div>
        <p className={styles.hint}>That object is no longer in the project.</p>
      </aside>
    );
  }

  const set = (f: InspectorField, v: FieldValue) => {
    const r = applyField(f, project, v);
    if ("error" in r) {
      setError({ key: f.key, message: r.error });
      return;
    }
    setError(null);
    onChange(r);
  };

  return (
    <aside className={styles.inspector} aria-label="Inspector" data-testid="inspector">
      <div className={styles.inspectorHead}>
        <div>
          <span className={styles.inspectorKind}>{model.kind}</span>
          <b data-testid="inspector-title">{model.title}</b>
        </div>
        <button type="button" className={styles.iconButton} onClick={onClose} aria-label="Close inspector" data-testid="inspector-close">
          ×
        </button>
      </div>
      <div className={styles.inspectorBody}>
        {model.fields.map((f) => (
          <div key={f.key} className={styles.inspectorField} data-testid={`inspector-field-${f.key}`}>
            <span>{f.label}</span>
            {f.input === "readonly" || !editable || !f.apply ? (
              <span className={styles.inspectorValue}>{f.display ?? String(f.value)}</span>
            ) : f.input === "select" ? (
              <select value={String(f.value)} onChange={(e) => set(f, e.target.value)} data-testid={`inspector-${f.key}`}>
                {f.options?.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            ) : (
              <CommitInput field={f} onCommit={(v) => set(f, v)} />
            )}
            {f.note && <small className={styles.hint}>{f.note}</small>}
            {error?.key === f.key && (
              <small className={styles.inspectorError} role="alert">
                {error.message}
              </small>
            )}
          </div>
        ))}
      </div>
      {model.note && <p className={styles.hint}>{model.note}</p>}
    </aside>
  );
}

/** Text / number input that applies on Enter or when it loses focus (not on every keystroke). */
function CommitInput({ field, onCommit }: { field: InspectorField; onCommit: (v: FieldValue) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? String(field.value);
  const commit = () => {
    if (draft === null) return;
    const v = field.input === "number" ? Number(draft) : draft;
    setDraft(null);
    if (String(v) !== String(field.value)) onCommit(v);
  };
  return (
    <span className={styles.inspectorInput}>
      <input
        type={field.input === "number" ? "number" : "text"}
        value={shown}
        min={field.min}
        max={field.max}
        step={field.step}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
          if (e.key === "Escape") setDraft(null);
        }}
        data-testid={`inspector-${field.key}`}
      />
      {field.unit && <span>{field.unit}</span>}
    </span>
  );
}
