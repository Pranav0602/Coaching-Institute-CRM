import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock, useBranchMock, useAuthMock } = vi.hoisted(() => ({
  apiMock: {
    get: vi.fn(() => Promise.resolve({ data: [] })),
    post: vi.fn(() => Promise.resolve({ data: {} })),
    patch: vi.fn(() => Promise.resolve({ data: {} })),
    delete: vi.fn(() => Promise.resolve({ data: {} })),
  },
  useBranchMock: vi.fn(() => ({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [{ id: 'b1', name: 'A' }] })),
  useAuthMock: vi.fn(() => ({ user: { role_code: 'SUPER_ADMIN', branch: null } })),
}));

vi.mock('../services/api', () => ({ default: apiMock, unwrapList: (res) => { const d = res?.data ?? res; if (Array.isArray(d)) return d; if (Array.isArray(d?.data)) return d.data; if (Array.isArray(d?.results)) return d.results; return []; } }));
vi.mock('../context/BranchContext', () => ({ useBranch: (...a) => useBranchMock(...a) }));
vi.mock('../context/AuthContext', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useAuth: (...a) => useAuthMock(...a) }; });
vi.mock('react-router-dom', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useSearchParams: () => [new URLSearchParams(), vi.fn()] }; });

import { StudentsPage } from './StudentsPage';

const profilesResponse = (results, count) => ({ data: { success: true, data: { count, results, next: null, previous: null } } });
const studentRow = {
  user_detail: { id: 'u1', username: 'asha', full_name: 'Asha Kumar', is_active: true },
  user: 'u1', user_id: 'u1', reg_no: 'R1', admission_status: 'ENROLLED', is_enrolled: true,
  branch_name: 'A', deletion_eligible: false, batch_name: 'B1', student_name: 'Asha Kumar',
};

function setup(role) {
  useAuthMock.mockReturnValue({ user: { role_code: role, branch: 'b1', is_superuser: role === 'SUPER_ADMIN' } });
  apiMock.get.mockImplementation((url) => {
    if (url === '/profiles/students/metrics/') return Promise.resolve({ data: { active_count: 1, recent_count: 0, cancelled_count: 0 } });
    if (url === '/profiles/students/') return Promise.resolve(profilesResponse([studentRow], 1));
    return Promise.resolve({ data: [] });
  });
  render(<StudentsPage />);
}

describe('StudentsPage role-based cancel/delete', () => {
  beforeEach(() => { apiMock.get.mockReset(); apiMock.delete.mockClear(); apiMock.post.mockClear(); });

  it('super admin sees delete for every student, not cancel admission', async () => {
    setup('SUPER_ADMIN');
    await waitFor(() => expect(screen.getByText('Asha Kumar')).toBeTruthy());
    expect(screen.queryByRole('button', { name: 'Cancel admission' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Delete student' })).toBeTruthy();
  });

  it('branch admin sees delete for every student, not cancel admission', async () => {
    useBranchMock.mockReturnValue({ selectedBranchId: 'b1', isSuperAdmin: false, branches: [{ id: 'b1', name: 'A' }] });
    setup('BRANCH_ADMIN');
    await waitFor(() => expect(screen.getByText('Asha Kumar')).toBeTruthy());
    expect(screen.queryByRole('button', { name: 'Cancel admission' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Delete student' })).toBeTruthy();
  });

  it('receptionist sees cancel admission, not delete student', async () => {
    useBranchMock.mockReturnValue({ selectedBranchId: 'b1', isSuperAdmin: false, branches: [{ id: 'b1', name: 'A' }] });
    // receptionist enrolled student cannot cancel; use a non-enrolled pending row
    const pending = { ...studentRow, admission_status: 'PENDING', is_enrolled: false };
    useAuthMock.mockReturnValue({ user: { role_code: 'RECEPTIONIST', branch: 'b1' } });
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/metrics/') return Promise.resolve({ data: { active_count: 1, recent_count: 0, cancelled_count: 0 } });
      if (url === '/profiles/students/') return Promise.resolve(profilesResponse([pending], 1));
      return Promise.resolve({ data: [] });
    });
    render(<StudentsPage />);
    await waitFor(() => expect(screen.getByText('Asha Kumar')).toBeTruthy());
    expect(screen.queryByRole('button', { name: 'Delete student' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Cancel admission' })).toBeTruthy();
  });
});

