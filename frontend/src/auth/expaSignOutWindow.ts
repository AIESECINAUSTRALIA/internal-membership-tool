/**
 * Signs the browser out of EXPA, using a small window that closes itself
 * (docs/auth.md, "Signing out").
 *
 * Why a window: EXPA only signs someone out when the browser visits its sign-out page,
 * and we can't rely on that page to send them back to us. Loading it hidden inside our page
 * doesn't work either, because browsers then hold back EXPA's cookie.
 */

const CHECK_EVERY_MS = 100
const GIVE_UP_AFTER_MS = 15_000

/** Opens the window, empty for now. Call it straight from the click: browsers block
 * windows opened later. Returns null if the browser blocked it. */
export function openExpaSignOutWindow(): Window | null {
  const popup = window.open('', 'expa-sign-out', 'popup,width=480,height=600')
  if (popup) {
    popup.document.title = 'Signing out'
    popup.document.body.textContent = 'Signing you out of EXPA…'
  }
  return popup
}

/** Sends the window to EXPA's sign-out page, and closes it when EXPA has answered. */
export function signOutOfExpaIn(popup: Window, url: string): void {
  popup.location.replace(url)
  const startedAt = performance.now()

  const timer = window.setInterval(() => {
    if (popup.closed) {
      window.clearInterval(timer)
    } else if (expaHasAnswered(popup, url)) {
      window.clearInterval(timer)
      popup.close()
    } else if (performance.now() - startedAt > GIVE_UP_AFTER_MS) {
      // Left open on purpose, so the person can see that it didn't finish.
      window.clearInterval(timer)
    }
  }, CHECK_EVERY_MS)
}

/**
 * True once EXPA has answered. Until then the window is blank. Afterwards it shows one of:
 *
 * - EXPA's site. Browsers refuse to tell us another site's address, so reading it fails.
 * - Our own site, because EXPA can send the window back to us after signing out.
 *
 * If it shows our sign-out address instead, our backend failed before reaching EXPA. That
 * isn't finished, so the window stays open.
 */
function expaHasAnswered(popup: Window, signOutUrl: string): boolean {
  const signOutAddress = new URL(signOutUrl, window.location.href).href
  try {
    const address = popup.location.href
    return address !== 'about:blank' && address !== signOutAddress
  } catch {
    return true
  }
}
