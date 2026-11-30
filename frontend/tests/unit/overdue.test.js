import {
  isOverdue,
  formatOverdue,
  overdueLabel,
  buildOverdueFilters,
  isEmptyOverdueFilter,
} from '@/utils/overdue'

const NOW = '2026-03-10 12:00:00'

describe('isOverdue', () => {
  it('is true for an open task due in the past', () => {
    expect(
      isOverdue({ due_date: '2026-03-10 11:59:00', status: 'Todo' }, NOW),
    ).toBe(true)
    expect(
      isOverdue({ due_date: '2026-03-01 09:00:00', status: 'Backlog' }, NOW),
    ).toBe(true)
    expect(
      isOverdue(
        { due_date: '2026-03-09 09:00:00', status: 'In Progress' },
        NOW,
      ),
    ).toBe(true)
  })

  it('is false for a task due in the future or exactly now', () => {
    expect(
      isOverdue({ due_date: '2026-03-10 12:01:00', status: 'Todo' }, NOW),
    ).toBe(false)
    expect(isOverdue({ due_date: NOW, status: 'Todo' }, NOW)).toBe(false)
  })

  it('is false without a due date', () => {
    expect(isOverdue({ due_date: null, status: 'Todo' }, NOW)).toBe(false)
    expect(isOverdue({ due_date: '', status: 'Todo' }, NOW)).toBe(false)
    expect(isOverdue({ status: 'Todo' }, NOW)).toBe(false)
    expect(isOverdue(null, NOW)).toBe(false)
  })

  it('is false for Done and Canceled tasks', () => {
    expect(
      isOverdue({ due_date: '2026-03-01 09:00:00', status: 'Done' }, NOW),
    ).toBe(false)
    expect(
      isOverdue({ due_date: '2026-03-01 09:00:00', status: 'Canceled' }, NOW),
    ).toBe(false)
  })

  it('accepts Date objects for now', () => {
    const now = new Date(2026, 2, 10, 12, 0, 0)
    expect(
      isOverdue({ due_date: '2026-03-10 11:00:00', status: 'Todo' }, now),
    ).toBe(true)
    expect(
      isOverdue({ due_date: '2026-03-10 13:00:00', status: 'Todo' }, now),
    ).toBe(false)
  })
})

describe('formatOverdue', () => {
  it('uses minutes under one hour', () => {
    expect(formatOverdue('2026-03-10 11:15:00', NOW)).toBe('45m')
    expect(formatOverdue('2026-03-10 11:01:00', NOW)).toBe('59m')
    expect(formatOverdue('2026-03-10 11:59:00', NOW)).toBe('1m')
  })

  it('switches to hours at exactly 60 minutes', () => {
    expect(formatOverdue('2026-03-10 11:00:00', NOW)).toBe('1h')
    expect(formatOverdue('2026-03-10 10:00:00', NOW)).toBe('2h')
  })

  it('stays in hours until 24 hours, floored', () => {
    expect(formatOverdue('2026-03-09 12:01:00', NOW)).toBe('23h')
    expect(formatOverdue('2026-03-10 09:30:00', NOW)).toBe('2h')
  })

  it('switches to days at 24 hours, floored', () => {
    expect(formatOverdue('2026-03-09 12:00:00', NOW)).toBe('1d')
    expect(formatOverdue('2026-03-08 12:01:00', NOW)).toBe('1d')
    expect(formatOverdue('2026-03-07 11:00:00', NOW)).toBe('3d')
  })

  it('floors partial minutes', () => {
    expect(formatOverdue('2026-03-10 11:58:30', NOW)).toBe('1m')
    expect(formatOverdue('2026-03-10 11:59:30', NOW)).toBe('0m')
  })

  it('returns an empty string when not past or empty', () => {
    expect(formatOverdue('2026-03-10 12:00:00', NOW)).toBe('')
    expect(formatOverdue('2026-03-11 12:00:00', NOW)).toBe('')
    expect(formatOverdue('', NOW)).toBe('')
    expect(formatOverdue(null, NOW)).toBe('')
  })
})

describe('overdueLabel', () => {
  it('labels overdue tasks with the duration', () => {
    expect(
      overdueLabel({ due_date: '2026-03-08 10:00:00', status: 'Todo' }, NOW),
    ).toBe('Overdue · 2d')
  })

  it('is empty for tasks that are not overdue', () => {
    expect(
      overdueLabel({ due_date: '2026-03-08 10:00:00', status: 'Done' }, NOW),
    ).toBe('')
    expect(
      overdueLabel({ due_date: '2026-03-12 10:00:00', status: 'Todo' }, NOW),
    ).toBe('')
    expect(overdueLabel({ due_date: null, status: 'Todo' }, NOW)).toBe('')
  })
})

describe('buildOverdueFilters', () => {
  const manager = { now: NOW, user: 'manager@example.com', isManager: true }
  const salesUser = { now: NOW, user: 'rep@example.com', isManager: false }

  it('builds the plain overdue rule when there are no existing filters', () => {
    expect(buildOverdueFilters({}, manager)).toEqual({
      status: ['not in', ['Done', 'Canceled']],
      due_date: ['<', NOW],
    })
    expect(buildOverdueFilters(undefined, manager)).toEqual({
      status: ['not in', ['Done', 'Canceled']],
      due_date: ['<', NOW],
    })
  })

  describe('status', () => {
    it('keeps an open status chosen by the user', () => {
      const f = buildOverdueFilters({ status: 'Todo' }, manager)
      expect(f.status).toEqual(['in', ['Todo']])
      expect(isEmptyOverdueFilter(f)).toBe(false)
    })

    it('removes Done/Canceled from an "in" filter', () => {
      const f = buildOverdueFilters(
        { status: ['in', ['Todo', 'Done', 'In Progress']] },
        manager,
      )
      expect(f.status).toEqual(['in', ['Todo', 'In Progress']])
    })

    it('intersects a "not in" filter', () => {
      const f = buildOverdueFilters(
        { status: ['not in', ['Backlog']] },
        manager,
      )
      expect(f.status).toEqual(['in', ['Todo', 'In Progress']])
    })

    it('matches nothing when the user only filters Done', () => {
      const f = buildOverdueFilters({ status: 'Done' }, manager)
      expect(isEmptyOverdueFilter(f)).toBe(true)
      expect(f.name).toEqual(['is', 'not set'])
    })

    it('matches nothing when the user only filters closed statuses', () => {
      const f = buildOverdueFilters(
        { status: ['in', ['Done', 'Canceled']] },
        manager,
      )
      expect(isEmptyOverdueFilter(f)).toBe(true)
    })

    it('keeps the plain rule when the user filter allows every open status', () => {
      const f = buildOverdueFilters({ status: ['!=', 'Done'] }, manager)
      expect(f.status).toEqual(['not in', ['Done', 'Canceled']])
    })
  })

  describe('due_date', () => {
    it('clamps a range that ends in the future to now', () => {
      const f = buildOverdueFilters(
        { due_date: ['between', ['2026-03-01', '2026-03-20']] },
        manager,
      )
      expect(f.due_date).toEqual([
        'between',
        ['2026-03-01', '2026-03-10 11:59:59'],
      ])
    })

    it('clamps a range that ends today (date-only upper bound)', () => {
      const f = buildOverdueFilters(
        { due_date: ['between', ['2026-03-01', '2026-03-10']] },
        manager,
      )
      expect(f.due_date).toEqual([
        'between',
        ['2026-03-01', '2026-03-10 11:59:59'],
      ])
    })

    it('keeps a range that is fully in the past', () => {
      const f = buildOverdueFilters(
        { due_date: ['between', ['2026-03-01', '2026-03-05']] },
        manager,
      )
      expect(f.due_date).toEqual(['between', ['2026-03-01', '2026-03-05']])
    })

    it('matches nothing for a range fully in the future', () => {
      const f = buildOverdueFilters(
        { due_date: ['between', ['2026-03-11', '2026-03-20']] },
        manager,
      )
      expect(isEmptyOverdueFilter(f)).toBe(true)
    })

    it('clamps an upper bound in the future and keeps one in the past', () => {
      expect(
        buildOverdueFilters({ due_date: ['<', '2026-04-01'] }, manager)
          .due_date,
      ).toEqual(['<', NOW])
      expect(
        buildOverdueFilters({ due_date: ['<', '2026-03-05'] }, manager)
          .due_date,
      ).toEqual(['<', '2026-03-05'])
    })

    it('turns a past lower bound into a range ending now', () => {
      expect(
        buildOverdueFilters(
          { due_date: ['>=', '2026-03-05 00:00:00'] },
          manager,
        ).due_date,
      ).toEqual(['between', ['2026-03-05 00:00:00', '2026-03-10 11:59:59']])
      expect(
        isEmptyOverdueFilter(
          buildOverdueFilters({ due_date: ['>', '2026-03-12'] }, manager),
        ),
      ).toBe(true)
    })
  })

  describe('assigned_to', () => {
    it('forces the session user for non-manager Sales Users', () => {
      expect(buildOverdueFilters({}, salesUser).assigned_to).toBe(
        'rep@example.com',
      )
      expect(
        buildOverdueFilters(
          {},
          { ...salesUser, assignedTo: 'other@example.com' },
        ).assigned_to,
      ).toBe('rep@example.com')
    })

    it('resolves @me and matches nothing for another user', () => {
      expect(
        buildOverdueFilters({ assigned_to: '@me' }, salesUser).assigned_to,
      ).toBe('rep@example.com')
      expect(
        isEmptyOverdueFilter(
          buildOverdueFilters({ assigned_to: 'other@example.com' }, salesUser),
        ),
      ).toBe(true)
    })

    it('lets a manager see everyone by default', () => {
      expect(buildOverdueFilters({}, manager)).not.toHaveProperty('assigned_to')
    })

    it('keeps the user passed to a manager (dashboard deep link)', () => {
      const f = buildOverdueFilters(
        {},
        { ...manager, assignedTo: 'rep@example.com' },
      )
      expect(f.assigned_to).toBe('rep@example.com')
      expect(isEmptyOverdueFilter(f)).toBe(false)
    })

    it('intersects the passed user with a manager assigned_to filter', () => {
      expect(
        buildOverdueFilters(
          { assigned_to: ['in', ['rep@example.com', 'x@example.com']] },
          { ...manager, assignedTo: 'rep@example.com' },
        ).assigned_to,
      ).toBe('rep@example.com')
      expect(
        isEmptyOverdueFilter(
          buildOverdueFilters(
            { assigned_to: 'x@example.com' },
            { ...manager, assignedTo: 'rep@example.com' },
          ),
        ),
      ).toBe(true)
    })
  })

  it('combines status, date and user filters', () => {
    expect(
      buildOverdueFilters(
        {
          status: ['in', ['Todo', 'Done']],
          due_date: ['between', ['2026-03-01', '2026-03-31']],
        },
        salesUser,
      ),
    ).toEqual({
      status: ['in', ['Todo']],
      due_date: ['between', ['2026-03-01', '2026-03-10 11:59:59']],
      assigned_to: 'rep@example.com',
    })
  })
})
