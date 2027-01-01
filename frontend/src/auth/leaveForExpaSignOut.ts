import type { Api } from '../api/types'
import { rememberReturnTo } from './returnTo'

const ADMIN_SIGN_IN = '/admin/sign-in'

/**
 * Takes the whole page to EXPA's sign-out (docs/auth.md, "Signing out").
 *
 * EXPA sends the browser back to our site, but always to the main part of it. So when
 * someone leaves from the Admin console's sign-in page, write that down first:
 * `ResumeSignIn` takes them back there.
 */
export function leaveForExpaSignOut(api: Api, pathname: string): void {
  rememberReturnTo(pathname === ADMIN_SIGN_IN ? ADMIN_SIGN_IN : null)
  api.signOutOfExpa?.()
}
