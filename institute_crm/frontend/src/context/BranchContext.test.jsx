import React from 'react';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const useAuthMock = vi.fn();

vi.mock('../services/api', () => ({
  default: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn() },
  unwrapList: (res) => {
    const d = res?.data ?? res;
    if (Array.isArray(d)) return d;
    if (Array.isArray(d?.data)) return d.data;
    if (Array.isArray(d?.results)) return d.results;
    return [];
  },
}));
vi.mock('./AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});

import api from '../services/api';
import { BranchProvider, useBranch } from './BranchContext';
import { ROLES } from './AuthContext';

const BRANCHES = [
  { id: '11111111-1111-1111-1111-111111111111', code: 'AA', name: 'Alpha' },
  { id: '22222222-2222-2222-2222-222222222222', code: 'BB', name: 'Beta' },
];

const Probe = () => {
  const { branches, selectedBranchId, selectedBranch, setSelectedBranchId } = useBranch();
  return (
    <div>
      <span data-testid="count">{branches.length}</span>
      <span data-testid="selected-id">{selectedBranchId}</span>
      <span data-testid="selected-name">{selectedBranch ? selectedBranch.name : 'none'}</span>
      <button onClick={() => setSelectedBranchId(BRANCHES[1].id)}>switch</button>
    </div>
  );
};

const renderProvider = () =>
  render(
    <BranchProvider>
      <Probe />
    </BranchProvider>,
  );

describe('BranchContext', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthMock.mockReturnValue({ activeRole: ROLES.SUPER_ADMIN, user: { id: 'u1' } });
    api.get.mockResolvedValue({ data: BRANCHES });
  });

  it('loads branches for super admins and auto-selects the first branch (never all-branches)', async () => {
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('count').textContent).toBe('2'));
    await waitFor(() => expect(screen.getByTestId('selected-id').textContent).toBe(BRANCHES[0].id));
    expect(screen.getByTestId('selected-name').textContent).toBe('Alpha');
  });

  it('lets the super admin switch branches at any time', async () => {
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('selected-name').textContent).toBe('Alpha'));
    fireEvent.click(screen.getByText('switch'));
    await waitFor(() => expect(screen.getByTestId('selected-name').textContent).toBe('Beta'));
    expect(screen.getByTestId('selected-id').textContent).toBe(BRANCHES[1].id);
  });

  it('does not fetch branches for non-super-admin roles', async () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.BRANCH_ADMIN, user: { id: 'u2' } });
    renderProvider();
    await waitFor(() => expect(screen.getByTestId('count').textContent).toBe('0'));
    expect(api.get).not.toHaveBeenCalledWith('/accounts/branches/');
    expect(screen.getByTestId('selected-id').textContent).toBe('');
  });
});
