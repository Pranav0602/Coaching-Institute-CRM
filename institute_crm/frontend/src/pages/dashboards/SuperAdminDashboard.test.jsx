import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';

vi.mock('react-chartjs-2', () => ({ Line: () => <div />, Bar: () => <div /> }));
vi.mock('chart.js', () => ({
  Chart: { register: vi.fn() },
  CategoryScale: {}, LinearScale: {}, PointElement: {}, LineElement: {}, BarElement: {},
  Title: {}, Tooltip: {}, Legend: {},
}));
vi.mock('@mui/icons-material', () => ({
  People: () => null, School: () => null, AttachMoney: () => null,
  TrendingUp: () => null, Group: () => null, ArrowUpward: () => null, Business: () => null,
}));

const apiGet = vi.fn();
vi.mock('../../services/api', () => ({
  default: { get: (...args) => apiGet(...args) },
  unwrapData: (res) => res?.data ?? res,
}));

const useBranchMock = vi.fn();
vi.mock('../../context/BranchContext', () => ({ useBranch: (...args) => useBranchMock(...args) }));

import { SuperAdminDashboard } from './SuperAdminDashboard';

const BRANCH_A = { id: '11111111-1111-1111-1111-111111111111', code: 'AA', name: 'Alpha' };
const BRANCH_B = { id: '22222222-2222-2222-2222-222222222222', code: 'BB', name: 'Beta' };

const payloadFor = (branchName) => ({
  cards: { total_students: 5, total_fee_collection: 1000, active_batches: 1, active_courses: 1, todays_attendance_pct: 90 },
  charts: {
    growth_and_revenue: [],
    branch_performance: [{ branch_id: 'x', branch: branchName, students: 5, active_enrolments: 5, revenue: 1000 }],
    recent_activity: [{ id: 'a1', type: 'admission', title: 'Jane Doe', detail: 'Course', batch: 'B1', branch: branchName, date: '2026-01-01' }],
  },
});
const dashboardElement = () => (
  <MemoryRouter>
    <SuperAdminDashboard />
  </MemoryRouter>
);

describe('SuperAdminDashboard branch scoping', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiGet.mockImplementation(() => Promise.resolve({ data: payloadFor('Alpha') }));
  });

  it('fetches every section for the selected branch only', async () => {
    useBranchMock.mockReturnValue({ selectedBranchId: BRANCH_A.id, selectedBranch: BRANCH_A, loading: false });
    render(dashboardElement());
    await waitFor(() => expect(apiGet).toHaveBeenCalledWith('/analytics/dashboard/', { params: { branch_id: BRANCH_A.id } }));
    await screen.findByText(/Showing data for Alpha/);
    expect(screen.getByText(/Recent Activity/)).toBeTruthy();
    expect(screen.getByText('Jane Doe')).toBeTruthy();
  });

  it('never fetches without a selected branch (no all-branches default)', async () => {
    useBranchMock.mockReturnValue({ selectedBranchId: '', selectedBranch: null, loading: false });
    render(dashboardElement());
    await screen.findByText('Select a branch');
    expect(apiGet).not.toHaveBeenCalled();
  });

  it('refetches all sections together when the selected branch changes', async () => {
    const { rerender } = render(dashboardElement());
    useBranchMock.mockReturnValue({ selectedBranchId: BRANCH_A.id, selectedBranch: BRANCH_A, loading: false });
    rerender(dashboardElement());
    await waitFor(() => expect(apiGet).toHaveBeenCalledWith('/analytics/dashboard/', { params: { branch_id: BRANCH_A.id } }));

    apiGet.mockClear();
    useBranchMock.mockReturnValue({ selectedBranchId: BRANCH_B.id, selectedBranch: BRANCH_B, loading: false });
    rerender(dashboardElement());
    await waitFor(() => expect(apiGet).toHaveBeenCalledWith('/analytics/dashboard/', { params: { branch_id: BRANCH_B.id } }));
    expect(apiGet).toHaveBeenCalledTimes(1);
  });

  it('navigates to Batches Progress client-side and retains the selected branch context', async () => {
    useBranchMock.mockReturnValue({ selectedBranchId: BRANCH_B.id, selectedBranch: BRANCH_B, loading: false });
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<SuperAdminDashboard />} />
          <Route path="/batches" element={<div>Batch route · {useBranchMock().selectedBranchId}</div>} />
        </Routes>
      </MemoryRouter>,
    );

    const batchesLink = await screen.findByRole('link', { name: 'Open Batches Progress' });
    expect(batchesLink.getAttribute('href')).toBe('/batches');
    fireEvent.click(batchesLink);
    expect(await screen.findByText(`Batch route · ${BRANCH_B.id}`)).toBeTruthy();
  });
});
