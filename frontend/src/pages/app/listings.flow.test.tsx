import { screen, waitFor, within } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { setupServer } from 'msw/node'

import { renderApp } from '@/test/renderApp'

const job = (id: string, title: string, source: string, apply_url: string | null) => ({
  id, title, company: source === 'synthetic_v1' ? 'Sample Co' : 'Okta', location: 'Bengaluru, India', city: 'Bengaluru',
  location_type: null, employment_type: null, salary_min: null, salary_max: null, salary_currency: null,
  experience_min: 5, experience_max: null, status: 'active', listed_at: '2026-12-01T00:00:00Z', expires_at: null,
  source, apply_url,
})
const real = job('r1', 'Staff Engineer', 'greenhouse:okta', 'https://job-boards.greenhouse.io/okta/jobs/1')
const sample = job('s1', 'Backend Engineer', 'synthetic_v1', null)
const bodies: { filters: Record<string, unknown> }[] = []

const server = setupServer(
  http.post('/api/v1/auth/refresh', () => HttpResponse.json({ access_token: 'a', refresh_token: 'r2', expires_in: 900 })),
  http.get('/api/v1/auth/me', () => HttpResponse.json({ id: '1', email: 'a@example.com', is_active: true, is_admin: false, created_at: '' })),
  http.get('/api/v1/candidates/me/searches', () => HttpResponse.json([])),
  http.get('/api/v1/saved-jobs', () => HttpResponse.json({ items: [], next_cursor: null })),
  http.get('/api/v1/applications', () => HttpResponse.json([])),
  http.get('/api/v1/candidates/me', () => HttpResponse.json({ skills: [] })),
  http.post('/api/v1/jobs/search', async ({ request }) => {
    bodies.push((await request.json()) as never)
    return HttpResponse.json({
      results: [real, sample].map((j) => ({ job_id: j.id, title: j.title, company: j.company, score: 0.7, explanation: [], job: j })),
      mode: 'hybrid', ranking: 'features', search_log_id: 'l', used_profile: false, timings_ms: {},
    })
  }),
  http.get('/api/v1/jobs/r1', () => HttpResponse.json({ ...real, description: 'Build identity services.', posted_at: null, external_id: '1', skills: [] })),
  http.get('/api/v1/jobs/s1', () => HttpResponse.json({ ...sample, description: 'Build payment services.', posted_at: null, external_id: 's1', skills: [] })),
)
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
beforeEach(() => { localStorage.setItem('tie.refresh', 'r1'); bodies.length = 0 })
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

it('labels real and sample listings, and sends the listings filter from the URL', async () => {
  renderApp('/app/search?q=engineer&listing=real')
  await screen.findByRole('link', { name: 'Staff Engineer' })
  await waitFor(() => expect(bodies[0].filters).toEqual({ listing: 'real' }))
  const [first, second] = screen.getAllByRole('listitem').filter((li) => li.querySelector('h3'))
  expect(within(first).getByText('Real listing')).toBeInTheDocument()
  expect(within(second).getByText('Sample listing')).toBeInTheDocument()
})

it('links a real job to the company posting', async () => {
  renderApp('/app/jobs/r1')
  const apply = await screen.findByRole('link', { name: /Apply on company site/ })
  expect(apply).toHaveAttribute('href', 'https://job-boards.greenhouse.io/okta/jobs/1')
  expect(apply).toHaveAttribute('target', '_blank')
  expect(apply).toHaveAttribute('rel', 'noopener noreferrer')
  expect(screen.getByText(/From Okta’s careers page, via Greenhouse/)).toBeInTheDocument()
})

it('says plainly when a job is a sample', async () => {
  renderApp('/app/jobs/s1')
  expect(await screen.findByText(/Sample listing: generated for this demo/)).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /Apply on company site/ })).toBeNull()
})
