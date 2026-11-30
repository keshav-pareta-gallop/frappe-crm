import { describe, it, expect } from 'vitest'
import {
  STALE_DEALS_SENTINEL,
  staleDealsFilter,
  staleDealsRoute,
  staleDealsCacheKey,
} from '@/utils/staleDeals'

describe('staleDealsFilter', () => {
  it('scopes the list to exactly the given deal names', () => {
    expect(staleDealsFilter(['CRM-DEAL-0001', 'CRM-DEAL-0002'])).toEqual({
      name: ['in', ['CRM-DEAL-0001', 'CRM-DEAL-0002']],
    })
  })

  it('uses a sentinel for an empty list so no deals (not all) are shown', () => {
    expect(staleDealsFilter([])).toEqual({
      name: ['in', [STALE_DEALS_SENTINEL]],
    })
    expect(STALE_DEALS_SENTINEL).toBe('__no_stale_deals__')
  })

  it('treats a missing response as empty', () => {
    expect(staleDealsFilter(null)).toEqual({
      name: ['in', [STALE_DEALS_SENTINEL]],
    })
  })
})

describe('staleDealsRoute', () => {
  it('opens the Deals list view with the stale flag', () => {
    expect(staleDealsRoute()).toEqual({
      name: 'Deals',
      params: { viewType: 'list' },
      query: { stale: '1' },
    })
  })

  it('carries the dashboard user filter when set', () => {
    expect(staleDealsRoute('anita@acme.com').query).toEqual({
      stale: '1',
      user: 'anita@acme.com',
    })
  })
})

describe('staleDealsCacheKey', () => {
  it('is stable for the same set regardless of order', () => {
    expect(staleDealsCacheKey(['b', 'a'], 'u')).toBe(
      staleDealsCacheKey(['a', 'b'], 'u'),
    )
  })

  it('changes when the set or the user changes', () => {
    const base = staleDealsCacheKey(['a', 'b'], 'u')
    expect(staleDealsCacheKey(['a', 'c'], 'u')).not.toBe(base)
    expect(staleDealsCacheKey(['a'], 'u')).not.toBe(base)
    expect(staleDealsCacheKey(['a', 'b'], 'v')).not.toBe(base)
    expect(staleDealsCacheKey([], '')).toMatch(/^stale:/)
  })
})
