/** Fixed, experimental demo policy. No input, environment or CLI overrides. */
export const POLICY_VERSION = 'dgnl-fixed-bloom-v1';
export const FIXED_POLICY = Object.freeze({
  maxIndependentUnits: 40,
  minIndependentUnitsForDisplay: 5,
  minMeasurementRunsForDisplay: 2,
  bloomSummary: Object.freeze({
    minIndependentTasks: 5,
    minMeasurementRuns: 2,
    minCorrectRate: 0.8,
  }),
  mixTolerance: 0.2,
  adviceGapThreshold: 0.15,
  maxRecentExamReports: 10,
});
export const FIXED_LIMITS = Object.freeze({
  maxResponses: 5000,
  maxQuestions: 2500,
  maxActivities: 1000,
  maxInputBytes: 2 * 1024 * 1024,
});
