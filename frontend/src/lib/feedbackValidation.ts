import { Buffer } from 'node:buffer';
import { persistentReview, validateReviewStore, type ReviewGeometry, type ReviewStore } from './aiReview';
import { TRAINING_CONSENT_VERSION, type FeedbackSubmission } from './feedbackContract';
import { reviewAssetId } from './reviewAssets';

export const feedbackIdValid = (value: unknown): value is string => typeof value === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(value);
const record = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);
function boundedJson(value: unknown, depth = 0): boolean {
  if (depth > 8) return false;
  if (typeof value === 'string') return value.length <= 4096;
  if (typeof value === 'number') return Number.isFinite(value);
  if (value === null || typeof value === 'boolean') return true;
  if (Array.isArray(value)) return value.length <= 256 && value.every(item => boundedJson(item, depth + 1));
  if (record(value)) return Object.keys(value).length <= 64 && Object.entries(value).every(([key, item]) => key.length <= 128 && boundedJson(item, depth + 1));
  return false;
}
function boundedGeometry(value: unknown): value is ReviewGeometry {
  return record(value) && Array.isArray(value.points) && value.points.length <= 256;
}
function pngMatches(value: unknown, width: number, height: number): value is string {
  if (typeof value !== 'string' || !/^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(value)) return false;
  const raw = Buffer.from(value.slice('data:image/png;base64,'.length), 'base64');
  // Validate the signature and dimensions before anything can decode untrusted image pixels.
  return raw.length >= 33 && raw.subarray(0, 8).equals(Buffer.from([137,80,78,71,13,10,26,10])) &&
    raw.readUInt32BE(8) === 13 && raw.toString('ascii', 12, 16) === 'IHDR' &&
    raw.readUInt32BE(16) === width && raw.readUInt32BE(20) === height;
}

/** Sparse user corrections are candidates, never approved full-sheet ground truth. */
export function validateFeedbackSubmission(value: unknown, authenticatedReviewer: string): FeedbackSubmission {
  if (!record(value) || !feedbackIdValid(value.submissionId) || !feedbackIdValid(value.projectId)) throw new Error('Invalid submission or project ID.');
  const consent = value.consent;
  if (!record(consent) || consent.version !== TRAINING_CONSENT_VERSION || consent.training !== true || consent.rightsConfirmed !== true || consent.redacted !== true) throw new Error('Confirm training permission, drawing rights and removal of personal information.');
  const candidate = value.review;
  if (!record(candidate) || !Array.isArray(candidate.sheets) || !Array.isArray(candidate.examples) || candidate.sheets.length < 1 || candidate.sheets.length > 8 || candidate.examples.length < 1 || candidate.examples.length > 512) throw new Error('Submit 1–512 corrections from at most 8 drawing sheets.');
  if (Buffer.byteLength(JSON.stringify(candidate)) > 2 * 1024 * 1024) throw new Error('Correction metadata exceeds 2 MB.');
  for (const sheet of candidate.sheets) {
    if (!record(sheet) || !Number.isSafeInteger(sheet.width) || !Number.isSafeInteger(sheet.height) || Number(sheet.width) < 1 || Number(sheet.height) < 1 || Number(sheet.width) * Number(sheet.height) > 32_000_000 || !Array.isArray(sheet.objects) || sheet.objects.length > 2000) throw new Error('Invalid or oversized drawing sheet.');
    if (sheet.image !== undefined && sheet.image !== null) throw new Error('Send source drawings separately from correction metadata.');
    for (const object of sheet.objects) {
      if (!record(object) || !boundedGeometry(object.geometry) || !boundedJson(object.attributes)) throw new Error('Invalid detection geometry or attributes.');
    }
  }
  for (const example of candidate.examples) {
    if (!record(example) || !boundedGeometry(example.sourceGeometry) || !boundedGeometry(example.humanGeometry) || !boundedJson(example.aiAttributes) || !boundedJson(example.humanAttributes)) throw new Error('Invalid correction geometry or attributes.');
  }
  // Identity and approval are authoritative server fields, not claims made by the browser.
  const review = persistentReview(structuredClone(candidate) as unknown as ReviewStore);
  review.examples = review.examples.map(example => ({ ...example, reviewer: authenticatedReviewer, validationStatus: 'pending' }));
  const issues = validateReviewStore(review);
  if (issues.length) throw new Error(issues[0]);
  const assets = value.assets;
  if (!record(assets)) throw new Error('Source drawings are required with corrections.');
  const required = new Map(review.sheets.map(sheet => [reviewAssetId(sheet), sheet]));
  if (Object.keys(assets).length !== required.size || Object.entries(assets).some(([key, image]) => {
    const sheet = required.get(key);
    return !sheet || !pngMatches(image, sheet.width, sheet.height);
  })) throw new Error('Every submitted drawing needs a matching PNG source image.');
  return { submissionId: value.submissionId, projectId: value.projectId, review, assets: assets as Record<string, string>,
    consent: { version: TRAINING_CONSENT_VERSION, training: true, rightsConfirmed: true, redacted: true } };
}
