import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({
  apiMock: {
    get: vi.fn(() => Promise.resolve({ data: [] })),
    patch: vi.fn(() => Promise.resolve({ data: {} })),
    post: vi.fn(() => Promise.resolve({ data: {} })),
  },
}));

vi.mock('../../services/api', () => ({ default: apiMock }));
vi.mock('../../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: () => ({ user: { role_code: 'RECEPTIONIST', id: 'staff1' } }) };
});
vi.mock('./InstallmentScheduleSection', () => ({ InstallmentScheduleSection: () => <div /> }));
vi.mock('./EnrolmentEditDialog', () => ({ EnrolmentEditDialog: () => null }));

import { StudentProfileDialog } from './StudentProfileDialog';

const row = {
  id: 'u1',
  full_name: 'Asha Kumar',
  user: { id: 'u1', first_name: 'Asha', last_name: 'Kumar', email: 'a@x.com', phone: '1', is_active: true },
  profile: {
    id: 'R1', reg_no: 'R1', user: 'u1', gender: 'MALE',
    agreed_fee: '12000.00', total_paid: '2500.00', fees_paid: '2500.00',
    pending_balance: '9500.00', outstanding_balance: '9500.00',
    fee_summary: {
      agreed_fee: '12000.00', billed_total: '12000.00', total_paid: '2500.00',
      fees_paid: '2500.00', pending_balance: '9500.00', outstanding_balance: '9500.00',
    },
    completed_batches: [], pending_batches: [], ongoing_batch: null,
  },
};

describe('StudentProfileDialog fee accuracy + refresh', () => {
  beforeEach(() => {
    apiMock.get.mockClear(); apiMock.patch.mockClear(); apiMock.post.mockClear();
    apiMock.get.mockResolvedValue({ data: [] });
    apiMock.patch.mockResolvedValue({ data: {} });
  });

  it('shows mutually consistent Agreed / Billed Fee, Fees Paid, Pending Balance', () => {
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('tab', { name: /Fee Plan/i }));
    expect(screen.getByText('Agreed / Billed Fee')).toBeTruthy();
    expect(screen.getByText('₹12,000')).toBeTruthy();
    expect(screen.getByText('Fees Paid')).toBeTruthy();
    expect(screen.getByText('₹2,500')).toBeTruthy();
    expect(screen.getByText('Pending Balance')).toBeTruthy();
    expect(screen.getByText('₹9,500')).toBeTruthy();
  });

  it('renders updated server profile/fee summary when row refreshes without stale snapshot', () => {
    const { rerender } = render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('tab', { name: /Fee Plan/i }));
    expect(screen.getByText('₹9,500')).toBeTruthy();
    const updated = {
      ...row,
      profile: {
        ...row.profile,
        total_paid: '4500.00', fees_paid: '4500.00', pending_balance: '7500.00', outstanding_balance: '7500.00',
        fee_summary: { ...row.profile.fee_summary, total_paid: '4500.00', fees_paid: '4500.00', pending_balance: '7500.00', outstanding_balance: '7500.00' },
      },
    };
    rerender(<StudentProfileDialog open row={updated} onClose={() => {}} onUpdated={() => {}} />);
    expect(screen.getByText('₹4,500')).toBeTruthy();
    expect(screen.getByText('₹7,500')).toBeTruthy();
  });

  it('saves agreed fee, awaits onUpdated, and does not keep stale local fee snapshot', async () => {
    const onUpdated = vi.fn(() => Promise.resolve());
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={onUpdated} />);
    fireEvent.click(screen.getByRole('button', { name: /Edit Student Profile/i }));
    const agreed = screen.getByLabelText(/Agreed Fee/i);
    fireEvent.change(agreed, { target: { value: '15000' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Profile/i }));
    await waitFor(() => expect(onUpdated).toHaveBeenCalled());
    const profilePatch = apiMock.patch.mock.calls.find((call) => String(call[0]).includes('/profiles/students/'));
    expect(profilePatch[1].agreed_fee).toBe(15000);
  });
});
