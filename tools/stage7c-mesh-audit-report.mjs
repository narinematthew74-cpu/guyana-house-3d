export const COHORTS = ['development', 'regression', 'final'];
const scope = 'Existing production Three.js floor helper; hole-aware area and centroid checks. No measured architectural correctness implied.';

// Missing evidence must never be represented as a passing geometric audit.
export function buildMeshAuditReport(cohorts, audit, inputErrors = []) {
  const results = [], errors = [...inputErrors], cohortCounts = {};
  for (const cohort of COHORTS) {
    const documents = cohorts[cohort];
    cohortCounts[cohort] = Array.isArray(documents) ? documents.length : 0;
    if (!Array.isArray(documents) || documents.length === 0) {
      errors.push({cohort, error: 'Expected a nonempty cohort of identity documents'});
      continue;
    }
    for (const {index, document} of documents) {
      try {
        if (typeof audit !== 'function') throw new Error('Mesh auditor unavailable');
        const result = audit(document);
        if (!result || typeof result.passed !== 'boolean') throw new Error('Mesh auditor returned no boolean result');
        results.push({...result, cohort, index, sourceId: document?.source_id});
      } catch (error) {
        results.push({cohort, index, sourceId: document?.source_id, passed: false, error: error.message});
      }
    }
  }
  if (results.length > 0 && !results.some(result => result.triangles > 0)) {
    errors.push({error: 'No render triangles were audited'});
  }
  return {
    passed: errors.length === 0 && results.length > 0 && results.every(result => result.passed),
    cohortCounts,
    inputErrors: errors,
    results,
    scope,
  };
}
