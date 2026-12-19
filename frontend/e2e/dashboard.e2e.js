import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const doc = { id: 'demo-1', filename: 'invoice.pdf', status: 'needs_review', index_status: 'ready',
      created_at: '2025-04-18T10:00:00Z' }
    let body = { documents: [doc] }
    if (path.endsWith('/dashboard/summary')) body = { total: 1, statuses: { needs_review: 1 } }
    if (path.endsWith('/documents/demo-1')) body = { ...doc, revision: 1, history: [], extracted_text: 'Invoice',
      invoices: [{ id: 'inv-1', data: { invoice_number: 'INV-1', supplier_name: 'Northstar', total: '110.00',
        line_items: [] }, validation_errors: [{ field: 'total', message: 'Check total' }] }] }
    if (path.endsWith('/documents/upload')) body = { documents: [{ id: 'new', status: 'queued', file: 'new.csv' }] }
    await route.fulfill({ json: body })
  })
})

test('workspace, detail review and upload', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Document workspace' })).toBeVisible()
  await expect(page.getByRole('button', { name: /invoice.pdf/ })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('workspace.png'), fullPage: true })
  await page.getByRole('button', { name: /invoice.pdf/ }).first().click()
  await expect(page.getByText('Check total')).toBeVisible()
  await page.getByRole('button', { name: 'Edit values' }).click()
  await expect(page.getByLabel('Invoice number')).toHaveValue('INV-1')
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.getByRole('link', { name: 'Back to workspace' }).click()
  await page.getByRole('button', { name: 'Upload documents' }).click()
  await page.locator('input[type=file]').setInputFiles({ name: 'new.csv', mimeType: 'text/csv', buffer: Buffer.from('x,y\n1,2') })
  await page.getByRole('button', { name: 'Queue upload' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('search and verification navigation', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Search', exact: true }).click()
  await page.getByLabel('Search query').fill('laptop')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Search results' })).toBeVisible()
  await page.getByRole('link', { name: 'Verification' }).click()
  await expect(page.getByRole('heading', { name: 'Verify documents' })).toBeVisible()
})
