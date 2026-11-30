import { Page, expect } from '@playwright/test'

/**
 * CRM Dashboard (/crm/dashboard) with its number cards and charts.
 */
export class DashboardPage {
	constructor(private page: Page) {}

	async goto() {
		await this.page.goto('/crm/dashboard')
		await this.page.waitForLoadState('networkidle')
	}

	/** The number card whose title is `title` (rendered by frappe-ui NumberChart). */
	card(title: string) {
		return this.page
			.locator('.rounded.shadow')
			.filter({ has: this.page.getByText(title, { exact: true }) })
	}

	async expectCard(title: string) {
		await expect(this.card(title)).toBeVisible()
	}
}
