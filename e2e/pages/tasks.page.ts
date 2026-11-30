import { Locator, Page, expect } from '@playwright/test'

export interface TaskFormData {
	title: string
	/** Due date in `YYYY-MM-DD HH:mm:ss`, typed into the Due Date picker. */
	dueDate?: string
	/** One of the "Remind me" options, e.g. "1 hour before". */
	remindBefore?: string
}

/**
 * Tasks page (/crm/tasks/view/:viewType): the "Overdue" quick filter, the
 * overdue badge on rows and the "Create Task" quick-entry modal.
 */
export class TasksPage {
	constructor(private page: Page) {}

	/** Route is `/tasks/view/:viewType?` (router.js), not `/tasks/<viewType>`. */
	async goto(viewType: 'list' | 'kanban' = 'list', query: Record<string, string> = {}) {
		const qs = new URLSearchParams(query).toString()
		await this.page.goto(`/crm/tasks/view/${viewType}${qs ? `?${qs}` : ''}`)
		await this.page.waitForLoadState('networkidle')
	}

	get overdueToggle(): Locator {
		return this.page.getByTestId('overdue-toggle')
	}

	get overdueCount(): Locator {
		return this.page.getByTestId('overdue-count')
	}

	async toggleOverdue() {
		const before = await this.overdueToggle.getAttribute('aria-pressed')
		await this.overdueToggle.click()
		await expect(this.overdueToggle).toHaveAttribute(
			'aria-pressed',
			before === 'true' ? 'false' : 'true',
		)
		await this.page.waitForLoadState('networkidle')
	}

	async openCreateModal() {
		await this.page.getByRole('button', { name: 'Create', exact: true }).click()
		await expect(
			this.page.getByRole('heading', { name: 'Create Task' }),
		).toBeVisible()
	}

	/** The field wrapper (label + control) of a quick-entry field. */
	private field(label: string): Locator {
		return this.page
			.getByRole('dialog')
			.locator('.field')
			.filter({ has: this.page.getByText(label, { exact: true }) })
			.first()
	}

	/** Fill the quick-entry modal and submit; resolves once the modal closes. */
	async createTask(data: TaskFormData) {
		const dialog = this.page.getByRole('dialog')
		await dialog.getByPlaceholder('Title', { exact: true }).fill(data.title)

		if (data.dueDate) {
			const due = dialog.getByPlaceholder('Due Date', { exact: true })
			await due.click()
			await due.fill(data.dueDate)
			await due.press('Enter')
		}

		if (data.remindBefore) {
			// frappe-ui Select (reka-ui): a combobox trigger + options in a portal.
			await this.field('Remind me').getByRole('combobox').click()
			await this.page
				.getByRole('option', { name: data.remindBefore, exact: true })
				.click()
			await expect(this.field('Remind me').getByRole('combobox')).toContainText(
				data.remindBefore,
			)
		}

		await dialog.getByRole('button', { name: 'Create', exact: true }).click()
		await expect(
			this.page.getByRole('heading', { name: 'Create Task' }),
		).toBeHidden()
	}

	/** A list row (rows are buttons that open the task modal) matching text. */
	row(text: string): Locator {
		return this.page.getByRole('button').filter({ hasText: text }).first()
	}

	overdueBadge(row: Locator): Locator {
		return row.getByTestId('overdue-badge')
	}
}
