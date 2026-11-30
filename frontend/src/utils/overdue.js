// Overdue rules for CRM Tasks — kept in step with get_overdue_conditions in crm_task.py:
// a task is overdue when it has a due date in the past and is not Done or Canceled.

export const CLOSED_TASK_STATUSES = ['Done', 'Canceled']

const MINUTE = 60 * 1000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/**
 * Convert a Date, timestamp or Frappe datetime string ("YYYY-MM-DD HH:mm:ss") to a Date.
 * Strings without a timezone are read as local time. Returns null for empty or invalid input.
 */
export function toDate(value) {
  if (value === null || value === undefined || value === '') return null
  let date
  if (value instanceof Date) {
    date = new Date(value.getTime())
  } else if (typeof value === 'number') {
    date = new Date(value)
  } else {
    date = new Date(String(value).trim().replace(' ', 'T'))
  }
  return isNaN(date.getTime()) ? null : date
}

export function isOverdue(task, now = new Date()) {
  if (!task || CLOSED_TASK_STATUSES.includes(task.status)) return false
  const due = toDate(task.due_date)
  const current = toDate(now)
  if (!due || !current) return false
  return due.getTime() < current.getTime()
}

/** Milliseconds since the due date, never less than one minute. */
export function getOverdueDuration(due, now = new Date()) {
  const dueDate = toDate(due)
  const current = toDate(now)
  if (!dueDate || !current) return MINUTE
  return Math.max(current.getTime() - dueDate.getTime(), MINUTE)
}

/** "Overdue 15m", "Overdue 3h" or "Overdue 2d", floored to the largest unit. */
export function formatOverdueLabel(due, now = new Date()) {
  const duration = getOverdueDuration(due, now)
  if (duration < HOUR) return `Overdue ${Math.floor(duration / MINUTE)}m`
  if (duration < DAY) return `Overdue ${Math.floor(duration / HOUR)}h`
  return `Overdue ${Math.floor(duration / DAY)}d`
}
