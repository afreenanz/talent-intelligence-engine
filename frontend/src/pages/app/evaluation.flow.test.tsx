import { screen, within } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { setupServer } from 'msw/node'

import { renderApp } from '@/test/renderApp'

const server = setupServer(
  http.post('/api/v1/auth/refresh', () => HttpResponse.json({ access_token: 'a', refresh_token: 'r2', expires_in: 900 })),
  http.get('/api/v1/auth/me', () => HttpResponse.json({ id: '1', email: 'admin@example.com', is_active: true, is_admin: true, created_at: '' })),
  http.get('/api/v1/evaluations', () => HttpResponse.json([])),
  http.get('/api/v1/ops/metrics', () => HttpResponse.json({
    since: '2026-12-01T06:00:00Z', uptime_seconds: 600, requests: 200, client_errors: 7, server_errors: 1, server_error_rate: 0.005,
    routes: [
      { method: 'POST', route: '/api/v1/jobs/search', requests: 150, status_2xx: 149, status_3xx: 0, status_4xx: 0, status_5xx: 1, p50_ms: 61.2, p95_ms: 140 },
      { method: 'GET', route: '/api/v1/jobs/{job_id}', requests: 50, status_2xx: 43, status_3xx: 0, status_4xx: 7, status_5xx: 0, p50_ms: 8.4, p95_ms: null },
    ],
  })),
)
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
beforeEach(() => localStorage.setItem('tie.refresh', 'r1'))
afterAll(() => server.close())

it('shows live request and error counts for admins', async () => {
  renderApp('/app/evaluation')
  const section = await screen.findByRole('region', { name: 'Service health' })
  expect(await within(section).findByText('0.50%')).toBeInTheDocument()
  const row = within(section).getByRole('row', { name: /jobs\/search/ })
  expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['150', '0', '1', '61.2 ms', '140 ms'])
  const other = within(section).getByRole('row', { name: /\{job_id\}/ })
  expect(within(other).getAllByRole('cell').at(-1)).toHaveTextContent('–')
})
