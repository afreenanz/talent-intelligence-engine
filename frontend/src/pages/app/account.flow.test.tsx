import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw'
import { setupServer } from 'msw/node'

import { renderApp } from '@/test/renderApp'

let email = 'a@example.com'
const deletes: unknown[] = []
const server = setupServer(
  http.post('/api/v1/auth/refresh', () => HttpResponse.json({ access_token: 'a', refresh_token: 'r2', expires_in: 900 })),
  http.get('/api/v1/auth/me', () => HttpResponse.json({ id: '1', email, is_active: true, is_admin: false, created_at: '' })),
  http.post('/api/v1/auth/logout', () => new HttpResponse(null, { status: 204 })),
  http.get('/api/v1/stats', () => HttpResponse.json({ active_jobs: 1, companies_hiring: 1, cities: 1, skills_tracked: 1, last_updated: null })),
  http.delete('/api/v1/auth/me', async ({ request }) => {
    const body = (await request.json()) as { password: string }
    deletes.push(body)
    return body.password === 'right-password'
      ? new HttpResponse(null, { status: 204 })
      : HttpResponse.json({ error: { code: 'incorrect_password', message: 'That password is incorrect', request_id: 'x' } }, { status: 400 })
  }),
)
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
beforeEach(() => { localStorage.setItem('tie.refresh', 'r1'); deletes.length = 0; email = 'a@example.com' })
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

it('deletes the account only with the right password, then signs out', async () => {
  renderApp('/app/account')
  await userEvent.click(await screen.findByRole('button', { name: 'Delete account' }))
  const field = screen.getByLabelText('Password')
  await userEvent.type(field, 'wrong-password')
  await userEvent.click(screen.getAllByRole('button', { name: 'Delete account' }).at(-1)!)
  expect(await screen.findByRole('alert')).toHaveTextContent('That password is incorrect')
  expect(localStorage.getItem('tie.refresh')).not.toBeNull() // still signed in after a wrong password

  await userEvent.clear(field)
  await userEvent.type(field, 'right-password')
  await userEvent.click(screen.getAllByRole('button', { name: 'Delete account' }).at(-1)!)
  expect(deletes).toEqual([{ password: 'wrong-password' }, { password: 'right-password' }])
  expect(localStorage.getItem('tie.refresh')).toBeNull()
})

it('does not offer deletion on the shared demo account', async () => {
  email = 'demo@example.com'
  renderApp('/app/account')
  expect(await screen.findByText('The shared demo account can’t be deleted.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Delete account' })).toBeNull()
})
