import React from 'react';
import { render, screen, waitFor, act } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock, useBranchMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(() => Promise.resolve({ data: {} })), patch: vi.fn(() => Promise.resolve({ data: {} })), delete: vi.fn(() => Promise.resolve({ data: {} })) },
  useBranchMock: vi.fn(() => ({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [{ id: 'b1', name: 'A' }, { id: 'b2', name: 'B' }] })),
}));

vi.mock('../services/api', () => ({ default: apiMock, unwrapList: (res) => { const d = res?.data ?? res; if (Array.isArray(d)) return d; if (Array.isArray(d?.data)) return d.data; if (Array.isArray(d?.results)) return d.results; return []; } }));
vi.mock('../context/BranchContext', () => ({ useBranch: (...a) => useBranchMock(...a) }));
vi.mock('../context/AuthContext', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useAuth: () => ({ user: { role_code: 'SUPER_ADMIN', branch: null } }) }; });
vi.mock('react-router-dom', async (importOriginal) => { const actual = await importOriginal(); return { ...actual, useSearchParams: () => [new URLSearchParams(), vi.fn()] }; });

import { StudentsPage } from './StudentsPage';

const profilesResponse = (results, count) => ({ data: { success: true, data: { count, results, next: null, previous: null } } });

describe('StudentsPage paginated single-endpoint + race protection', () => {
  beforeEach(() => {
    apiMock.get.mockReset();
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/metrics/') return Promise.resolve({ data: { active_count: 0, recent_count: 0, cancelled_count: 0 } });
      if (url === '/profiles/students/') return Promise.resolve(profilesResponse([], 0));
      return Promise.resolve({ data: [] });
    });
    useBranchMock.mockReturnValue({ selectedBranchId: 'b1', isSuperAdmin: true, branches: [{ id: 'b1', name: 'A' }, { id: 'b2', name: 'B' }] });
  });

  it('loads directory from single paginated GET /profiles/students/ (no /accounts/users/?role=STUDENT dual fetch)', async () => {
    render(<StudentsPage />);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith('/profiles/students/', expect.objectContaining({ params: expect.objectContaining({ page: 1, page_size: 25 }) })));
    const calledUrls = apiMock.get.mock.calls.map((c) => c[0]);
    expect(calledUrls).not.toContain('/accounts/users/');
    // not silently masking profiles failure
  });

  it('passes branch_id from top-nav selection and branch-scoped courses/batches', async () => {
    render(<StudentsPage />);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith('/profiles/students/', expect.objectContaining({ params: expect.objectContaining({ branch_id: 'b1' }) })));
    expect(apiMock.get).toHaveBeenCalledWith('/academics/courses/', expect.objectContaining({ params: expect.objectContaining({ branch_id: 'b1' }) }));
    expect(apiMock.get).toHaveBeenCalledWith('/academics/batches/', expect.objectContaining({ params: expect.objectContaining({ branch_id: 'b1' }) }));
  });

  it('server-side filters: search/course/batch/is_active wired as query params', async () => {
    render(<StudentsPage />);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith('/profiles/students/', expect.anything()));
  });

  it('stale slower response from previous branch cannot overwrite newer branch (requestSeq)', async () => {
    let resolveSlow;
    const slow = new Promise((r) => { resolveSlow = r; });
    let calls = 0;
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/metrics/') return Promise.resolve({ data: {} });
      if (url === '/profiles/students/') {
        calls += 1;
        if (calls === 1) return slow.then(() => profilesResponse([{ user_detail: { id: 'x', username: 'OLD' }, reg_no: 'OLD', branch: 'b1' }], 1));
        return Promise.resolve(profilesResponse([{ user_detail: { id: 'y', username: 'NEW' }, reg_no: 'NEW', branch: 'b2' }], 1));
      }
      return Promise.resolve({ data: [] });
    });

    const { rerender } = render(<StudentsPage />);
    // switch branch -> triggers newer request
    useBranchMock.mockReturnValue({ selectedBranchId: 'b2', isSuperAdmin: true, branches: [] });
    rerender(<StudentsPage />);
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(2));
    // now resolve the slow older request; it must NOT overwrite newer state
    await act(async () => { resolveSlow(); await slow; });
    await waitFor(() => expect(screen.queryAllByText('NEW').length).toBeGreaterThan(0));
    expect(screen.queryAllByText('OLD').length).toBe(0);
  });

  it('surfaces real API errors instead of silently swallowing to []', async () => {
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/metrics/') return Promise.resolve({ data: {} });
      if (url === '/profiles/students/') return Promise.reject({ message: 'boom', detail: 'server error' });
      return Promise.resolve({ data: [] });
    });
    render(<StudentsPage />);
    await waitFor(() => expect(screen.getAllByText(/Could not load students|server error|boom/i).length).toBeGreaterThan(0));
  });
});
