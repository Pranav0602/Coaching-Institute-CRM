import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock, useBranchMock, useAuthMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(() => Promise.resolve({ data: {} })), delete: vi.fn(() => Promise.resolve({ data: {} })) },
  useBranchMock: vi.fn(() => ({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [{ id: 'b1', name: 'A' }] })),
  useAuthMock: vi.fn(() => ({ user: { role_code: 'SUPER_ADMIN', branch: null } })),
}));

vi.mock('../../services/api', () => ({ default: apiMock, unwrapList: (res) => { const d = res?.data ?? res; if (Array.isArray(d)) return d; if (Array.isArray(d?.data)) return d.data; if (Array.isArray(d?.results)) return d.results; return []; } }));
vi.mock('../../context/BranchContext', () => ({ useBranch: (...a) => useBranchMock(...a) }));
vi.mock('../../context/AuthContext', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useAuth: (...a) => useAuthMock(...a) }; });

import { TeacherAssignmentsPanel } from './TeacherAssignmentsPanel';

describe('TeacherAssignmentsPanel branch context', () => {
  beforeEach(() => { apiMock.get.mockClear(); useBranchMock.mockReturnValue({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [{ id: 'b1', name: 'A' }] }); });

  it('uses useBranch().isSuperAdmin (not user.role_code) and scopes by selectedBranchId', async () => {
    render(<TeacherAssignmentsPanel />);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith('/academics/teacher-assignments/', { params: { branch_id: 'b1' } }));
  });
});
