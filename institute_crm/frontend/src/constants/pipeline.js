export const PIPELINE_STAGES = [
  'New',
  'Contacted',
  'Interested',
  'Demo Scheduled',
  'Demo Attended',
  'Admission Pending',
  'Admitted',
  'Lost',
];

export const STAGE_COLORS = {
  'New': '#6366F1',
  'Contacted': '#0EA5E9',
  'Interested': '#F59E0B',
  'Demo Scheduled': '#8B5CF6',
  'Demo Attended': '#EC4899',
  'Admission Pending': '#14B8A6',
  'Admitted': '#22C55E',
  'Lost': '#EF4444',
};

// The API stores Title Case stage values ('New', 'Demo Scheduled', ...).
// Older screens used uppercase codes ('NEW', 'DEMO_SCHEDULED'), which never
// matched API rows. Normalize any variant to the canonical API value so
// counts/filters agree everywhere.
export const normalizeStage = (value) => {
  if (!value) return PIPELINE_STAGES[0];
  const key = String(value).trim().toUpperCase().replace(/_+/g, ' ').replace(/\s+/g, ' ');
  return PIPELINE_STAGES.find((s) => s.toUpperCase() === key) || value;
};

export const ACTIVE_PIPELINE_STAGES = PIPELINE_STAGES.filter(
  (s) => s !== 'Admitted' && s !== 'Lost',
);

export const STAGE_DESCRIPTIONS = {
  'New': 'Fresh enquiries awaiting first contact',
  'Contacted': 'Counselor has reached out to the lead',
  'Interested': 'Lead showed concrete interest in a course',
  'Demo Scheduled': 'A demo class has been scheduled',
  'Demo Attended': 'Lead attended the demo session',
  'Admission Pending': 'Documents and fees under finalization',
  'Admitted': 'Lead converted to a student account',
  'Lost': 'Lead disengaged or chose not to join',
};