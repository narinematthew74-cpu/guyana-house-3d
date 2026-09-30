"use client";

import { useMemo, useState } from "react";
import { libraryCategories } from "@/lib/materialLibrary";
import { EmptyState } from "./States";
import styles from "./Shell.module.css";

/** Browse the material & product catalogue by category (read-only in Phase 1). */
export function LibraryPage() {
  const categories = useMemo(() => libraryCategories(), []);
  const [active, setActive] = useState(categories[0].id);
  const cat = categories.find((c) => c.id === active) ?? categories[0];
  const groups = [...new Set(cat.items.map((i) => i.group))];
  return (
    <div className={styles.page} data-testid="page-library">
      <h1 className={styles.pageTitle}>Material & product library</h1>
      <p className={styles.lead}>
        Finishes and products based on what is sold and used in Guyana. Choose them in the editor: point at a wall, the roof, a fence or a path and
        press Edit. Colours are approximations of the manufacturers&apos; cards.
      </p>
      <div className={styles.tabs} role="tablist" aria-label="Categories">
        {categories.map((c) => (
          <button key={c.id} type="button" role="tab" aria-selected={c.id === active} className={styles.button} onClick={() => setActive(c.id)} data-testid={`library-tab-${c.id}`}>
            {c.name} {c.items.length ? `(${c.items.length})` : ""}
          </button>
        ))}
      </div>
      <p className={styles.muted} style={{ marginBottom: 12 }}>
        {cat.description}
      </p>
      {cat.items.length === 0 ? (
        <EmptyState title="Coming later">{cat.planned}</EmptyState>
      ) : (
        groups.map((g) => (
          <div key={g}>
            <h2 className={styles.sectionTitle}>{g}</h2>
            <div className={styles.grid}>
              {cat.items
                .filter((i) => i.group === g)
                .map((i) => (
                  <div key={i.id} className={styles.card} data-testid={`library-item-${i.id}`}>
                    {i.color && <div className={styles.swatch} style={{ background: i.color }} aria-hidden />}
                    <h3>{i.name}</h3>
                    <p className={styles.muted}>Used for: {i.usedFor}</p>
                    {i.source && <p className={styles.muted}>{i.source}</p>}
                  </div>
                ))}
            </div>
          </div>
        ))
      )}
    </div>
  );
}
