/**
 * Signs the browser out of EXPA, using a small window that closes itself
 * (docs/auth.md, "Signing out").
 *
 * Why a window: EXPA only signs someone out when the browser visits its sign-out page,
 * and that page can't send them back to us. Loading it hidden inside our page doesn't work
 * either, because browsers then hold back EXPA's cookie.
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
    } else if (showsAnotherSite(popup)) {
      window.clearInterval(timer)
      popup.close()
    } else if (performance.now() - startedAt > GIVE_UP_AFTER_MS) {
      // Left open on purpose, so the person can see that it didn't finish.
      window.clearInterval(timer)
    }
  }, CHECK_EVERY_MS)
}

/** Browsers refuse to say which address a window is on once it shows another site. Here
 * that means EXPA's page has arrived, so the sign-out is done. */
function showsAnotherSite(popup: Window): boolean {
  try {
    void popup.location.href
    return false
  } catch {
    return true
  }
}
