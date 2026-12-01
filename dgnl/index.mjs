/** Pure synchronous API. No database, HTTP server or filesystem side effects. */
export { assessProfiles } from './src/profile-engine.mjs';
export { InputError } from './src/errors.mjs';
export { FIXED_POLICY, FIXED_LIMITS, POLICY_VERSION } from './src/policy.mjs';
