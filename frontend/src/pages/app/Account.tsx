import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/features/auth/context'
import { ApiError, api } from '@/lib/api'

const DEMO_EMAIL = 'demo@example.com'

export default function Account() {
  const { account, logout } = useAuth()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const isDemo = account?.email === DEMO_EMAIL

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api('/auth/me', { method: 'DELETE', body: { password } })
      // Leave the signed-in area first; signing out while on it would redirect to the sign-in page.
      navigate('/', { replace: true })
      await logout()
      qc.clear()
      toast('Your account and its data were deleted')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Couldn’t delete the account. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="max-w-3xl">
      <PageHeader title="Account">Signed in as {account?.email}.</PageHeader>
      <section aria-labelledby="delete" className="rounded-lg border border-rose/40 p-5">
        <h2 id="delete" className="font-semibold tracking-tight">Delete account</h2>
        <p className="mt-1 max-w-[62ch] text-small text-muted-foreground">
          Permanently removes your profile, résumés (including the uploaded files), saved jobs, applications,
          activity, preferences and assistant conversations. This can’t be undone.
        </p>
        {isDemo ? (
          <p className="mt-4 text-small">The shared demo account can’t be deleted.</p>
        ) : (
          <Dialog open={open} onOpenChange={(o) => { setOpen(o); setPassword(''); setError(null) }}>
            <DialogTrigger asChild>
              <Button variant="destructive" className="mt-4">Delete account</Button>
            </DialogTrigger>
            <DialogContent>
              <form onSubmit={submit}>
                <DialogHeader>
                  <DialogTitle>Delete your account?</DialogTitle>
                  <DialogDescription>Everything listed on the page is removed for good. Enter your password to confirm.</DialogDescription>
                </DialogHeader>
                <div className="mt-4 space-y-2">
                  <Label htmlFor="delete-password">Password</Label>
                  <Input id="delete-password" type="password" autoComplete="current-password" required
                    value={password} onChange={(e) => setPassword(e.target.value)}
                    aria-invalid={error ? true : undefined} aria-describedby={error ? 'delete-error' : undefined} />
                  {error && <p id="delete-error" role="alert" className="text-small text-rose">{error}</p>}
                </div>
                <DialogFooter className="mt-6">
                  <Button type="button" variant="outline" onClick={() => setOpen(false)}>Keep my account</Button>
                  <Button type="submit" variant="destructive" disabled={busy || !password}>
                    {busy ? 'Deleting…' : 'Delete account'}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        )}
      </section>
    </div>
  )
}
