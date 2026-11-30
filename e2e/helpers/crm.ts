import { APIRequestContext } from '@playwright/test'
import { createDoc, deleteDoc, getList } from './frappe'

export const LEAD_DOCTYPE = 'CRM Lead'
export const DEAL_DOCTYPE = 'CRM Deal'
export const TASK_DOCTYPE = 'CRM Task'
export const NOTIFICATION_DOCTYPE = 'CRM Notification'

/** Every E2E task title starts with this, so cleanup can find them. */
export const E2E_TASK_PREFIX = 'E2E Task'

export interface LeadData {
	first_name: string
	last_name?: string
	email?: string
	organization?: string
	mobile_no?: string
}

/**
 * Generate a unique suffix so parallel/repeat runs don't collide.
 */
export function uniqueSuffix(): string {
	return `${Date.now()}-${Math.floor(Math.random() * 1000)}`
}

/**
 * Build a lead payload with unique, valid test data.
 */
export function buildLead(overrides: Partial<LeadData> = {}): LeadData {
	const id = uniqueSuffix()
	return {
		first_name: `E2E Lead ${id}`,
		email: `e2e-lead-${id}@example.com`,
		organization: `E2E Org ${id}`,
		mobile_no: '9999999999',
		...overrides,
	}
}

/**
 * Seed a lead via the API (used by tests that start from an existing lead).
 */
export async function seedLead(
	request: APIRequestContext,
	overrides: Partial<LeadData> = {},
): Promise<{ name: string } & LeadData> {
	const data = buildLead(overrides)
	const doc = await createDoc<{ name: string }>(request, LEAD_DOCTYPE, { ...data })
	return { ...data, name: doc.name }
}

/** A unique task title carrying the E2E prefix. */
export function buildTaskTitle(label = ''): string {
	return `${E2E_TASK_PREFIX} ${label ? `${label} ` : ''}${uniqueSuffix()}`
}

/**
 * Format a Date as `YYYY-MM-DD HH:mm:ss` (the Frappe Datetime format) in the
 * runner's local time. Callers offset by whole days, so a timezone gap
 * between the runner and the site cannot flip past/future.
 */
export function toFrappeDatetime(date: Date): string {
	const pad = (n: number) => String(n).padStart(2, '0')
	return (
		`${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
		`${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
	)
}

/** A Frappe Datetime `days` from now (negative for the past). */
export function daysFromNow(days: number): string {
	return toFrappeDatetime(new Date(Date.now() + days * 24 * 60 * 60 * 1000))
}

export interface TaskData {
	title: string
	status?: string
	priority?: string
	due_date?: string
	assigned_to?: string
	remind_before?: string
}

/** Seed a CRM Task via the API. */
export async function seedTask(
	request: APIRequestContext,
	data: Partial<TaskData> = {},
): Promise<{ name: string } & TaskData> {
	const payload: TaskData = {
		title: buildTaskTitle(),
		status: 'Todo',
		priority: 'Low',
		...data,
	}
	const doc = await createDoc<{ name: string }>(request, TASK_DOCTYPE, {
		...payload,
	})
	return { ...payload, name: String(doc.name) }
}

/**
 * Delete every CRM Task created by E2E runs (title starts with the E2E
 * prefix) plus the CRM Notifications (Reminder/Assignment) pointing at them.
 */
export async function cleanupE2ETasks(
	request: APIRequestContext,
): Promise<void> {
	const tasks = await getList<{ name: string | number }>(request, TASK_DOCTYPE, {
		fields: ['name'],
		filters: { title: ['like', `${E2E_TASK_PREFIX}%`] },
		limit: 500,
	})
	if (!tasks.length) return

	const names = tasks.map((t) => String(t.name))
	const notifications = await getList<{ name: string }>(
		request,
		NOTIFICATION_DOCTYPE,
		{
			fields: ['name'],
			filters: {
				notification_type_doctype: TASK_DOCTYPE,
				notification_type_doc: ['in', names],
			},
			limit: 1000,
		},
	)
	for (const row of notifications) {
		try {
			await deleteDoc(request, NOTIFICATION_DOCTYPE, row.name)
		} catch {
			// best-effort cleanup
		}
	}
	for (const name of names) {
		try {
			await deleteDoc(request, TASK_DOCTYPE, name)
		} catch {
			// best-effort cleanup; ignore already-deleted rows
		}
	}
}

/**
 * Delete every lead/deal created by E2E runs (matched by the e2e-* email),
 * and every E2E task (see cleanupE2ETasks).
 */
export async function cleanupE2ERecords(
	request: APIRequestContext,
): Promise<void> {
	// Tasks first: they may reference E2E leads/deals.
	await cleanupE2ETasks(request)
	for (const doctype of [LEAD_DOCTYPE, DEAL_DOCTYPE]) {
		const rows = await getList<{ name: string }>(request, doctype, {
			fields: ['name'],
			filters: { email: ['like', 'e2e-%@example.com'] },
			limit: 500,
		})
		for (const row of rows) {
			try {
				await deleteDoc(request, doctype, row.name)
			} catch {
				// best-effort cleanup; ignore already-deleted / linked rows
			}
		}
	}
}
