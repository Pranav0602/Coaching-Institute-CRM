import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { useAuthMock, apiMock } = vi.hoisted(() => ({
  useAuthMock: vi.fn(),
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), patch: vi.fn(() => Promise.resolve({ data: {} })), post: vi.fn(() => Promise.resolve({ data: {} })) },
}));

vi.mock('../../services/api', () => ({ default: apiMock }));
vi.mock('../../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});

import { StudentProfileDialog } from './StudentProfileDialog';
import { ROLES } from '../../context/AuthContext';

const row = {
  id: 'u1', full_name: 'Asha', branch_id: 'b1',
  user: { id: 'u1', first_name: 'Asha', last_name: 'Patil', email: 'a@x.com', phone: '1', branch: 'b1', is_active: true },
  profile: {
    id: 'R1', reg_no: 'R1', user: 'u1', gender: 'MALE', college_name: 'MIT', agreed_fee: '0',
    completed_batches: [], pending_batches: [], ongoing_batch: null,
  },
};

describe('StudentProfileDialog College Name', () => {
  beforeEach(() => {
    useAuthMock.mockReset(); apiMock.get.mockClear(); apiMock.patch.mockClear();
    useAuthMock.mockReturnValue({ user: { role_code: ROLES.RECEPTIONIST, id: 'staff1' } });
  });

  it('displays saved College Name label in details view', async () => {
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('tab', { name: /Academics & Attendance/i }));
    expect(screen.getByText('College Name')).toBeTruthy();
    expect(screen.getByText('MIT')).toBeTruthy();
  });

  it('editable for authorized staff and sent on save', async () => {
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: /Edit Student Profile/i }));
    const field = screen.getByLabelText('College Name');
    fireEvent.change(field, { target: { value: 'Stanford' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Profile/i }));
    await waitFor(() => expect(apiMock.patch).toHaveBeenCalled());
    const profilePatch = apiMock.patch.mock.calls.find((c) => String(c[0]).includes('/profiles/students/'));
    expect(profilePatch[1].college_name).toBe('Stanford');
  });
});
