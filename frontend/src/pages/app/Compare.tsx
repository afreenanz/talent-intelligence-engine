import { Check, Minus } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { Notice, PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { MAX_COMPARE, useCompare } from '@/features/jobs/api'
import { FitMeter, JobFacts, ListSkeleton } from '@/features/jobs/components'
import { FEATURE_LABEL, fitPoints } from '@/lib/format'
import type { ComparePair, SearchHit } from '@/lib/types'
import { cn } from '@/lib/utils'

/** ?ids=a,b,c → unique ids, in the order given. */
function parseIds(raw: string | null): string[] {
  return [...new Set((raw ?? '').split(',').map((s) => s.trim()).filter(Boolean))]
}

const points = fitPoints

export default function Compare() {
  const [params] = useSearchParams()
  const ids = parseIds(params.get('ids'))
  const compare = useCompare(ids)
  const header = (
    <PageHeader title="Compare">
      The same ranking as everywhere else, side by side, with the factors that put one job above the next.
    </PageHeader>
  )
  const pickMore = <Button asChild><Link to="/app/saved">Choose from saved jobs</Link></Button>

  if (ids.length < 2 || ids.length > MAX_COMPARE) {
    return (
      <div className="max-w-5xl">{header}
        <Notice title={ids.length > MAX_COMPARE ? `Pick at most ${MAX_COMPARE} jobs` : 'Pick two to five jobs'} action={pickMore}>
          Tick the jobs you want to compare on your Saved page, then choose Compare.
        </Notice>
      </div>
    )
  }
  if (compare.isPending) return <div className="max-w-5xl">{header}<ListSkeleton rows={ids.length} /></div>
  if (compare.isError) {
    return (
      <div className="max-w-5xl">{header}
        <Notice tone="error" title="Couldn’t compare these jobs"
          action={<Button variant="outline" onClick={() => compare.refetch()}>Try again</Button>}>
          {compare.error.message}
        </Notice>
      </div>
    )
  }

  const { jobs, pairs, unknown_job_ids: unknown } = compare.data
  const byId = new Map(jobs.map((j) => [j.job_id, j]))
  const factors = Object.keys(jobs[0]?.contributions ?? {})
  return (
    <div className="max-w-5xl">
      {header}
      {unknown.length > 0 && (
        <p role="status" className="mb-4 text-small text-muted-foreground">
          {unknown.length === 1 ? 'One job no longer exists' : `${unknown.length} jobs no longer exist`} and {unknown.length === 1 ? 'was' : 'were'} left out.
        </p>
      )}

      <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[repeat(auto-fit,minmax(14rem,1fr))]">
        {jobs.map((j, i) => <JobColumn key={j.job_id} hit={j} rank={i + 1} />)}
      </ol>

      <section aria-labelledby="gaps" className="mt-10">
        <h2 id="gaps" className="font-semibold tracking-tight">Why each ranks above the next</h2>
        <p className="mt-1 text-small text-muted-foreground">
          Points are fit-score points. Positive factors widen the lead; negative ones narrow it.
        </p>
        <ul className="mt-4 space-y-3">
          {pairs.map((p) => <PairCard key={`${p.higher_job_id}-${p.lower_job_id}`} pair={p} byId={byId} />)}
        </ul>
      </section>

      <section aria-labelledby="factors" className="mt-10">
        <h2 id="factors" className="font-semibold tracking-tight">Factor by factor</h2>
        <div className="mt-4 overflow-x-auto rounded-lg border border-line">
          <table className="w-full min-w-[32rem] text-small">
            <caption className="sr-only">Points each factor adds to each job’s fit score</caption>
            <thead>
              <tr className="border-b border-line text-left text-muted-foreground">
                <th scope="col" className="px-4 py-2.5 font-normal">Factor</th>
                {jobs.map((j, i) => (
                  <th key={j.job_id} scope="col" className="px-4 py-2.5 text-right font-normal">
                    {i + 1}. {j.title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {factors.map((f) => {
                const best = Math.max(...jobs.map((j) => j.contributions?.[f] ?? 0))
                return (
                  <tr key={f}>
                    <th scope="row" className="px-4 py-2 text-left font-normal text-muted-foreground">{FEATURE_LABEL[f] ?? f}</th>
                    {jobs.map((j) => {
                      const v = j.contributions?.[f] ?? 0
                      const unknownHere = j.missing_features?.includes(f)
                      return (
                        <td key={j.job_id} className={cn('tnum px-4 py-2 text-right', v === best && best > 0 && jobs.length > 1 && 'font-semibold')}>
                          {unknownHere ? '?' : `+${points(v)}`}
                        </td>
                      )
                    })}
                  </tr>
                )
              })}
              {jobs.some((j) => j.personalization) && (
                <tr>
                  <th scope="row" className="px-4 py-2 text-left font-normal text-muted-foreground">{FEATURE_LABEL.preferences}</th>
                  {jobs.map((j) => (
                    <td key={j.job_id} className="tnum px-4 py-2 text-right">
                      {(j.personalization ?? 0) >= 0 ? '+' : '−'}{points(j.personalization ?? 0)}
                    </td>
                  ))}
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-micro text-muted-foreground">“?” means the job or your profile doesn’t say, so the factor counts as neutral.</p>
      </section>
    </div>
  )
}

function JobColumn({ hit, rank }: { hit: SearchHit; rank: number }) {
  return (
    <li className="relative flex flex-col rounded-lg border border-line bg-card p-5">
      <div className="flex items-start justify-between gap-3">
        <span className="tnum text-small text-muted-foreground">{rank}</span>
        <FitMeter score={hit.score} />
      </div>
      <h3 className="mt-2 font-semibold tracking-tight">
        <Link to={`/app/jobs/${hit.job_id}`} className="hover:underline">{hit.title}</Link>
      </h3>
      <p className="text-small">{hit.company}</p>
      {hit.job && <JobFacts job={hit.job} className="mt-1" />}
      <SkillList label="You have" skills={hit.matched_skills} tone="have" />
      <SkillList label="You’re missing" skills={hit.missing_skills} tone="missing" />
    </li>
  )
}

function SkillList({ label, skills, tone }: { label: string; skills?: string[] | null; tone: 'have' | 'missing' }) {
  if (!skills?.length) return null
  const Icon = tone === 'have' ? Check : Minus
  return (
    <div className="mt-4">
      <p className="text-micro text-muted-foreground">{label}</p>
      <ul className="mt-1 space-y-0.5 text-small">
        {skills.map((s) => (
          <li key={s} className="flex gap-2">
            <Icon aria-hidden="true" className={cn('mt-0.5 size-3.5 shrink-0', tone === 'have' ? 'text-sage' : 'text-rose')} />{s}
          </li>
        ))}
      </ul>
    </div>
  )
}

function PairCard({ pair, byId }: { pair: ComparePair; byId: Map<string, SearchHit> }) {
  const hi = byId.get(pair.higher_job_id)
  const lo = byId.get(pair.lower_job_id)
  // Only the largest factors are listed; the rest is shown as one row so the numbers add up.
  const rest = pair.score_gap - pair.differences.reduce((sum, d) => sum + d.points, 0)
  const rows = Math.abs(rest) >= 0.0005 ? [...pair.differences, { feature: 'rest', points: rest }] : pair.differences
  const max = Math.max(...rows.map((d) => Math.abs(d.points)), 0.0001)
  return (
    <li className="rounded-lg border border-line p-5">
      <p className="text-small">
        <span className="font-semibold">{hi?.title}</span> ranks above <span className="font-semibold">{lo?.title}</span> by{' '}
        <span className="font-semibold">{points(pair.score_gap)}</span> points.
      </p>
      {pair.differences.length === 0 ? (
        <p className="mt-2 text-small text-muted-foreground">They score almost the same on every factor.</p>
      ) : (
        <ul className="mt-3 space-y-2">
          {rows.map((d) => (
            <li key={d.feature} className="grid grid-cols-[9.5rem_1fr_3rem] items-center gap-3 text-small">
              <span className="text-muted-foreground">{d.feature === 'rest' ? 'Everything else' : FEATURE_LABEL[d.feature] ?? d.feature}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
                <span className={cn('block h-full rounded-full', d.points > 0 ? 'bg-foreground/70' : 'bg-rose/70')}
                  style={{ width: `${(Math.abs(d.points) / max) * 100}%` }} />
              </span>
              <span className="text-right">{d.points > 0 ? '+' : '−'}{points(d.points)}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}
