/**
 * The rules Firebase Hosting follows on a deployment (frontend/firebase.json), checked
 * here because a dropped rule breaks sign-in or security only once it's live.
 * What each rule is for: docs/deployment.md, "The Firebase Hosting rules".
 */
import { describe, expect, it } from 'vitest'

import projects from '../../.firebaserc?raw'
import config from '../../firebase.json'

const { hosting } = config

/** Every address except the API and the hashed assets. */
const PAGES = '!/@(api|assets)/**'

/** The headers set for one `source` pattern, as { name: value }. */
function headersFor(source: string): Record<string, string> {
  const rule = hosting.headers.find((entry) => entry.source === source)
  return Object.fromEntries((rule?.headers ?? []).map(({ key, value }) => [key, value]))
}

/** The Content-Security-Policy as { directive: [allowed sources] }. */
function contentSecurityPolicy(): Record<string, string[]> {
  const policy = headersFor('**')['Content-Security-Policy'] ?? ''
  return Object.fromEntries(
    policy.split(';').map((directive) => {
      const [name, ...sources] = directive.trim().split(/\s+/)
      return [name, sources]
    }),
  )
}

describe('firebase.json', () => {
  it('sends /api to Cloud Run before the single-page-app fallback', () => {
    // Order matters: Firebase uses the first rewrite that matches.
    expect(hosting.rewrites).toEqual([
      {
        source: '/api/**',
        run: { serviceId: 'membership-tool-api', region: 'australia-southeast1' },
      },
      // Not for /assets: a missing file must be a 404, not the home page under its name.
      { source: '!/assets/**', destination: '/index.html' },
    ])
  })

  it('serves the Vite build, to the named site', () => {
    expect(hosting.public).toBe('dist')
    expect(hosting.target).toBe('app')

    const { targets } = JSON.parse(projects)
    expect(targets['aiesec-au-mt-dev'].hosting.app).toEqual(['membership-tool-firebase-dev'])
  })

  it('sets the security headers on every page', () => {
    const headers = headersFor('**')

    expect(headers['Strict-Transport-Security']).toMatch(/max-age=31536000/)
    expect(headers['X-Content-Type-Options']).toBe('nosniff')
    expect(headers['Referrer-Policy']).toBe('strict-origin-when-cross-origin')
    expect(headers['X-Frame-Options']).toBe('DENY')
  })

  it('only allows our own scripts and API calls', () => {
    const policy = contentSecurityPolicy()

    expect(policy['default-src']).toEqual(["'self'"])
    expect(policy['script-src']).toEqual(["'self'"])
    expect(policy['connect-src']).toEqual(["'self'"])
    expect(policy['object-src']).toEqual(["'none'"])
    expect(policy['base-uri']).toEqual(["'self'"])
    expect(policy['form-action']).toEqual(["'self'"])
    expect(policy['frame-ancestors']).toEqual(["'none'"])
  })

  it('allows the inline styles MUI adds while the app runs', () => {
    expect(contentSecurityPolicy()['style-src']).toEqual(["'self'", "'unsafe-inline'"])
  })

  it('always checks for a new page, and keeps the hashed assets', () => {
    // index.html names the current assets, so an old copy would load an old release.
    // Asset file names change with their content, so those can be kept. Only for a day,
    // because Firebase may put the same header on a 404 for a missing file: a longer time
    // could leave someone with a broken page after a rollback.
    expect(headersFor(PAGES)['Cache-Control']).toBe('no-cache')
    expect(headersFor('/assets/**')['Cache-Control']).toBe('public, max-age=86400')
  })

  it('never sets Cache-Control on API responses', () => {
    // The API sends `private, no-store` itself (backend/app/main.py). A rule here might
    // replace it and let one person's data be cached, so only these two may set it.
    const sources = hosting.headers
      .filter((entry) => entry.headers.some(({ key }) => key === 'Cache-Control'))
      .map((entry) => entry.source)

    expect(sources).toEqual([PAGES, '/assets/**'])
  })
})
