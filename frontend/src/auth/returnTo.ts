/**
 * Where to go after EXPA sign-in finishes (docs/auth.md, "Returning to the Admin
 * console").
 *
 * EXPA sign-in leaves the app: the browser goes to EXPA, then to the backend's
 * callback, which always sends it back to `/` (or to `/sign-in?error=...` when it
 * fails). The backend doesn't know which sign-in page the person started from. So
 * before leaving, the app writes down where it wants to end up, and `ResumeSignIn`
 * reads it when the browser comes back.
 *
 * Stored in `sessionStorage`: it belongs to this one tab and disappears when the tab
 * closes. It only ever holds a path inside this app, never anything secret. Every
 * read and write is wrapped in try/catch, because storage can be blocked (private
 * windows, strict privacy settings). Without storage, sign-in still works; the
 * person just lands on `/` instead.
 */
const STORAGE_KEY = 'signInReturnTo'

/**
 * Only a path inside this app is allowed. `//evil.example` and `/\evil.example`
 * start with "/" but browsers treat them as another site, so they are refused. This
 * stops the stored value being used to send someone to another website.
 */
export function isSafeReturnPath(path: string): boolean {
  return path.startsWith('/') && !path.startsWith('//') && !path.startsWith('/\\')
}

/** Remember where to go after sign-in, or forget it (pass null). */
export function rememberReturnTo(path: string | null): void {
  try {
    if (path && isSafeReturnPath(path)) {
      window.sessionStorage.setItem(STORAGE_KEY, path)
    } else {
      window.sessionStorage.removeItem(STORAGE_KEY)
    }
  } catch {
    // Storage blocked: the person lands on `/` instead. Nothing else breaks.
  }
}

/** Read the remembered path and forget it, so it is only ever used once. */
export function takeReturnTo(): string | null {
  try {
    const path = window.sessionStorage.getItem(STORAGE_KEY)
    window.sessionStorage.removeItem(STORAGE_KEY)
    return path && isSafeReturnPath(path) ? path : null
  } catch {
    return null
  }
}

/** Read the remembered path without forgetting it. */
export function peekReturnTo(): string | null {
  try {
    const path = window.sessionStorage.getItem(STORAGE_KEY)
    return path && isSafeReturnPath(path) ? path : null
  } catch {
    return null
  }
}
