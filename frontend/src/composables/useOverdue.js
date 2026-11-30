// UI glue for the task "Overdue" indicator and quick filter.
// The pure rules live in utils/overdue.js (unit-tested); this module adds the
// frappe-ui / store bits: system-timezone "now" and the AC9 role scoping.
import { dayjs, getConfig } from 'frappe-ui'
import { usersStore } from '@/stores/users'
import { sessionStore } from '@/stores/session'
import { DATETIME_FORMAT, isOverdue } from '@/utils/overdue'

/** Current time in the system timezone, as stored in CRM Task.due_date. */
export function systemNow() {
  const systemTimezone = getConfig('systemTimezone')
  const now = systemTimezone ? dayjs().tz(systemTimezone) : dayjs()
  return now.format(DATETIME_FORMAT)
}

export function useOverdue() {
  const { isManager } = usersStore()
  const session = sessionStore()

  function sessionUser() {
    return session.user
  }

  /** Sales Manager / System Manager see every overdue task. */
  function canSeeAllOverdue() {
    return isManager()
  }

  /**
   * True when the Overdue indicator should be shown for this task.
   * AC9: non-manager Sales Users only see it on tasks assigned to them.
   */
  function showOverdue(task, now = systemNow()) {
    if (!isOverdue(task, now)) return false
    if (canSeeAllOverdue()) return true
    // list rows carry assigned_to as a user object, other views as an email
    const assignee = task?.assigned_to?.name ?? task?.assigned_to
    return Boolean(assignee) && assignee === sessionUser()
  }

  return { systemNow, sessionUser, canSeeAllOverdue, showOverdue }
}
