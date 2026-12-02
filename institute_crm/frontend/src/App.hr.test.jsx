import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const useAuthMock = vi.fn();

vi.mock('./services/api', () => ({
  default: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}));
vi.mock('./context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});
vi.mock('./components/layout/MainLayout', () => ({ MainLayout: ({ children }) => <>{children}</> }));
vi.mock('../src/services/placements', () => ({ default: {}, }));
vi.mock('./services/placements', () => ({
  default: {
    analytics: vi.fn(() => Promise.resolve(null)),
    listOffers: vi.fn(() => Promise.resolve([])),
    mySummary: vi.fn(() => Promise.resolve(null)),
  },
}));

import { DashboardRouter, RequireRole } from './App';
import { ROLES } from './context/AuthContext';

describe('HR role routing', () => {
  beforeEach(() => { useAuthMock.mockReset(); });

  it('HR role exists in ROLES', () => {
    expect(ROLES.HR).toBe('HR');
  });

  it('DashboardRouter renders HRDashboard for HR', async () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.HR, isAuthenticated: true });
    render(<MemoryRouter><DashboardRouter /></MemoryRouter>);
    expect(await screen.findByText('Human Resources')).toBeTruthy();
  });

  it('RequireRole allows HR when permitted', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.HR });
    render(
      <MemoryRouter initialEntries={['/placements']}>
        <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.HR, ROLES.STUDENT]}>
          <div>placements</div>
        </RequireRole>
      </MemoryRouter>,
    );
    expect(screen.getByText('placements')).toBeTruthy();
  });

  it('RequireRole blocks HR from admin-only routes', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.HR });
    render(
      <MemoryRouter initialEntries={['/users']} initialIndex={0}>
        <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]}>
          <div>user admin</div>
        </RequireRole>
      </MemoryRouter>,
    );
    expect(screen.queryByText('user admin')).toBeNull();
  });
});
