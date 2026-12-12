import React from 'react';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({
  apiMock: {
    get: vi.fn(() => Promise.resolve({ data: [] })),
    post: vi.fn(() => Promise.resolve({ data: {} })),
    patch: vi.fn(() => Promise.resolve({ data: {} })),
    delete: vi.fn(() => Promise.resolve({ data: {} })),
  },
}));

vi.mock('../services/api', () => ({
  default: apiMock,
  unwrapList: (res) => { const d = res?.data ?? res; if (Array.isArray(d)) return d; if (Array.isArray(d?.data)) return d.data; if (Array.isArray(d?.results)) return d.results; return []; },
}));
vi.mock('../context/BranchContext', () => ({ useBranch: () => ({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [] }) }));
vi.mock('../context/AuthContext', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useAuth: () => ({ user: { role_code: 'SUPER_ADMIN' } }) }; });
vi.mock('react-router-dom', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useSearchParams: () => [new URLSearchParams(), vi.fn()] }; });
vi.mock('../components/students/AddStudentModal', () => ({ AddStudentModal: () => null }));

let currentProfile;
let profileDialogProps;
vi.mock('../components/students/StudentProfileDialog', () => ({
  StudentProfileDialog: (props) => {
    profileDialogProps = props;
    if (!props.open || !props.row) return null;
    const profile = props.row.profile;
    return (
      <div>
        <span data-testid="agreed">{profile.agreed_fee}</span>
        <span data-testid="paid">{profile.total_paid}</span>
        <span data-testid="pending">{profile.pending_balance}</span>
        <span data-testid="fee-summary-pending">{profile.fee_summary?.pending_balance}</span>
        <button type="button" onClick={props.onUpdated}>refresh-profile</button>
      </div>
    );
  },
}));

import { StudentsPage } from './StudentsPage';

const profilesResponse = (results, count = results.length) => ({ data: { success: true, data: { count, results, next: null, previous: null } } });

const baseProfile = {
  id: 'R1', reg_no: 'R1', user: 'u1', user_detail: { id: 'u1', username: 'student', first_name: 'A', last_name: 'B' },
  student_name: 'A B', branch: 'b1', agreed_fee: '10000.00', total_paid: '2500.00', fees_paid: '2500.00',
  pending_balance: '7500.00', outstanding_balance: '7500.00', fee_summary: { pending_balance: '7500.00', total_paid: '2500.00', agreed_fee: '10000.00', billed_total: '10000.00' },
  completed_batches: [], pending_batches: [], ongoing_batch: null,
};

describe('StudentsPage selectedRow refresh', () => {
  beforeEach(() => {
    currentProfile = { ...baseProfile, profile: undefined };
    apiMock.get.mockReset();
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/metrics/') return Promise.resolve({ data: { active_count: 1, recent_count: 1, cancelled_count: 0 } });
      if (url === '/profiles/students/') return Promise.resolve(profilesResponse([currentProfile]));
      return Promise.resolve({ data: [] });
    });
  });

  it('refreshes open dialog profile + fee_summary from latest server response on onUpdated', async () => {
    render(<StudentsPage />);
    await waitFor(() => expect(screen.getAllByText('A B').length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole('button', { name: /View profile/i }));
    await waitFor(() => expect(screen.getByTestId('pending').textContent).toBe('7500.00'));

    currentProfile = {
      ...baseProfile,
      agreed_fee: '12000.00', total_paid: '4500.00', fees_paid: '4500.00',
      pending_balance: '7500.00', outstanding_balance: '7500.00',
      fee_summary: { pending_balance: '7500.00', total_paid: '4500.00', agreed_fee: '12000.00', billed_total: '12000.00' },
    };

    fireEvent.click(screen.getByRole('button', { name: /refresh-profile/i }));
    await waitFor(() => expect(screen.getByTestId('agreed').textContent).toBe('12000.00'));
    expect(screen.getByTestId('paid').textContent).toBe('4500.00');
    expect(screen.getByTestId('pending').textContent).toBe('7500.00');
    expect(screen.getByTestId('fee-summary-pending').textContent).toBe('7500.00');
    expect(profileDialogProps.row.profile.total_paid).toBe('4500.00');
  });
});
