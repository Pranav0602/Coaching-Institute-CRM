import React from 'react';
import { render, screen } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock, placementMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })) },
  placementMock: { mySummary: vi.fn(() => Promise.resolve(null)) },
}));

vi.mock('../../services/api', () => ({ default: apiMock }));
vi.mock('../../services/placements', () => ({ default: placementMock }));
vi.mock('react-router-dom', () => ({ useNavigate: () => vi.fn() }));

let user;
vi.mock('../../context/AuthContext', () => ({ useAuth: () => ({ user }) }));

import { StudentDashboard } from './StudentDashboard';

const todayKey = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY'][new Date().getDay()];

const serverProfile = (id, name, regNo, course, batch) => ({
  id: regNo,
  reg_no: regNo,
  user: id,
  user_detail: { id, first_name: name.split(' ')[0], last_name: name.split(' ')[1] || '' },
  student_name: name,
  branch_name: 'Campus A',
  course_title: course,
  course_code: 'C-1',
  batch_name: batch,
  batch_code: 'B-1',
  batch: 'batch1',
  ongoing_batch: { id: 'batch1', name: batch, code: 'B-1' },
  agreed_fee: '10000.00',
  total_paid: '2500.00',
  pending_balance: '7500.00',
  fee_summary: { agreed_fee: '10000.00', total_paid: '2500.00', pending_balance: '7500.00' },
});

function mockApi(profile, { attendance, timetable = [], assignments = [], submissions = [], exams = [], results = [] } = {}) {
  apiMock.get.mockImplementation((url) => {
    if (url === '/profiles/students/') return Promise.resolve({ success: true, data: { results: profile ? [profile] : [], count: profile ? 1 : 0 } });
    if (url === '/academics/attendances/summary/') return Promise.resolve({ success: true, data: attendance ?? { percentage: 73.25, total_sessions: 40, present: 29 } });
    if (url === '/academics/timetables/') return Promise.resolve({ success: true, data: timetable });
    if (url === '/assignments/assignments/') return Promise.resolve({ success: true, data: assignments });
    if (url === '/assignments/submissions/') return Promise.resolve({ success: true, data: submissions });
    if (url === '/exams/exams/') return Promise.resolve({ success: true, data: exams });
    if (url === '/exams/results/') return Promise.resolve({ success: true, data: results });
    return Promise.resolve({ success: true, data: [] });
  });
}

describe('StudentDashboard per-student live data', () => {
  beforeEach(() => { apiMock.get.mockReset(); placementMock.mySummary.mockReset(); placementMock.mySummary.mockResolvedValue(null); });

  it('renders first student real name, reg no, course, batch, attendance, dues, timetable, assignments, exams, placement', async () => {
    user = { id: 'student1', first_name: 'Asha', last_name: 'Kumar', username: 'asha@reg' };
    mockApi(serverProfile('student1', 'Asha Kumar', 'ENR-A-1', 'CAD Basics', 'Morning Batch'), {
      timetable: [{ id: 't1', day_of_week: todayKey, start_time: '09:00', end_time: '10:30', subject_title: 'Drafting', teacher_name: 'Teacher A', room_number: 'Room A' }],
      assignments: [{ id: 'a1', title: 'Assignment A', due_date: '2026-12-12T10:00:00Z', total_marks: 50 }],
      submissions: [{ id: 's1', assignment: 'a1', student: 'student1', marks_obtained: 45 }],
      exams: [{ id: 'e1', title: 'Midterm A', total_marks: 100 }],
      results: [{ id: 'r1', exam: 'e1', student: 'student1', marks_obtained: 81, grade: 'A', created_at: '2026-12-01T00:00:00Z' }],
    });
    placementMock.mySummary.mockResolvedValue({ placement_status: 'INTERVIEWING', eligible_offers_count: 2, interested_offers_count: 1, applied_offers_count: 3 });
    render(<StudentDashboard />);

    expect(await screen.findByText(/Asha Kumar.*ENR-A-1/i)).toBeTruthy();
    expect(screen.getAllByText(/ENR-A-1/i).length).toBeGreaterThan(0);
    expect(screen.getByText('CAD Basics')).toBeTruthy();
    expect(screen.getAllByText(/Morning Batch.*B-1/i).length).toBeGreaterThan(0);
    expect(screen.getByText('73.3%')).toBeTruthy();
    expect(screen.getByText('₹7,500')).toBeTruthy();
    expect(screen.getByText('Drafting')).toBeTruthy();
    expect(screen.getByText('Teacher A')).toBeTruthy();
    expect(screen.getByText('Room A')).toBeTruthy();
    expect(screen.getByText('Assignment A')).toBeTruthy();
    expect(screen.getByText(/Submitted · 45/i)).toBeTruthy();
    expect(screen.getByText('81 / 100')).toBeTruthy();
    expect(screen.getByText(/Midterm A.*A/i)).toBeTruthy();
    expect(screen.getByText(/INTERVIEWING.*2 eligible.*1 interested.*3 applied/i)).toBeTruthy();
    for (const forbidden of ['Rohan Mehta', 'ENR-DEL-2026-001', '94.0%', '₹40,000', 'Fullstack Web Dev', 'BATCH-DEL-A1', '88.5 / 100']) {
      expect(screen.queryByText(forbidden)).toBeNull();
    }
  });

  it('renders different real data per student and truthful zero/empty states', async () => {
    user = { id: 'student2', first_name: 'Ravi', last_name: 'Shah' };
    mockApi(serverProfile('student2', 'Ravi Shah', 'ENR-B-2', 'SolidWorks', 'Evening Batch'), {
      attendance: { percentage: 0, total_sessions: 0, present: 0 },
    });
    render(<StudentDashboard />);

    expect(await screen.findByText(/Ravi Shah.*ENR-B-2/i)).toBeTruthy();
    expect(screen.getByText('SolidWorks')).toBeTruthy();
    expect(screen.queryByText('Asha Kumar')).toBeNull();
    expect(screen.queryByText('ENR-A-1')).toBeNull();
    expect(screen.getByText('0.0%')).toBeTruthy();
    expect(screen.getByText('₹7,500')).toBeTruthy();
    expect(screen.getByText('No classes scheduled for today.')).toBeTruthy();
    expect(screen.getByText('No assignments yet.')).toBeTruthy();
    expect(screen.getByText('No exam scores recorded yet')).toBeTruthy();
  });

  it('renders real zero pending dues rather than a placeholder', async () => {
    user = { id: 'student3', first_name: 'Mina', last_name: 'Patel' };
    const profile = serverProfile('student3', 'Mina Patel', 'ENR-C-3', 'Course C', 'Batch C');
    profile.pending_balance = '0.00'; profile.total_paid = '10000.00'; profile.fee_summary = { pending_balance: '0.00', total_paid: '10000.00', agreed_fee: '10000.00' };
    mockApi(profile, { attendance: { percentage: 0, total_sessions: 0, present: 0 } });
    render(<StudentDashboard />);
    expect(await screen.findByText(/Mina Patel.*ENR-C-3/i)).toBeTruthy();
    expect(screen.getByText('₹0')).toBeTruthy();
    expect(screen.getByText('No pending dues')).toBeTruthy();
  });
});
