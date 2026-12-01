import { render, screen } from '@testing-library/react'

import { ActionText, Steps } from './parts'

const change = { tool: 'update_candidate_preferences', arguments: { key: 'location_type', value: { value: 'onsite' } }, summary: '' }

it('names the preference a change replaces', () => {
  render(<ActionText action={{ ...change, current: { value: { value: 'remote' }, stated_by_user: true } }} />)
  expect(screen.getByText('On-site')).toBeInTheDocument()
  expect(screen.getByText(/This replaces/)).toHaveTextContent('This replaces what you set earlier: Remote')
})

it('says when the replaced value was learned, and says nothing when there is nothing to replace', () => {
  const { rerender } = render(<ActionText action={{ ...change, current: { value: { value: 'hybrid' }, stated_by_user: false } }} />)
  expect(screen.getByText(/This replaces/)).toHaveTextContent('learned from your activity: Hybrid')
  rerender(<ActionText action={{ ...change, current: null }} />)
  expect(screen.queryByText(/This replaces/)).toBeNull()
  rerender(<ActionText action={{ ...change, current: { value: { value: 'onsite' }, stated_by_user: true } }} />)
  expect(screen.queryByText(/This replaces/)).toBeNull() // same value: no conflict to name
})

it('labels the new tools in the step list', () => {
  render(<Steps calls={[
    { tool: 'compare_jobs', arguments: {}, ok: true },
    { tool: 'find_similar_to_saved', arguments: {}, ok: true },
  ]} />)
  expect(screen.getByText('Compared jobs')).toBeInTheDocument()
  expect(screen.getByText('Found jobs like your saved ones')).toBeInTheDocument()
})
