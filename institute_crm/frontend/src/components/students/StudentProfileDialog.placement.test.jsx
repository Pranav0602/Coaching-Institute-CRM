import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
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

const placementSummary = {
  placement_status: 'PLACED',
  is_placement_eligible: true,
  resume_url: 'https://example.com/cv.pdf',
  portfolio_url: 'https://x.dev',
  linkedin_url: 'https://linkedin.com/in/x',
  skills_summary: 'Python, Django',
  preferred_roles: ['Backend Engineer'],
  preferred_locations: ['Pune'],
  placed_company: 'Acme Corp',
  placed_role: 'Engineer',
  placed_package: '1200000',
  eligible_offers_count: 2,
  interested_offers_count: 1,
  applied_offers_count: 3,
  eligible_offers: [{ id: 'o1', company_name: 'Acme', job_title: 'Eng' }],
  interested_offers: [{ id: 'o2', company_name: 'Beta', job_title: 'Dev' }],
  applied_offers: [{ id: 'a1', status: 'APPLIED', job_offer: { company_name: 'Gamma', job_title: 'SWE' } }],
};

const row = {
  id: 'u1', full_name: 'Asha', branch_id: 'b1',
  user: { id: 'u1', first_name: 'Asha', last_name: 'Patil', email: 'a@x.com', phone: '1', branch: 'b1', is_active: true },
  profile: {
    id: 'R1', reg_no: 'R1', user: 'u1', gender: 'MALE', agreed_fee: '0',
    completed_batches: [], pending_batches: [], ongoing_batch: null,
    placement_summary: placementSummary,
  },
};

describe('StudentProfileDialog Placement section', () => {
  beforeEach(() => {
    useAuthMock.mockReset(); apiMock.get.mockClear(); apiMock.patch.mockClear();
    useAuthMock.mockReturnValue({ user: { role_code: ROLES.HR, id: 'hr1' } });
  });

  it('shows placement section with status, links, skills, placed details', () => {
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('tab', { name: /^Placement$/i }));
    expect(screen.getAllByText('Placement').length).toBeGreaterThan(0);
    expect(screen.getByText('PLACED')).toBeTruthy();
    expect(screen.getAllByText('Resume').length).toBeGreaterThan(0);
    expect(screen.getAllByText('LinkedIn').length).toBeGreaterThan(0);
    expect(screen.getByText('Python, Django')).toBeTruthy();
    expect(screen.getByText('Acme Corp')).toBeTruthy();
    // eligible / interested / applied counts
    expect(screen.getByText('Eligible offers')).toBeTruthy();
    expect(screen.getByText('Interested offers')).toBeTruthy();
    expect(screen.getByText('Applied offers')).toBeTruthy();
    expect(screen.getAllByText('2').length).toBeGreaterThan(0);
    expect(screen.getAllByText('1').length).toBeGreaterThan(0);
    expect(screen.getAllByText('3').length).toBeGreaterThan(0);
  });

  it('HR can edit placement', () => {
    render(<StudentProfileDialog open row={row} onClose={() => {}} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole('tab', { name: /^Placement$/i }));
    expect(screen.getByRole('button', { name: /Edit placement/i })).toBeTruthy();
  });
});

