# Independent synthetic regression plans

Authored by the independent reviewer from explicit coordinates; no source plan, trained-model output or implementer fixture was copied.

- `independent-plans.json` is ground truth for the original/revised Tamarind houses, eight upper-floor interval cases, a four-space source drawing plus one noise candidate, and a separate three-room deterministic SVG import.
- `independent-plan-sheet.svg` and `.png` render the old/new plan, eight interval cases and room candidates from the same data. The panels are review diagrams, not SVG-import fixtures.
- `independent-import-plan.svg` is an actual layer-labelled, metric three-room input. Tests import it through the existing deterministic importer, build wall/floor geometry, and save/reopen the resulting project.
- `independent-recognition-trace.json` is emitted by the actual Python trace/normalization/HouseModel modules using injected authored room labels at 0.01 m/pixel. It demonstrates the existing small-room loss and its diagnostic record; no neural inference occurs. Python checks its reproducibility and TypeScript validates and saves/reopens it.

Regenerate with the isolated test Python: `python tools/tests/independent-generate-plans.py` from the repository root. These are synthetic regression assets only. Counts establish specific software contracts, not real-plan recognition accuracy or training permission.
