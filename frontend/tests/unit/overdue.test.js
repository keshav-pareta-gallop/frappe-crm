import {
  formatOverdueLabel,
  getOverdueDuration,
  isOverdue,
  toDate,
} from '@/utils/overdue'

const NOW = new Date(2026, 10, 30, 12, 0, 0)
const minutesAgo = (m) => new Date(NOW.getTime() - m * 60 * 1000)
const hoursAgo = (h) => minutesAgo(h * 60)

describe('isOverdue', () => {
  it('is overdue when the due date is in the past and the task is open', () => {
    for (const status of ['Backlog', 'Todo', 'In Progress']) {
      expect(isOverdue({ due_date: hoursAgo(1), status }, NOW)).toBe(true)
    }
  })

  it('is not overdue for a future due date', () => {
    expect(isOverdue({ due_date: minutesAgo(-5), status: 'Todo' }, NOW)).toBe(
      false,
    )
  })

  it('is not overdue without a due date', () => {
    for (const due_date of [null, undefined, '']) {
      expect(isOverdue({ due_date, status: 'Todo' }, NOW)).toBe(false)
    }
    expect(isOverdue(null, NOW)).toBe(false)
  })

  it('is never overdue when Done or Canceled', () => {
    for (const status of ['Done', 'Canceled']) {
      expect(isOverdue({ due_date: hoursAgo(48), status }, NOW)).toBe(false)
    }
  })

  it('is not overdue at exactly the due time, only after it', () => {
    expect(isOverdue({ due_date: NOW, status: 'Todo' }, NOW)).toBe(false)
    expect(
      isOverdue({ due_date: new Date(NOW.getTime() - 1), status: 'Todo' }, NOW),
    ).toBe(true)
  })

  it('accepts Frappe datetime strings', () => {
    expect(
      isOverdue({ due_date: '2026-11-30 11:59:00', status: 'Todo' }, NOW),
    ).toBe(true)
    expect(
      isOverdue({ due_date: '2026-11-30 12:01:00', status: 'Todo' }, NOW),
    ).toBe(false)
    expect(
      isOverdue(
        { due_date: '2026-11-30 11:00:00.000000', status: 'Todo' },
        '2026-11-30 12:00:00',
      ),
    ).toBe(true)
  })
})

describe('getOverdueDuration', () => {
  it('returns the milliseconds since the due date', () => {
    expect(getOverdueDuration(hoursAgo(2), NOW)).toBe(2 * 60 * 60 * 1000)
  })

  it('is at least one minute', () => {
    expect(getOverdueDuration(new Date(NOW.getTime() - 10 * 1000), NOW)).toBe(
      60 * 1000,
    )
    expect(getOverdueDuration(NOW, NOW)).toBe(60 * 1000)
  })
})

describe('formatOverdueLabel', () => {
  it('uses minutes under an hour', () => {
    expect(formatOverdueLabel(minutesAgo(15), NOW)).toBe('Overdue 15m')
    expect(formatOverdueLabel(minutesAgo(59), NOW)).toBe('Overdue 59m')
  })

  it('switches to hours at one hour', () => {
    expect(formatOverdueLabel(minutesAgo(60), NOW)).toBe('Overdue 1h')
    expect(formatOverdueLabel(minutesAgo(3 * 60 + 59), NOW)).toBe('Overdue 3h')
    expect(formatOverdueLabel(hoursAgo(23), NOW)).toBe('Overdue 23h')
  })

  it('switches to days at 24 hours', () => {
    expect(formatOverdueLabel(hoursAgo(24), NOW)).toBe('Overdue 1d')
    expect(formatOverdueLabel(hoursAgo(2 * 24 + 3), NOW)).toBe('Overdue 2d')
  })

  it('shows 1m for anything under a minute', () => {
    expect(formatOverdueLabel(new Date(NOW.getTime() - 5 * 1000), NOW)).toBe(
      'Overdue 1m',
    )
  })

  it('accepts Frappe datetime strings', () => {
    expect(formatOverdueLabel('2026-11-30 09:00:00', NOW)).toBe('Overdue 3h')
  })
})

describe('toDate', () => {
  it('parses Dates, timestamps and Frappe strings', () => {
    expect(toDate(NOW).getTime()).toBe(NOW.getTime())
    expect(toDate(NOW.getTime()).getTime()).toBe(NOW.getTime())
    expect(toDate('2026-11-30 12:00:00').getTime()).toBe(NOW.getTime())
  })

  it('returns null for empty or invalid values', () => {
    expect(toDate(null)).toBeNull()
    expect(toDate('')).toBeNull()
    expect(toDate('not a date')).toBeNull()
  })
})
