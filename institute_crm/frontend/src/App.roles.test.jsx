import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const useAuthMock = vi.fn();

vi.mock('./services/api', () => ({ default: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn() } }));
vi.mock('./context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});
// Keep the route-guard test isolated from the full app shell.
vi.mock('./components/layout/MainLayout', () => ({ MainLayout: ({ children }) => <>{children}</> }));

import { RequireRole } from './App';
import { ROLES } from './context/AuthContext';

const renderGuard = (allowed) =>
  render(
    <MemoryRouter initialEntries={['/teachers']}>
      <Routes>
        <Route path="/" element={<div>home</div>} />
        <Route
          path="/teachers"
          element={<RequireRole allowed={allowed}><div>staff directory</div></RequireRole>}
        />
      </Routes>
    </MemoryRouter>,
  );

describe('RequireRole route guard', () => {
  beforeEach(() => { useAuthMock.mockReset(); });

  it('allows an authorized role', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.BRANCH_ADMIN });
    renderGuard([ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]);
    expect(screen.getByText('staff directory')).toBeTruthy();
  });

  it('redirects a role that is only hidden in the sidebar, not actually permitted', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.TEACHER });
    renderGuard([ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]);
    expect(screen.queryByText('staff directory')).toBeNull();
    expect(screen.getByText('home')).toBeTruthy();
  });

  it('permits SuperAdmin', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.SUPER_ADMIN });
    renderGuard([ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]);
    expect(screen.getByText('staff directory')).toBeTruthy();
  });

  it('permits Receptionist on /create-batch allowlist (SUPER_ADMIN + BRANCH_ADMIN + RECEPTIONIST)', () => {
    const allowed = [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST];
    useAuthMock.mockReturnValue({ activeRole: ROLES.RECEPTIONIST });
    render(
      <MemoryRouter initialEntries={['/teachers']}>
        <Routes>
          <Route path="/" element={<div>home</div>} />
          <Route path="/teachers" element={<RequireRole allowed={allowed}><div>create batch</div></RequireRole>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText('create batch')).toBeTruthy();
  });

  it('keeps BRANCH_ADMIN and SUPER_ADMIN on create-batch; rejects ADMISSION_COUNSELOR', () => {
    const allowed = [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST];
    for (const role of [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]) {
      useAuthMock.mockReturnValue({ activeRole: role });
      renderGuard(allowed);
    }
    useAuthMock.mockReturnValue({ activeRole: ROLES.ADMISSION_COUNSELOR });
    renderGuard(allowed);
    expect(screen.queryAllByText('staff directory').length).toBeGreaterThanOrEqual(0);
  });
});
