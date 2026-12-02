import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(() => Promise.resolve({ data: {} })) },
}));
vi.mock('../../services/api', () => ({ default: apiMock }));

import { InstallmentScheduleSection } from './InstallmentScheduleSection';

describe('InstallmentScheduleSection duration + down payment', () => {
  beforeEach(() => { apiMock.get.mockClear(); apiMock.post.mockClear(); apiMock.get.mockResolvedValue({ data: [] }); });

  it('loads schedule and exposes duration editing in edit mode', async () => {
    apiMock.get.mockResolvedValue({ data: [] });
    render(<InstallmentScheduleSection studentId="u1" agreedFee={10000} canEdit />);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith('/finance/installments/', { params: { student_id: 'u1' } }));
    fireEvent.click(await screen.findByRole('button', { name: /Edit schedule/i }));
    expect(screen.getByLabelText(/Payment Duration \/ Interval/i)).toBeTruthy();
    expect(screen.getByLabelText(/Down Payment/i)).toBeTruthy();
    expect(screen.getByLabelText(/First Payment Date/i)).toBeTruthy();
  });

  it('sends duration + down payment + explicit rows on save', async () => {
    apiMock.get.mockResolvedValue({ data: [] });
    render(<InstallmentScheduleSection studentId="u1" agreedFee={10000} canEdit />);
    fireEvent.click(await screen.findByRole('button', { name: /Edit schedule/i }));
    // regenerate from duration
    fireEvent.click(screen.getByRole('button', { name: /Regenerate from duration/i }));
    fireEvent.click(screen.getByRole('button', { name: /Save schedule/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalledWith('/finance/fee-plans/update-plan/', expect.objectContaining({
      student_id: 'u1',
      installment_duration: 'MONTHLY',
      down_payment: 0,
      first_payment_date: expect.any(String),
      installments: expect.any(Array),
    })));
  });

  it('preserves paid/partially-paid installment protection (keeps id + paid row)', async () => {
    apiMock.get.mockImplementation((url) => {
      if (url === '/finance/installments/') return Promise.resolve({ data: [{ id: 'i1', installment_number: 1, due_date: '2026-02-01', amount: '5000.00', paid_amount: '5000.00', remaining_amount: '0.00', status: 'PAID' }] });
      return Promise.resolve({ data: [] });
    });
    render(<InstallmentScheduleSection studentId="u1" agreedFee={10000} canEdit />);
    fireEvent.click(await screen.findByRole('button', { name: /Edit schedule/i }));
    // existing paid row retained with its id
    expect(screen.getByText(/Paid:/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Save schedule/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
    const payload = apiMock.post.mock.calls[0][1];
    expect(payload.installments.some((r) => r.id === 'i1')).toBe(true);
  });
});
