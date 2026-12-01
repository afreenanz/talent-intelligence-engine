import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { Notice, PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { MAX_COMPARE, useSavedJobs, useSimilarToSaved } from '@/features/jobs/api'
import { JobFacts, JobRow, ListSkeleton, SaveButton } from '@/features/jobs/components'
import { ago } from '@/lib/format'

export default function Saved() {
  const saved = useSavedJobs()
  const navigate = useNavigate()
  const [picked, setPicked] = useState<string[]>([])
  const items = saved.data?.pages.flatMap((p) => p.items) ?? []
  const similar = useSimilarToSaved(items.length > 0)
  const header = (
    <PageHeader title="Saved" actions={items.length > 1 && (
      <Button disabled={picked.length < 2} onClick={() => navigate(`/app/compare?ids=${picked.join(',')}`)}>
        Compare{picked.length ? ` ${picked.length}` : ''}
      </Button>
    )}>
      Jobs you bookmarked, newest first.{items.length > 1 && ` Tick 2–${MAX_COMPARE} to compare them.`}
    </PageHeader>
  )

  if (saved.isPending) return <div className="max-w-4xl">{header}<ListSkeleton rows={3} /></div>
  if (saved.isError) {
    return (
      <div className="max-w-4xl">{header}
        <Notice tone="error" title="Couldn’t load saved jobs" action={<Button variant="outline" onClick={() => saved.refetch()}>Try again</Button>}>
          {saved.error.message}
        </Notice>
      </div>
    )
  }
  if (!items.length) {
    return (
      <div className="max-w-4xl">{header}
        <Notice title="Nothing saved yet" action={<Button asChild><Link to="/app/recommendations">See your matches</Link></Button>}>
          Use the bookmark on any job to keep it here.
        </Notice>
      </div>
    )
  }
  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < MAX_COMPARE ? [...p, id] : p))
  return (
    <div className="max-w-4xl">
      {header}
      <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
        {items.map(({ job, saved_at }) => {
          const checked = picked.includes(job.id)
          const full = !checked && picked.length >= MAX_COMPARE
          return (
            <li key={job.id} className="relative flex items-start gap-4 px-5 py-4 hover:bg-muted/40">
              {items.length > 1 && (
                <input type="checkbox" checked={checked} disabled={full} onChange={() => toggle(job.id)}
                  aria-label={`Compare ${job.title} at ${job.company}`}
                  title={full ? `You can compare up to ${MAX_COMPARE} jobs` : undefined}
                  className="relative z-[1] mt-1 size-4 shrink-0 accent-[var(--signal)]" />
              )}
              <div className="min-w-0 flex-1">
                <h2 className="font-semibold tracking-tight">
                  <Link to={`/app/jobs/${job.id}`} className="after:absolute after:inset-0 hover:underline">{job.title}</Link>
                </h2>
                <p className="text-small">{job.company}</p>
                <JobFacts job={job} className="mt-1" />
                {job.status !== 'active' && <p className="mt-2 text-micro text-rose">No longer open</p>}
              </div>
              <div className="relative z-[1] flex items-center gap-3">
                <time dateTime={saved_at} className="hidden text-micro text-muted-foreground sm:block">Saved {ago(saved_at)}</time>
                <SaveButton jobId={job.id} />
              </div>
            </li>
          )
        })}
      </ul>
      {saved.hasNextPage && (
        <Button variant="outline" className="mt-4" disabled={saved.isFetchingNextPage} onClick={() => saved.fetchNextPage()}>
          {saved.isFetchingNextPage ? 'Loading…' : 'Show more'}
        </Button>
      )}

      <section aria-labelledby="similar" className="mt-12">
        <h2 id="similar" className="font-semibold tracking-tight">More like these</h2>
        <p className="mt-1 text-small text-muted-foreground">Open jobs closest in meaning to the ones you saved, ranked for you.</p>
        <div className="mt-4">
          {similar.isPending ? <ListSkeleton rows={2} />
            : similar.isError ? (
              <Notice tone="error" title="Couldn’t find similar jobs"
                action={<Button variant="outline" onClick={() => similar.refetch()}>Try again</Button>}>
                {similar.error.message}
              </Notice>
            ) : similar.data.results.length === 0 ? (
              <Notice title="Nothing similar is open right now">Check back after new jobs are added.</Notice>
            ) : (
              <ol className="divide-y divide-line overflow-hidden rounded-lg border border-line">
                {similar.data.results.map((hit, i) => (
                  <JobRow key={hit.job_id} hit={hit} rank={i + 1} ctx={{ searchLogId: similar.data.search_log_id, position: i + 1 }} />
                ))}
              </ol>
            )}
        </div>
      </section>
    </div>
  )
}
