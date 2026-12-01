import React from 'react';
import { render, screen } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { useAuthMock, apiMock } = vi.hoisted(() => ({
  useAuthMock: vi.fn(),
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(() => Promise.resolve({ data: {} })) },
}));

vi.mock('../services/api', () => ({ default: apiMock }));
vi.mock('../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});
vi.mock('./PageLayout', () => ({ PageHeader: () => <div /> }));

import { CreateBatchPage } from './CreateBatchPage';
import { ROLES } from '../context/AuthContext';

describe('CreateBatchPage role visibility', () => {
  beforeEach(() => { useAuthMock.mockReset(); apiMock.get.mockClear(); apiMock.post.mockClear(); });

  it('Receptionist can open page; Assigned Teachers hidden; teacher list not fetched', async () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.RECEPTIONIST, user: { role_code: ROLES.RECEPTIONIST } });
    render(<CreateBatchPage />);
    expect(screen.getByRole('button', { name: 'Create batch' })).toBeTruthy();
    expect(screen.queryByLabelText(/Assigned Teachers/i)).toBeNull();
    // wait for effects
    await new Promise((r) => setTimeout(r, 0));
    expect(apiMock.get).not.toHaveBeenCalledWith('/accounts/users/?role=TEACHER');
  });

  it('Admin sees Assigned Teachers control', async () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.BRANCH_ADMIN, user: { role_code: ROLES.BRANCH_ADMIN } });
    render(<CreateBatchPage />);
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByLabelText(/Assigned Teachers/i)).not.toBeNull();
  });
});
