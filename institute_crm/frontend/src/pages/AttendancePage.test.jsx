import React from 'react';
import { render, screen } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({ apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })) } }));
vi.mock('../services/api', () => ({ default: apiMock, unwrapList: (res) => { const d = res?.data ?? res; if (Array.isArray(d)) return d; if (Array.isArray(d?.data)) return d.data; if (Array.isArray(d?.results)) return d.results; return []; } }));
vi.mock('../context/AuthContext', () => ({ ROLES: { STUDENT: 'STUDENT' }, useAuth: () => ({ user: { id: 'u1', role_code: 'STUDENT', first_name: 'Asha', last_name: 'Kumar' } }) }));

import { AttendancePage } from './AttendancePage';

describe('AttendancePage real attendance data', () => {
  beforeEach(() => { apiMock.get.mockReset(); });

  it('renders actual attendance rows and summary instead of hardcoded dummy students', async () => {
    apiMock.get.mockImplementation((url) => {
      if (url === '/academics/attendances/') return Promise.resolve({ success: true, data: [{ id: 'a1', student: 'u1', student_name: 'Asha Kumar', subject_title: 'Drafting', lecture_date: '2026-12-01', status: 'PRESENT' }] });
      if (url === '/academics/attendances/summary/') return Promise.resolve({ success: true, data: { percentage: 75, total_sessions: 4, present: 3 } });
      if (url === '/profiles/students/') return Promise.resolve({ success: true, data: [{ user: 'u1', reg_no: 'ENR-REAL-1' }] });
      return Promise.resolve({ success: true, data: [] });
    });
    render(<AttendancePage />);
    expect(await screen.findByText('Asha Kumar')).toBeTruthy();
    expect(screen.getByText('ENR-REAL-1')).toBeTruthy();
    expect(screen.getByText('Drafting')).toBeTruthy();
    expect(screen.getByText('PRESENT')).toBeTruthy();
    expect(screen.getByText(/Attendance percentage: 75.0%/i)).toBeTruthy();
    expect(screen.queryByText('Rohan Mehta')).toBeNull();
    expect(screen.queryByText('ENR/2026/001')).toBeNull();
    expect(screen.queryByText('Aarav Sharma')).toBeNull();
    expect(screen.queryByText('Ishita Kapoor')).toBeNull();
  });

  it('renders honest empty state', async () => {
    apiMock.get.mockResolvedValue({ success: true, data: [] });
    render(<AttendancePage />);
    expect(await screen.findByText(/No attendance records recorded yet/i)).toBeTruthy();
  });
});
