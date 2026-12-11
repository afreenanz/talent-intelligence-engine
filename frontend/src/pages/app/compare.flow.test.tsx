import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw'
import { setupServer } from 'msw/node'

import { renderApp } from '@/test/renderApp'

const job = (id: string, title: string) => ({
  id, title, company: 'Acme', location: null, city: 'Pune', location_type: 'onsite', employment_type: 'full_time',
  salary_min: null, salary_max: null, salary_currency: 'INR', experience_min: null, experience_max: null,
  status: 'active', listed_at: '2026-11-10T00:00:00Z', expires_at: null, source: 'synthetic_v1', apply_url: null,
})
const hit = (id: string, title: string, score: number, skills: { have: string[]; missing: string[] }, req: number) => ({
  job_id: id, title, company: 'Acme', score, explanation: [], personalization: 0, missing_features: ['salary_fit'],
  contributions: { required_skill_coverage: req, salary_fit: 0.05, recency: 0.04 },
  matched_skills: skills.have, missing_skills: skills.missing, job: job(id, title),
})
const compareBodies: unknown[] = []

const server = setupServer(
  http.post('/api/v1/auth/refresh', () => HttpResponse.json({ access_token: 'a', refresh_token: 'r2', expires_in: 900 })),
  http.get('/api/v1/auth/me', () => HttpResponse.json({ id: '1', email: 'a@example.com', is_active: true, is_admin: false, created_at: '' })),
  http.post('/api/v1/jobs/compare', async ({ request }) => {
    compareBodies.push(await request.json())
    return HttpResponse.json({
      jobs: [
        hit('j1', 'Python Engineer', 0.62, { have: ['Python', 'SQL'], missing: [] }, 0.3),
        hit('j2', 'Java Developer', 0.41, { have: [], missing: ['Java'] }, 0.1),
      ],
      pairs: [{
        higher_job_id: 'j1', lower_job_id: 'j2', score_gap: 0.21,
        differences: [{ feature: 'required_skill_coverage', points: 0.2 }, { feature: 'preferences', points: -0.004 }],
        summary: 'Python Engineer at Acme ranks above Java Developer at Acme by 0.21.',
      }],
      unknown_job_ids: ['gone'],
      weights_version: 'weighted_v1',
    })
  }),
  http.get('/api/v1/saved-jobs', () => HttpResponse.json({
    items: ['j1', 'j2', 'j3'].map((id, i) => ({ saved_at: '2026-11-20T00:00:00Z', job: job(id, `Saved job ${i + 1}`) })),
    next_cursor: null,
  })),
  http.get('/api/v1/jobs/similar-to-saved', () => HttpResponse.json({
    results: [{ ...hit('s1', 'Similar Role', 0.55, { have: [], missing: [] }, 0.2), explanation: ['Matches 1 of 1 required skills (Python)'] }],
    mode: 'dense', ranking: 'features', search_log_id: 'log-s', used_profile: false, timings_ms: {},
    based_on: [{ job_id: 'j1', title: 'Saved job 1', company: 'Acme' }],
  })),
)
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
beforeEach(() => { localStorage.setItem('tie.refresh', 'r1'); compareBodies.length = 0 })
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

it('compares the jobs in the URL: ranks, skills, the gap and the factor table', async () => {
  renderApp('/app/compare?ids=j2,j1,gone,j1')
  await screen.findByRole('link', { name: 'Python Engineer' })
  expect(compareBodies[0]).toEqual({ job_ids: ['j2', 'j1', 'gone'] }) // duplicates removed
  expect(screen.getByRole('status')).toHaveTextContent('One job no longer exists and was left out.')

  const cards = screen.getAllByRole('listitem').filter((li) => li.querySelector('h3'))
  expect(within(cards[0]).getByText('Python Engineer')).toBeInTheDocument()
  expect(within(cards[0]).getByText('62')).toBeInTheDocument()
  expect(within(cards[1]).getByText('Java')).toBeInTheDocument() // missing skill

  const gaps = screen.getByRole('region', { name: 'Why each ranks above the next' })
  expect(gaps.querySelector('li > p')).toHaveTextContent('Python Engineer ranks above Java Developer by 21 points.')
  expect(within(gaps).getByText('+20')).toBeInTheDocument()
  expect(within(gaps).getByText('−0.4')).toBeInTheDocument() // small gaps keep a decimal
  // listed factors (+20, −0.4) don't cover the whole 21-point gap: the remainder gets its own row
  const rest = within(gaps).getByText('Everything else').closest('li')!
  expect(rest).toHaveTextContent('+1.4')

  const table = screen.getByRole('table')
  const row = within(table).getByRole('row', { name: /Required skills/ })
  expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['+30', '+10'])
  expect(within(within(table).getByRole('row', { name: /Salary/ })).getAllByRole('cell')[0]).toHaveTextContent('?')
})

it('asks for two to five jobs when the URL has fewer', async () => {
  renderApp('/app/compare?ids=j1')
  expect(await screen.findByText('Pick two to five jobs')).toBeInTheDocument()
  expect(compareBodies).toHaveLength(0)
})

it('picks saved jobs to compare and shows jobs like them', async () => {
  renderApp('/app/saved')
  const compare = await screen.findByRole('button', { name: 'Compare' })
  expect(compare).toBeDisabled()
  await userEvent.click(screen.getByRole('checkbox', { name: 'Compare Saved job 1 at Acme' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'Compare Saved job 3 at Acme' }))
  await userEvent.click(screen.getByRole('button', { name: 'Compare 2' }))
  // Wait for the request itself: the heading renders before the query fires.
  await waitFor(() => expect(compareBodies[0]).toEqual({ job_ids: ['j1', 'j3'] }))
})

it('lists jobs similar to the saved ones', async () => {
  renderApp('/app/saved')
  const section = await screen.findByRole('region', { name: 'More like these' })
  expect(await within(section).findByRole('link', { name: 'Similar Role' })).toBeInTheDocument()
})
