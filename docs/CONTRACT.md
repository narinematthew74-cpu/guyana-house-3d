# Data contract: TypeScript ↔ Pydantic

## What is canonical

The **TypeScript types are the canonical contract** for everything the app saves or exchanges:

| Type | File |
| --- | --- |
| `HouseModel` | `frontend/src/lib/houseModel.ts` |
| `ProjectModel`, `SiteModel` | `frontend/src/lib/projectModel.ts` |
| `ParcelInfo` | `frontend/src/lib/parcels.ts`, `frontend/src/lib/gis/parcel.ts` |
| `TerrainSpec` | `frontend/src/lib/terrain.ts` |
| `Surroundings` | `frontend/src/lib/surroundings.ts` |
| Saved file envelope `ProjectDocument` (with versions and migrations) | `frontend/src/lib/projectDocument.ts` |

`backend/app/models.py` mirrors these types in Pydantic.

The JSON Schema in `contract/project.schema.json` is **generated from the Pydantic models**. Do not edit it by hand.
It is the machine-readable form of the contract, for tools and other languages.

## Rules

1. **Same field names, types and shapes** on both sides. Points are `[x, z]` or `[lon, lat]` arrays, and all
   units are metres.
2. **Pydantic never drops, renames or rejects valid data** that the TypeScript side produces.
3. **Unknown fields are kept** on both sides:
   - the frontend loader keeps fields it doesn't know;
   - the Pydantic models use `extra="allow"`.

   This lets a file written by a newer app survive a round trip.
4. **Pydantic may be more lenient, never stricter.**
   - Every TypeScript `T | null` field is `Optional` in Pydantic.
   - Fields that TypeScript types as required-but-nullable, such as `Provenance.sourceId: string | null`, default
     to `null` in Pydantic.
   - Catalogue ids, such as material and yard choices, are plain strings in Pydantic. The frontend also tolerates
     unknown ids in saved files: it keeps them and uses a default for display.
   - `ProjectDocument.savedAt` is optional when reading.
5. **Rules are split between the two sides:**
   - Cross-field and geometric rules live in the TypeScript validators (`validateProjectModel`). These include:
     the house is on the lot, the lot is not self-crossing, gates fit their fence, and only official parcels are
     authoritative.
   - Pydantic enforces the structural rules and the provenance rules (official needs authoritative provenance;
     DEM data is non-authoritative).
6. **API output keeps explicit nulls.** The legacy endpoints serialise with `exclude_unset`, not `exclude_none`,
   so a `null` that the contract requires is not silently removed.
7. **Schema versions:**
   - `ProjectModel.schemaVersion` is `1`.
   - The saved-file envelope `projectSchemaVersion` is `2`. Version 1 files are migrated on load, and newer
     versions are refused.
   - Pydantic accepts envelope versions 1 and 2.

## Drift tests

| Test | Checks |
| --- | --- |
| `frontend/src/lib/__tests__/contractFixtures.ts` | Two project documents that between them use **every** field. They are written as TypeScript object literals with `satisfies`, so an unknown or misspelt field fails `npm run typecheck`. |
| `frontend/src/lib/__tests__/contract.test.ts` | The fixtures pass the TypeScript validators and loader, and are identical (as JSON) to the committed `contract/project-full.json` and `contract/project-alt.json`. |
| `backend/tests/test_contract.py` | The same JSON files: (1) validate with Pydantic, (2) round-trip losslessly (`model_dump(exclude_unset=True) == input`), (3) contain no field that Pydantic doesn't declare (a field TypeScript has and Pydantic lacks), (4) set every field Pydantic declares (a field Pydantic has and TypeScript lacks would then fail the TypeScript type-check of the fixtures), and (5) `contract/project.schema.json` matches the models. |

## Changing the model

1. Change the TypeScript type and validators.
2. Update `contractFixtures.ts` so the new field is used. `npm test` prints the JSON the files in `/contract`
   must contain.
3. Mirror the change in `backend/app/models.py`.
4. From `backend/`, run `python -m app.schema --write` to regenerate `contract/project.schema.json`.
   `Run Checks.cmd` creates the file if it is missing and otherwise only checks it.
5. If saved files change shape, bump `PROJECT_SCHEMA_VERSION` and add a migration (see
   [PERSISTENCE.md](PERSISTENCE.md)).

## Mismatches found and fixed in Milestone 7.5

- `SiteModel.yardNotes` (TypeScript) was missing in Pydantic and silently dropped. It has been added.
- Pydantic silently dropped unknown fields, while the frontend keeps them. The models now use `extra="allow"`.
- The legacy API used `response_model_exclude_none`, which would strip required nulls such as
  `provenance.sourceId: null`. It now uses `exclude_unset`.
