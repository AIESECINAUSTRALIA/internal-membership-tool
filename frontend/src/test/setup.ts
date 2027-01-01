import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// How long `findBy...` and `waitFor` wait. The default, 1 second, is too short on a busy
// computer or on GitHub, and a random failure there would block a deploy.
configure({ asyncUtilTimeout: 4000 })

// Every test runs as if today were Thursday 15 October 2026, like the backend's tests. On the
// real date some failed around 1 January, when the mock terms end and start. Only the date is
// faked, so waiting for the page still works.
vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-10-15T12:00:00') })

// Vitest globals are off, so Testing Library cannot register this itself.
afterEach(() => cleanup())
