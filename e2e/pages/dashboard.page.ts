import { Locator, Page } from '@playwright/test'

/**
 * Dashboard (/crm/dashboard): number cards rendered by DashboardItem.vue,
 * each wrapped in `[data-testid=dashboard-card-<item.name>]`.
 */
export class DashboardPage {
	constructor(private page: Page) {}

	async goto() {
		await this.page.goto('/crm/dashboard')
		await this.page.waitForLoadState('networkidle')
	}

	/** A card by its chart name (e.g. `overdue_tasks`) or its visible title. */
	card(nameOrTitle: string): Locator {
		if (/^[a-z0-9_]+$/.test(nameOrTitle)) {
			return this.page.getByTestId(`dashboard-card-${nameOrTitle}`)
		}
		return this.page
			.locator('[data-testid^="dashboard-card-"]')
			.filter({ hasText: nameOrTitle })
			.first()
	}

	/**
	 * The number shown on a card. NumberChart formats large values compactly
	 * (e.g. "1.2K"), so expand the K/M suffix.
	 */
	async cardValue(nameOrTitle: string): Promise<number> {
		const text = (
			await this.card(nameOrTitle).locator('.font-semibold').first().innerText()
		).trim()
		const match = text.replace(/,/g, '').match(/(-?\d+(?:\.\d+)?)\s*([KMB])?/i)
		if (!match) return NaN
		const factor = { K: 1e3, M: 1e6, B: 1e9 }[
			(match[2] || '').toUpperCase() as 'K' | 'M' | 'B'
		]
		return parseFloat(match[1]) * (factor || 1)
	}

	async clickCard(nameOrTitle: string) {
		await this.card(nameOrTitle).click()
	}
}
