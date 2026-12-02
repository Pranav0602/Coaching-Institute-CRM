import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiGet = vi.fn();
const apiPost = vi.fn();
const useBranchMock = vi.fn();

vi.mock('../services/api', () => ({
  default: { get: (...args) => apiGet(...args), post: (...args) => apiPost(...args) },
  unwrapList: (res) => {
    const value = res?.data ?? res;
    return Array.isArray(value) ? value : Array.isArray(value?.results) ? value.results : [];
  },
  unwrapData: (res) => res?.data ?? res,
}));
vi.mock('../context/BranchContext', () => ({ useBranch: (...args) => useBranchMock(...args) }));
vi.mock('@mui/icons-material', () => ({ Refresh: () => null }));

import { BatchProgressPage } from './BatchProgressPage';

const BRANCH_A = 'branch-alpha';
const BRANCH_B = 'branch-beta';
const batch = (name) => ({
  id: name,
  name,
  status: 'RUNNING',
  teachers: [],
  enrolled_count: 0,
  max_capacity: 20,
});

const responseFor = (url) => {
  if (url.includes('progress-summary')) return { data: [batch('Alpha Batch')] };
  if (url.includes('courses')) return { data: [{ id: 'course-1', title: 'Course One' }] };
  if (url.includes('accounts/users')) return { data: [{ id: 'teacher-1', first_name: 'Ada', last_name: 'Lovelace' }] };
  return { data: [] };
};

describe('BatchProgressPage role scoping and requests', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiGet.mockImplementation((url) => Promise.resolve(responseFor(url)));
    useBranchMock.mockReturnValue({ isSuperAdmin: true, selectedBranchId: BRANCH_A });
  });

  it('mounts for Super Admin and scopes progress, courses, and teachers to the selected branch', async () => {
    render(<BatchProgressPage />);

    expect(await screen.findByText('Alpha Batch')).toBeTruthy();
    expect(apiGet).toHaveBeenCalledWith(`/academics/batches/progress-summary/?branch_id=${BRANCH_A}`);
    expect(apiGet).toHaveBeenCalledWith('/academics/courses/', { params: { branch_id: BRANCH_A } });
    expect(apiGet).toHaveBeenCalledWith(`/accounts/users/?role=TEACHER&branch_id=${BRANCH_A}`);
  });

  it('mounts for Branch Admin and lets the backend scope requests to the signed-in branch', async () => {
    useBranchMock.mockReturnValue({ isSuperAdmin: false, selectedBranchId: '' });
    render(<BatchProgressPage />);

    expect(await screen.findByText('Alpha Batch')).toBeTruthy();
    expect(apiGet).toHaveBeenCalledWith('/academics/batches/progress-summary/');
    expect(apiGet).toHaveBeenCalledWith('/academics/courses/', { params: {} });
    expect(apiGet).toHaveBeenCalledWith('/accounts/users/?role=TEACHER');
  });

  it('ignores an older branch response when a newer branch request finishes first', async () => {
    const pendingSummaries = [];
    apiGet.mockImplementation((url) => {
      if (url.includes('progress-summary')) {
        return new Promise((resolve) => pendingSummaries.push({ url, resolve }));
      }
      return Promise.resolve({ data: [] });
    });

    const { rerender } = render(<BatchProgressPage />);
    await waitFor(() => expect(pendingSummaries).toHaveLength(1));

    useBranchMock.mockReturnValue({ isSuperAdmin: true, selectedBranchId: BRANCH_B });
    rerender(<BatchProgressPage />);
    await waitFor(() => expect(pendingSummaries).toHaveLength(2));

    await act(async () => pendingSummaries[1].resolve({ data: [batch('Beta Batch')] }));
    expect(await screen.findByText('Beta Batch')).toBeTruthy();
    await act(async () => pendingSummaries[0].resolve({ data: [batch('Alpha Batch')] }));

    expect(screen.getByText('Beta Batch')).toBeTruthy();
    expect(screen.queryByText('Alpha Batch')).toBeNull();
    expect(pendingSummaries[0].url).toContain(BRANCH_A);
    expect(pendingSummaries[1].url).toContain(BRANCH_B);
  });

  it('renders deep-dive tabs when nullable fields and report rows are returned', async () => {
    apiGet.mockImplementation((url) => {
      if (url.includes('progress-summary')) return Promise.resolve({ data: [batch('Nullable Batch')] });
      if (url.includes('/progress/')) return Promise.resolve({ data: {
        timeline: null, batch: null, lectures: { topics_taught: ['Topic A'] }, teachers: null,
        students: [null, { student_id: 'student-1', student_name: 'Student One' }], attendance: null,
      } });
      if (url.includes('assignments/batch-report')) return Promise.resolve({ data: { assignments: [null, { id: 'assignment-1', title: 'Assignment One', students: [null] }] } });
      if (url.includes('exams/batch-report')) return Promise.resolve({ data: { exams: [null, { id: 'exam-1', title: 'Exam One', students: [null] }], grade_distribution: null } });
      return Promise.resolve({ data: [] });
    });

    render(<BatchProgressPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Deep-Dive' }));
    expect(await screen.findByText(/Status: —/)).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Student 360' }));
    expect(screen.getByText('Student One')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Assignments' }));
    expect(screen.getByText('Assignment One')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Exams' }));
    expect(screen.getByText('Exam One')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Attendance' }));
    expect(screen.getByText(/Overall —/)).toBeTruthy();
  });

  it('shows the empty state instead of throwing when initial requests reject', async () => {
    apiGet.mockRejectedValue(new Error('API unavailable'));
    render(<BatchProgressPage />);
    expect(await screen.findByText('No batches match the current filters.')).toBeTruthy();
  });
});
