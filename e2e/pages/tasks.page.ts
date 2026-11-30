import { Locator, Page, expect } from '@playwright/test'

export type TasksView = 'list' | 'kanban'

/**
 * Tasks page (/crm/tasks/view/<list|kanban>), its "Overdue" quick filter and
 * the task create/edit modal.
 *
 * Modal fields render via FieldLayout: each field is a `.field` block whose
 * first line is the label, so fields are scoped by their label text.
 */
export class TasksPage {
	constructor(private page: Page) {}

	async goto(view: TasksView = 'list', query: Record<string, string> = {}) {
		const search = new URLSearchParams(query).toString()
		await this.page.goto(`/crm/tasks/view/${view}${search ? `?${search}` : ''}`)
		await this.page.waitForLoadState('networkidle')
	}

	get dialog(): Locator {
		return this.page.getByRole('dialog')
	}

	get overdueQuickFilter(): Locator {
		return this.page.getByTestId('overdue-quick-filter')
	}

	get overdueBadges(): Locator {
		return this.page.getByTestId('overdue-badge')
	}

	async openCreateModal() {
		await this.page.getByRole('button', { name: 'Create', exact: true }).first().click()
		await expect(this.page.getByRole('heading', { name: 'Create Task' })).toBeVisible()
	}

	field(label: string): Locator {
		return this.dialog
			.locator('.field')
			.filter({ has: this.page.getByText(label, { exact: true }) })
			.first()
	}

	/** Fill the title, the due date ("YYYY-MM-DD HH:mm:ss") and the "Remind me" select. */
	async fillTask(title: string, dueDate: string, remindMe?: string) {
		await this.dialog.getByPlaceholder('Title', { exact: true }).fill(title)

		const due = this.field('Due Date').getByRole('textbox')
		await due.fill(dueDate)
		await due.press('Enter')

		if (remindMe) await this.selectRemindMe(remindMe)
	}

	async selectRemindMe(option: string) {
		await this.remindMeSelect.click()
		await this.page.getByRole('option', { name: option, exact: true }).click()
		await expect(this.remindMeSelect).toContainText(option)
	}

	get remindMeSelect(): Locator {
		return this.field('Remind me').getByRole('combobox')
	}

	/** Submit the modal ("Create" or "Update"); resolves once it closes. */
	async submit() {
		await this.dialog
			.getByRole('button', { name: /^(Create|Update)$/ })
			.last()
			.click()
		await expect(this.dialog).toBeHidden()
	}

	/** A list row (or kanban card) containing the given task title. */
	rowByTitle(title: string): Locator {
		return this.page
			.locator('[role="row"], a, button, div.cursor-pointer')
			.filter({ hasText: title })
			.last()
	}

	async toggleOverdue() {
		await this.overdueQuickFilter.click()
		await this.page.waitForLoadState('networkidle')
	}

	async expectOverdueInURL(on = true) {
		if (on) await expect(this.page).toHaveURL(/[?&]overdue=1(&|$)/)
		else await expect(this.page).not.toHaveURL(/[?&]overdue=1(&|$)/)
	}

	async expectView(view: TasksView) {
		await expect(this.page).toHaveURL(new RegExp(`/crm/tasks/view/${view}`))
	}
}
