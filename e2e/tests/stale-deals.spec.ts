import { test, expect } from '@playwright/test'
import { DashboardPage } from '../pages'
import { callMethod } from '../helpers'

const STALE_BANNER = 'Showing stale deals'

test.describe('Stale deals card', () => {
	test('card opens the Deals list filtered to the counted deals', async ({
		page,
		request,
	}, testInfo) => {
		const dashboard = new DashboardPage(page)
		await dashboard.goto()

		// existing cards keep rendering next to the new one
		await dashboard.expectCard('Ongoing deals')
		await dashboard.expectCard('Stale deals')
		await testInfo.attach('dashboard', {
			body: await page.screenshot({ fullPage: true }),
			contentType: 'image/png',
		})

		const names = await callMethod<string[]>(
			request,
			'crm.api.dashboard.get_stale_deal_names',
		)

		await dashboard.card('Stale deals').click()

		await expect(page).toHaveURL(/\/crm\/deals.*[?&]stale=1/)
		await expect(page.getByText(STALE_BANNER)).toBeVisible()
		await page.waitForLoadState('networkidle')
		await testInfo.attach('stale-deals-list', {
			body: await page.screenshot({ fullPage: true }),
			contentType: 'image/png',
		})

		if (names.length) {
			// the list's total matches the backend names (same query as the card)
			const footerTotal = page
				.locator('div.gap-1', {
					has: page.getByText('of', { exact: true }),
				})
				.locator('div')
				.last()
			await expect(footerTotal).toHaveText(String(names.length))
		} else {
			await expect(page.getByText('No Deals Found')).toBeVisible()
		}
	})

	test('Clear removes the stale filter and the banner', async ({ page }) => {
		await page.goto('/crm/deals?stale=1')
		await expect(page.getByText(STALE_BANNER)).toBeVisible()

		await page.getByRole('button', { name: 'Clear', exact: true }).click()

		await expect(page).not.toHaveURL(/[?&]stale=1/)
		await expect(page.getByText(STALE_BANNER)).toBeHidden()
	})
})
