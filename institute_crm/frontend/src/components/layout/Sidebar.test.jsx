import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const useAuthMock = vi.fn();

vi.mock('../../services/api', () => ({
  default: { get: vi.fn(() => Promise.resolve({ data: [] })) },
}));
vi.mock('../../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});

import { Sidebar } from './Sidebar';
import { ROLES } from '../../context/AuthContext';

const renderSidebar = () =>
  render(
    <MemoryRouter>
      <Sidebar open onClose={() => {}} />
    </MemoryRouter>,
  );

const linkFor = (name) => screen.getByRole('link', { name }).getAttribute('href');

describe('Sidebar navigation', () => {
  beforeEach(() => { useAuthMock.mockReset(); });

  it('SuperAdmin sees separate Students Directory and Staff Members entries', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.SUPER_ADMIN });
    renderSidebar();
    expect(linkFor('Students Directory')).toBe('/students');
    expect(linkFor('Staff Members')).toBe('/teachers');
    expect(linkFor('Batches Progress')).toBe('/batches');
    // mixed user list is no longer the SuperAdmin directory entry point
    expect(screen.queryByText('User Access & Roles')).toBeNull();
  });

  it('Reception retains Students Directory at /students', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.RECEPTIONIST });
    renderSidebar();
    expect(linkFor('Students Directory')).toBe('/students');
  });

  it('Receptionist sees Create Batch nav item at /create-batch', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.RECEPTIONIST });
    renderSidebar();
    expect(linkFor('Create Batch')).toBe('/create-batch');
  });

  it('Admission Counselor does NOT see Create Batch (not a batch creator)', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.ADMISSION_COUNSELOR });
    renderSidebar();
    expect(screen.queryByRole('link', { name: 'Create Batch' })).toBeNull();
  });

  it('Branch Admin retains Teachers & Staff at /teachers', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.BRANCH_ADMIN });
    renderSidebar();
    expect(screen.getByRole('link', { name: 'Teachers & Staff' }).getAttribute('href')).toBe('/teachers');
    expect(screen.getByRole('link', { name: 'Students & Batches' }).getAttribute('href')).toBe('/students');
    expect(screen.getByRole('link', { name: 'Batches Progress' }).getAttribute('href')).toBe('/batches');
  });
});
