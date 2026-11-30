// Pure helpers for the task "Overdue" indicator and quick filter.
//
// The overdue rule mirrors crm/api/dashboard.py::get_overdue_tasks:
//   due_date is set AND due_date < now AND status not in (Done, Canceled)
//
// Dates are handled as naive "YYYY-MM-DD HH:mm:ss" strings, the format CRM
// Task.due_date is stored in (system timezone). Callers that need to be exact
// across timezones should pass `now` already expressed in the system timezone,
// e.g. dayjs().tz(systemTimezone).format('YYYY-MM-DD HH:mm:ss').
//
// `dayjs` core is imported directly (it is a frappe-ui dependency) so this
// module stays free of frappe-ui side effects and can be unit-tested.
import dayjs from 'dayjs'

export const CLOSED_TASK_STATUSES = ['Done', 'Canceled']
export const OPEN_TASK_STATUSES = ['Backlog', 'Todo', 'In Progress']
export const DATETIME_FORMAT = 'YYYY-MM-DD HH:mm:ss'

// A default_filters fragment that can never match a row ("name" is always
// set). Used when the user's filters and the overdue rule don't intersect.
const MATCH_NOTHING = { name: ['is', 'not set'] }

function toDayjs(value) {
  if (value === undefined || value === null || value === '') return null
  const d = dayjs(value)
  return d.isValid() ? d : null
}

function nowDayjs(now) {
  return toDayjs(now ?? new Date()) || dayjs()
}

export function isOverdue(task, now = new Date()) {
  if (!task) return false
  const due = toDayjs(task.due_date)
  if (!due) return false
  if (CLOSED_TASK_STATUSES.includes(task.status)) return false
  return due.isBefore(nowDayjs(now))
}

export function formatOverdue(dueDate, now = new Date()) {
  const due = toDayjs(dueDate)
  if (!due) return ''
  const current = nowDayjs(now)
  if (!due.isBefore(current)) return ''
  const minutes = Math.floor(current.diff(due, 'second') / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h`
  return `${Math.floor(hours / 24)}d`
}

export function overdueLabel(task, now = new Date()) {
  if (!isOverdue(task, now)) return ''
  return `Overdue · ${formatOverdue(task.due_date, now)}`
}

// ---------------------------------------------------------------------------
// Quick filter
// ---------------------------------------------------------------------------

function likeToRegExp(pattern) {
  const escaped = String(pattern).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`^${escaped.replace(/%/g, '.*').replace(/_/g, '.')}$`, 'i')
}

function asList(value) {
  if (Array.isArray(value)) return value
  if (typeof value === 'string') return value.split(',').map((v) => v.trim())
  return [value]
}

// Evaluates a ViewControls filter value (`'x'` or `[operator, value]`, as
// produced by Filter.vue parseFilters) against a candidate value.
// Returns true/false, or null when the operator can't be evaluated client-side.
function matchesFilter(filter, candidate) {
  if (!Array.isArray(filter)) return filter === candidate
  const [operator, value] = filter
  switch (String(operator).toLowerCase()) {
    case '=':
    case 'equals':
      return value === candidate
    case '!=':
      return value !== candidate
    case 'in':
      return asList(value).includes(candidate)
    case 'not in':
      return !asList(value).includes(candidate)
    case 'like':
      return likeToRegExp(value).test(candidate)
    case 'not like':
      return !likeToRegExp(value).test(candidate)
    case 'is':
      if (value === 'set') return Boolean(candidate)
      if (value === 'not set') return !candidate
      return null
    default:
      return null
  }
}

function resolveMe(filter, user) {
  if (!user) return filter
  if (filter === '@me') return user
  if (Array.isArray(filter)) {
    const [operator, value] = filter
    if (Array.isArray(value)) {
      return [operator, value.map((v) => (v === '@me' ? user : v))]
    }
    if (typeof value === 'string' && value.includes('@me')) {
      return [operator, value.replace('@me', user)]
    }
  }
  return filter
}

function hasFilter(filters, key) {
  return (
    Object.prototype.hasOwnProperty.call(filters, key) &&
    filters[key] !== undefined &&
    filters[key] !== null &&
    filters[key] !== ''
  )
}

// -> filter value, or null when nothing can match
function buildStatusFilter(current) {
  const notClosed = ['not in', [...CLOSED_TASK_STATUSES]]
  if (current === undefined) return notClosed
  const results = OPEN_TASK_STATUSES.map((s) => matchesFilter(current, s))
  if (results.some((r) => r === null)) return notClosed
  const allowed = OPEN_TASK_STATUSES.filter((_, i) => results[i])
  if (!allowed.length) return null
  if (allowed.length === OPEN_TASK_STATUSES.length) return notClosed
  return ['in', allowed]
}

// -> filter value, or null when nothing can match
function buildDueDateFilter(current, now) {
  const upper = ['<', now.format(DATETIME_FORMAT)]
  // "between" is inclusive, so the last overdue second is now - 1s
  const lastOverdue = now.subtract(1, 'second').format(DATETIME_FORMAT)
  if (current === undefined) return upper

  if (!Array.isArray(current)) {
    const d = toDayjs(current)
    if (!d) return upper
    return d.isBefore(now) ? current : null
  }

  const [operator, value] = current
  switch (String(operator).toLowerCase()) {
    case 'between': {
      const [from, to] = asList(value)
      const fromD = toDayjs(from)
      if (fromD && !fromD.isBefore(now)) return null
      let toD = toDayjs(to)
      // a date-only upper bound covers the whole day
      if (toD && String(to).trim().length <= 10) toD = toD.endOf('day')
      if (toD && toD.isBefore(now)) return current
      return ['between', [from, lastOverdue]]
    }
    case '<':
    case '<=': {
      const d = toDayjs(value)
      if (!d) return upper
      return d.isBefore(now) ? current : upper
    }
    case '>':
    case '>=': {
      const d = toDayjs(value)
      if (!d) return upper
      if (!d.isBefore(now)) return null
      const from = operator === '>' ? d.add(1, 'second') : d
      if (!from.isBefore(now)) return null
      return ['between', [from.format(DATETIME_FORMAT), lastOverdue]]
    }
    case 'is':
      return value === 'not set' ? null : upper
    default:
      // e.g. timespan: can't be intersected in a single key, overdue wins
      return upper
  }
}

// -> filter value, undefined to leave as is, or null when nothing can match
function buildAssignedToFilter(current, { user, isManager, assignedTo }) {
  if (!isManager && user) {
    if (current === undefined) return user
    const match = matchesFilter(current, user)
    return match === false ? null : user
  }
  if (!assignedTo) return undefined
  if (current === undefined) return assignedTo
  const match = matchesFilter(current, assignedTo)
  return match === false ? null : assignedTo
}

/**
 * Builds the `default_filters` for the Tasks "Overdue" quick filter.
 *
 * crm.api.doc.get_data does `filters.update(default_filters)`, so a key set
 * here REPLACES the user's filter on that field. To keep the result the
 * intersection of the user's filters and the overdue rule, each key we set
 * already includes the user's condition on that field.
 *
 * @param {Object} currentFilters filters from ViewControls ({field: value | [op, value]})
 * @param {Object} options
 * @param {Date|string} [options.now] current time (system timezone ideally)
 * @param {string} [options.user] session user
 * @param {boolean} [options.isManager] Sales Manager / System Manager / Admin
 * @param {string} [options.assignedTo] user to scope to (dashboard deep link); managers only
 * @returns {Object} default_filters
 */
export function buildOverdueFilters(currentFilters = {}, options = {}) {
  const { now, user, isManager = false, assignedTo } = options
  const current = currentFilters || {}
  const currentNow = nowDayjs(now)
  const pick = (key) =>
    hasFilter(current, key) ? resolveMe(current[key], user) : undefined

  const status = buildStatusFilter(pick('status'))
  const due_date = buildDueDateFilter(pick('due_date'), currentNow)
  const assigned_to = buildAssignedToFilter(pick('assigned_to'), {
    user,
    isManager,
    assignedTo: assignedTo || undefined,
  })

  const filters = {
    status: status || ['not in', [...CLOSED_TASK_STATUSES]],
    due_date: due_date || ['<', currentNow.format(DATETIME_FORMAT)],
  }
  if (assigned_to) filters.assigned_to = assigned_to

  if (status === null || due_date === null || assigned_to === null) {
    if (assigned_to === null) filters.assigned_to = user || assignedTo
    return { ...filters, ...MATCH_NOTHING }
  }
  return filters
}

/** True when buildOverdueFilters returned a filter that matches no rows. */
export function isEmptyOverdueFilter(filters) {
  return Boolean(
    filters &&
    Array.isArray(filters.name) &&
    filters.name[0] === 'is' &&
    filters.name[1] === 'not set',
  )
}
