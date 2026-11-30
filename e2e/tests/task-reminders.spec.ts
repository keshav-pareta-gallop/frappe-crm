import { APIRequestContext, expect, test } from '@playwright/test'
import { DashboardPage, TasksPage } from '../pages'
import { callMethod, createDoc, deleteDoc, getList, uniqueSuffix } from '../helpers'

const TASK_DOCTYPE = 'CRM Task'
const USER = process.env.FRAPPE_USER || 'Administrator'
const TITLE_PREFIX = 'E2E Task'

/** "YYYY-MM-DD HH:mm:ss" in local time, `hours` from now. */
function frappeDatetime(hours: number): string {
	const d = new Date(Date.now() + hours * 60 * 60 * 1000)
	const pad = (n: number) => String(n).padStart(2, '0')
	return (
		`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
		`${pad(d.getHours())}:${pad(d.getMinutes())}:00`
	)
}

async function createTask(request: APIRequestContext, data: Record<string, unknown>) {
	return createDoc<{ name: number; title: string }>(request, TASK_DOCTYPE, {
		status: 'Todo',
		priority: 'Low',
		assigned_to: USER,
		...data,
	})
}

/** Filters set from the Tasks page are saved on the user's standard view; reset them. */
async function resetTaskViewFilters(request: APIRequestContext) {
	const views = await getList<{ name: string }>(request, 'CRM View Settings', {
		fields: ['name'],
		filters: { dt: TASK_DOCTYPE, is_standard: 1, user: USER },
	})
	for (const view of views) {
		await callMethod(request, 'frappe.client.set_value', {
			doctype: 'CRM View Settings',
			name: view.name,
			fieldname: 'filters',
			value: '{}',
		})
	}
}

async function cleanupTasks(request: APIRequestContext) {
	const tasks = await getList<{ name: number }>(request, TASK_DOCTYPE, {
		fields: ['name'],
		filters: { title: ['like', `${TITLE_PREFIX}%`] },
		limit: 500,
	})
	for (const task of tasks) await deleteDoc(request, TASK_DOCTYPE, String(task.name))
}

test.describe('Task reminders and overdue tracking', () => {
	test.beforeAll(async ({ request }) => {
		await cleanupTasks(request)
		await resetTaskViewFilters(request)
	})

	test.afterAll(async ({ request }) => {
		await cleanupTasks(request)
		await resetTaskViewFilters(request)
	})

	test('creates a task with a reminder from the task modal', async ({ page, request }) => {
		const title = `${TITLE_PREFIX} reminder ${uniqueSuffix()}`
		const tasks = new TasksPage(page)

		await tasks.goto('list')
		await tasks.openCreateModal()
		await tasks.fillTask(title, frappeDatetime(48), '15 minutes before')
		await tasks.submit()

		let saved: { name: number; remind_me: string; due_date: string } | undefined
		await expect
			.poll(async () => {
				const rows = await getList<{ name: number; remind_me: string; due_date: string }>(
					request,
					TASK_DOCTYPE,
					{ fields: ['name', 'remind_me', 'due_date'], filters: { title } },
				)
				saved = rows[0]
				return saved?.remind_me
			})
			.toBe('15 minutes before')
		expect(saved?.due_date).toBeTruthy()

		// Reopening the task shows the saved reminder
		await tasks.goto('list', { open: String(saved!.name) })
		await expect(tasks.dialog).toBeVisible()
		await expect(tasks.remindMeSelect).toContainText('15 minutes before')
		await page.screenshot({ path: 'test-results/task-reminder-modal.png' })
	})

	test('shows overdue badges and filters overdue tasks', async ({ page, request }) => {
		const id = uniqueSuffix()
		const overdue = await createTask(request, {
			title: `${TITLE_PREFIX} overdue ${id}`,
			priority: 'High',
			due_date: frappeDatetime(-51),
		})
		const overdueLow = await createTask(request, {
			title: `${TITLE_PREFIX} overdue low ${id}`,
			priority: 'Low',
			due_date: frappeDatetime(-30),
		})
		const done = await createTask(request, {
			title: `${TITLE_PREFIX} done ${id}`,
			status: 'Done',
			due_date: frappeDatetime(-51),
		})
		const future = await createTask(request, {
			title: `${TITLE_PREFIX} future ${id}`,
			due_date: frappeDatetime(72),
		})

		const tasks = new TasksPage(page)
		await tasks.goto('list')

		// Badge only on overdue rows
		await expect(tasks.rowByTitle(overdue.title).getByTestId('overdue-badge')).toHaveText(
			'Overdue 2d',
		)
		await expect(tasks.rowByTitle(done.title).getByTestId('overdue-badge')).toHaveCount(0)
		await expect(tasks.rowByTitle(future.title).getByTestId('overdue-badge')).toHaveCount(0)

		// Overdue quick filter
		await tasks.toggleOverdue()
		await tasks.expectOverdueInURL()
		await expect(page.getByText(overdue.title, { exact: true })).toBeVisible()
		await expect(page.getByText(overdueLow.title, { exact: true })).toBeVisible()
		await expect(page.getByText(done.title, { exact: true })).toHaveCount(0)
		await expect(page.getByText(future.title, { exact: true })).toHaveCount(0)
		await page.screenshot({ path: 'test-results/tasks-overdue-filter.png' })

		// Combined with another filter: Priority = High
		const priority = page
			.locator('.m-1')
			.filter({ has: page.getByText('Priority', { exact: true }) })
			.first()
		await priority.click()
		await page.getByRole('option', { name: 'High', exact: true }).click()
		await page.waitForLoadState('networkidle')
		await expect(page.getByText(overdue.title, { exact: true })).toBeVisible()
		await expect(page.getByText(overdueLow.title, { exact: true })).toHaveCount(0)
		await tasks.expectOverdueInURL()

		// Kanban keeps the filter
		await resetTaskViewFilters(request)
		await tasks.goto('kanban', { overdue: '1' })
		await expect(tasks.overdueQuickFilter).toContainText('Overdue')
		await expect(page.getByText(overdue.title, { exact: true })).toBeVisible()
		await expect(page.getByText(done.title, { exact: true })).toHaveCount(0)
		await expect(page.getByText(future.title, { exact: true })).toHaveCount(0)
		await expect(tasks.overdueBadges.first()).toBeVisible()

		// Turning it off brings the other tasks back
		await tasks.goto('list', { overdue: '1' })
		await tasks.toggleOverdue()
		await tasks.expectOverdueInURL(false)
		await expect(page.getByText(future.title, { exact: true })).toBeVisible()
	})

	test('opens overdue tasks from the dashboard card', async ({ page, request }) => {
		const overdue = await createTask(request, {
			title: `${TITLE_PREFIX} dashboard ${uniqueSuffix()}`,
			due_date: frappeDatetime(-5),
		})

		const dashboard = new DashboardPage(page)
		await dashboard.goto()
		await expect(dashboard.overdueCard).toContainText('Overdue tasks')
		expect(await dashboard.cardValue()).toBeGreaterThanOrEqual(1)
		await page.screenshot({ path: 'test-results/dashboard-overdue-card.png' })

		await dashboard.clickOverdueCard()
		await expect(page).toHaveURL(/\/crm\/tasks\/view\/list\?overdue=1/)
		await expect(page.getByText(overdue.title, { exact: true })).toBeVisible()

		// With a user selected on the Dashboard, the count and the link are scoped to that user
		const expected = await callMethod<{ value: number }>(request, 'crm.api.dashboard.get_chart', {
			name: 'overdue_tasks',
			type: 'number_chart',
			user: USER,
		})
		await dashboard.goto()
		await dashboard.filterByUser(USER)
		await expect.poll(() => dashboard.cardValue()).toBe(expected.value)
		await dashboard.clickOverdueCard()
		await expect(page).toHaveURL(
			new RegExp(`/crm/tasks/view/list\\?overdue=1&assigned_to=${encodeURIComponent(USER)}`),
		)
		await expect(page.getByText(overdue.title, { exact: true })).toBeVisible()
	})
})
