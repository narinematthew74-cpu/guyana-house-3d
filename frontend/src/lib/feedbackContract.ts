import type { ReviewStore } from './aiReview';

export const TRAINING_CONSENT_VERSION = 'ghx.training-consent/1' as const;
export interface FeedbackConsent {
  version: typeof TRAINING_CONSENT_VERSION;
  training: true;
  rightsConfirmed: true;
  redacted: true;
}
export interface FeedbackSubmission {
  submissionId: string;
  projectId: string;
  review: ReviewStore;
  assets: Record<string, string>;
  consent: FeedbackConsent;
}
export interface FeedbackReceipt {
  id: string;
  project_id: string;
  status: 'pending' | 'withdrawn';
  created_at: string;
  example_count: number;
  sheet_count: number;
}
