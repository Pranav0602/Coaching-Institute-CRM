import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const useAuthMock = vi.fn();
vi.mock('../../services/api', () => ({ default: { get: vi.fn(() => Promise.resolve({ data: [] })) } }));
vi.mock('../../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: (...args) => useAuthMock(...args) };
});

import { Sidebar } from './Sidebar';
import { ROLES } from '../../context/AuthContext';
import { STAFF_ROLES } from '../teachers/staffFilters';

describe('Sidebar HR + placement items', () => {
  beforeEach(() => { useAuthMock.mockReset(); });

  it('STAFF_ROLES includes HR', () => {
    expect(STAFF_ROLES).toContain('HR');
  });

  it('HR sidebar shows placement management items', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.HR });
    render(<MemoryRouter><Sidebar open onClose={() => {}} /></MemoryRouter>);
    expect(screen.getByText('HR Dashboard')).toBeTruthy();
    expect(screen.getByText('Job Offers & Placements')).toBeTruthy();
    expect(screen.getByText('Placement Alerts')).toBeTruthy();
    expect(screen.getByText('Student Placement Directory')).toBeTruthy();
  });

  it('Student sidebar shows Placements', () => {
    useAuthMock.mockReturnValue({ activeRole: ROLES.STUDENT });
    render(<MemoryRouter><Sidebar open onClose={() => {}} /></MemoryRouter>);
    // 'Placements' is now also a section heading, so query the nav link itself.
    expect(screen.getByRole('link', { name: 'Placements' }).getAttribute('href')).toBe('/placements');
  });
});
