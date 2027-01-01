import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

// How long `findBy...` and `waitFor` wait. The default, 1 second, is too short on a busy
// computer or on GitHub, and a random failure there would block a deploy.
configure({ asyncUtilTimeout: 4000 })

// Vitest globals are off, so Testing Library cannot register this itself.
afterEach(() => cleanup())
