/**
 * TS side of the TS ↔ Pydantic contract (docs/CONTRACT.md). The fixtures are
 * type-checked against the TS model in contractFixtures.ts; here they must
 * also pass the TS validators and match the committed JSON in /contract,
 * which backend/tests/test_contract.py checks against the Pydantic models.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { validateProjectModel } from "../projectModel";
import { PROJECT_FILE_KIND, PROJECT_SCHEMA_VERSION, readProjectDocument } from "../projectDocument";
import { contractFixtures } from "./contractFixtures";

const contractFile = (name: string) => fileURLToPath(new URL(`../../../../contract/${name}`, import.meta.url));

describe("TS ↔ Pydantic contract fixtures", () => {
  for (const [name, doc] of Object.entries(contractFixtures)) {
    it(`${name}: valid under the TS model rules`, () => {
      expect(doc.kind).toBe(PROJECT_FILE_KIND);
      expect(doc.projectSchemaVersion).toBe(PROJECT_SCHEMA_VERSION);
      expect(validateProjectModel(doc.project)).toEqual([]);
      const loaded = readProjectDocument(JSON.parse(JSON.stringify(doc)));
      expect(loaded.project).toEqual(doc.project);
    });

    it(`${name}: the committed JSON copy is identical`, () => {
      const committed = JSON.parse(readFileSync(contractFile(name), "utf8"));
      if (JSON.stringify(committed) !== JSON.stringify(doc)) {
        // Print what the file should contain, to make updating it easy.
        console.log(`contract/${name} is out of date; expected:\n${JSON.stringify(doc, null, 2)}`);
      }
      expect(committed).toEqual(JSON.parse(JSON.stringify(doc)));
    });
  }
});
