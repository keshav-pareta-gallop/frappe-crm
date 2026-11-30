// Helpers for the Dashboard "Stale deals" card drill-down.
// The backend (crm.api.dashboard.get_stale_deal_names) returns the exact deal
// names behind the card count; the Deals list is scoped to them via
// ViewControls `filters` -> crm.api.doc.get_data `default_filters`.

// `name in []` would match nothing in SQL but some query builders drop an
// empty IN clause entirely (showing ALL deals) — so use a sentinel that can
// never be a real deal name.
export const STALE_DEALS_SENTINEL = '__no_stale_deals__'

export function staleDealsFilter(names) {
  const list = Array.isArray(names) ? names : []
  return { name: ['in', list.length ? list : [STALE_DEALS_SENTINEL]] }
}

export function staleDealsRoute(user) {
  const query = { stale: '1' }
  if (user) query.user = user
  return { name: 'Deals', params: { viewType: 'list' }, query }
}

// Stable short key for a set of deal names (djb2). ViewControls caches its list
// resource per key and reloads a cached one with its previous params, so the
// key must change whenever the stale set changes.
export function staleDealsCacheKey(names, user) {
  const list = Array.isArray(names) ? [...names].sort() : []
  let hash = 5381
  for (const ch of list.join('\u0000')) {
    hash = ((hash << 5) + hash + ch.charCodeAt(0)) >>> 0
  }
  return `stale:${user || ''}:${list.length}:${hash.toString(36)}`
}
