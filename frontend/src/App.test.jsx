import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'

const docs = [{ id: 'doc-1', filename: 'invoice.pdf', status: 'needs_review', index_status: 'ready',
  created_at: '2025-04-18T10:00:00Z' }]

beforeEach(() => {
  window.location.hash = '#/workspace'
  vi.stubGlobal('fetch', vi.fn(async url => {
    const path = String(url)
    const data = path.includes('/dashboard/summary') ? { total: 1, statuses: { needs_review: 1 } }
      : path.includes('/documents/doc-1') ? { ...docs[0], revision: 1, history: [], extracted_text: 'Invoice',
        invoices: [{ id: 'inv-1', data: { invoice_number: 'INV-1', total: '110.00', line_items: [] },
          validation_errors: [{ field: 'total', message: 'Check total' }] }] }
      : { documents: docs }
    return { ok: true, json: async () => data }
  }))
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Document workspace', () => {
  it('shows live counts and documents', async () => {
    render(<App />)
    expect(await screen.findByText('invoice.pdf')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Document workspace' })).toBeInTheDocument()
    expect(screen.getAllByText('Needs review').length).toBeGreaterThan(0)
  })

  it('opens the upload dialog and queues selected files', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText('invoice.pdf')
    await user.click(screen.getByRole('button', { name: 'Upload documents' }))
    expect(screen.getByRole('dialog', { name: 'Upload documents' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Queue upload' })).toBeDisabled()
    const input = document.querySelector('input[type=file]')
    await user.upload(input, new File(['test'], 'new.csv', { type: 'text/csv' }))
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => ({ documents: [{ id: 'new', status: 'queued' }] }) }))
    await user.click(screen.getByRole('button', { name: 'Queue upload' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(fetch.mock.calls.some(([url, opts]) => url === '/api/documents/upload' && opts.method === 'POST')).toBe(true)
  })

  it('opens a record and exposes validation and edit controls', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: /^invoice\.pdf/ }))
    expect(await screen.findByText(/Check total/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Edit values' }))
    expect(screen.getByLabelText('Invoice number')).toHaveValue('INV-1')
    expect(screen.getByRole('button', { name: 'Save correction' })).toBeInTheDocument()
  })

  it('shows an API error without hiding navigation', async () => {
    fetch.mockImplementation(async () => { throw new Error('Network unavailable') })
    render(<App />)
    expect(await screen.findByText('Cannot reach the API. Check the backend and refresh.')).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument()
  })
})
