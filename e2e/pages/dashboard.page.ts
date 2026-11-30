import { Locator, Page, expect } from '@playwright/test'

/**
 * Dashboard (/crm/dashboard) and its number cards.
 */
export class DashboardPage {
	constructor(private page: Page) {}

	async goto() {
		await this.page.goto('/crm/dashboard')
		await this.page.waitForLoadState('networkidle')
		await expect(this.overdueCard).toBeVisible()
	}

	get overdueCard(): Locator {
		return this.page.getByTestId('dashboard-card-overdue_tasks')
	}

	/** The numeric value shown on a number card. */
	async cardValue(card: Locator = this.overdueCard): Promise<number> {
		const text = await card.innerText()
		const match = text.match(/-?\d[\d,]*/)
		return match ? Number(match[0].replace(/,/g, '')) : NaN
	}

	/** Pick a user in the Dashboard "Sales User" filter (managers only). */
	async filterByUser(user: string) {
		await this.page.getByRole('button', { name: 'Sales User' }).click()
		await this.page.keyboard.type(user)
		await this.page.getByRole('option').filter({ hasText: user }).first().click()
		await this.page.waitForLoadState('networkidle')
	}

	async clickOverdueCard() {
		await this.overdueCard.click()
		await this.page.waitForURL(/\/crm\/tasks\/view\/list/)
		await this.page.waitForLoadState('networkidle')
	}
}
