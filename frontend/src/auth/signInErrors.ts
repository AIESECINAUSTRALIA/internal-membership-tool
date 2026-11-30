/**
 * Why a sign-in failed, keyed by the `?error=` value the backend's `/auth/callback`
 * adds when it redirects to the sign-in page. Keep in sync with `SignInError` in
 * `backend/app/api/v1/auth.py`.
 *
 * Shared by the main sign-in page and the Admin console's, so both say the same thing.
 */
const SIGN_IN_ERRORS: Record<string, string> = {
  denied: 'Sign-in was cancelled. Please try again.',
  expired: 'Your sign-in attempt expired. Please try again.',
  expa: 'We could not reach EXPA. Please try again in a moment.',
  domain: 'Please sign in with your AIESEC account.',
  // Fixed wording from spec §2A.3 (same as the not-allocated page).
  not_allocated: 'You have not been allocated yet, please contact someone in your EB or MC',
}

/** The message for a `?error=` code, or null when there is no code. An unknown code
 * still gets a message rather than silence. */
export function signInErrorMessage(code: string | null): string | null {
  if (!code) {
    return null
  }
  return SIGN_IN_ERRORS[code] ?? 'Sign-in failed. Please try again.'
}

/** Shown when the sign-in button could not send the browser to EXPA. */
export const SIGN_IN_START_FAILED = 'Sign-in could not start. Please try again.'
