import { APIRequestContext, expect, test } from '@playwright/test'
import { DashboardPage, TasksPage } from '../pages'
import {
	buildTaskTitle,
	cleanupE2ETasks,
	daysFromNow,
	getList,
	seedTask,
	TASK_DOCTYPE,
} from '../helpers'

async function loggedUser(request: APIRequestContext): Promise<string> {
	const response = await request.get('/api/method/frappe.auth.get_logged_user')
	expect(response.ok()).toBeTruthy()
	return (await response.json()).message as string
}

test.describe('Task reminders and overdue tracking', () => {
	test.afterAll(async ({ request }) => {
		await cleanupE2ETasks(request)
	})

	test('creates a task with a "1 hour before" reminder from the modal', async ({
		page,
		request,
	}) => {
		const title = buildTaskTitle('Reminder')
		const tasks = new TasksPage(page)

		await tasks.goto('list')
		await tasks.openCreateModal()
		await tasks.createTask({
			title,
			dueDate: daysFromNow(7),
			remindBefore: '1 hour before',
		})

		await expect
			.poll(async () => {
				const rows = await getList<{ remind_before: string }>(
					request,
					TASK_DOCTYPE,
					{ filters: { title }, fields: ['name', 'remind_before', 'due_date'] },
				)
				return rows[0]?.remind_before ?? null
			})
			.toBe('1 hour before')
	})

	test('shows the Overdue badge and the Overdue quick filter on the Tasks page', async ({
		page,
		request,
	}) => {
		const user = await loggedUser(request)
		const overdue = await seedTask(request, {
			title: buildTaskTitle('Overdue'),
			status: 'Todo',
			due_date: daysFromNow(-2),
			assigned_to: user,
		})
		const future = await seedTask(request, {
			title: buildTaskTitle('Future'),
			status: 'Todo',
			due_date: daysFromNow(7),
			assigned_to: user,
		})

		const tasks = new TasksPage(page)
		await tasks.goto('list')

		const overdueRow = tasks.row(overdue.title)
		const futureRow = tasks.row(future.title)
		await expect(overdueRow).toBeVisible()
		await expect(futureRow).toBeVisible()
		await expect(tasks.overdueBadge(overdueRow)).toBeVisible()
		await expect(tasks.overdueBadge(overdueRow)).toContainText(/Overdue · \d+[mhd]/)
		await expect(tasks.overdueBadge(futureRow)).toHaveCount(0)

		await expect(tasks.overdueToggle).toHaveAttribute('aria-pressed', 'false')
		await tasks.toggleOverdue()

		await expect(page).toHaveURL(/tasks\/view\/list.*overdue=1/)
		await expect(tasks.overdueToggle).toHaveAttribute('aria-pressed', 'true')
		await expect(tasks.row(overdue.title)).toBeVisible()
		await expect(tasks.row(future.title)).toHaveCount(0)
		await expect(tasks.overdueCount).toContainText(/\d+/)

		// Turning it off brings the future task back.
		await tasks.toggleOverdue()
		await expect(page).not.toHaveURL(/overdue=1/)
		await expect(tasks.row(future.title)).toBeVisible()
	})

	test('Overdue tasks Dashboard card counts overdue work and opens the filtered Tasks list', async ({
		page,
		request,
	}) => {
		const user = await loggedUser(request)
		const overdue = await seedTask(request, {
			title: buildTaskTitle('Dashboard'),
			status: 'Todo',
			due_date: daysFromNow(-2),
			assigned_to: user,
		})

		const dashboard = new DashboardPage(page)
		await dashboard.goto()

		const card = dashboard.card('overdue_tasks')
		await expect(card).toBeVisible()
		await expect(card).toContainText('Overdue tasks')
		await expect
			.poll(() => dashboard.cardValue('overdue_tasks'))
			.toBeGreaterThanOrEqual(1)

		await dashboard.clickCard('overdue_tasks')

		await expect(page).toHaveURL(/tasks\/view\/list.*overdue=1/)
		const tasks = new TasksPage(page)
		await expect(tasks.overdueToggle).toHaveAttribute('aria-pressed', 'true')
		await expect(tasks.row(overdue.title)).toBeVisible()
		await expect(tasks.overdueBadge(tasks.row(overdue.title))).toBeVisible()
	})
})
