import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
}));

vi.mock('../services/api', () => ({ default: apiMock }));
vi.mock('../context/AuthContext', () => ({
  ROLES: { STUDENT: 'STUDENT', SUPER_ADMIN: 'SUPER_ADMIN', BRANCH_ADMIN: 'BRANCH_ADMIN', RECEPTIONIST: 'RECEPTIONIST', ADMISSION_COUNSELOR: 'ADMISSION_COUNSELOR', TEACHER: 'TEACHER', PARENT: 'PARENT', HR: 'HR', ACCOUNTANT: 'ACCOUNTANT' },
  useAuth: () => ({ user, setUser: vi.fn() }),
}));

let user;

import { ProfilePage } from './ProfilePage';

const studentProfile = {
  id: 'ENR-1',
  reg_no: 'ENR-1',
  user: 'student1',
  user_detail: { id: 'student1' },
  admission_status: 'ACTIVE',
  branch_name: 'Shivaji Nagar Campus',
  branch_code: 'SNGR',
  college_name: 'Graphix College',
  academic_branch: 'Mechanical',
  dob: '2000-01-02',
  gender: 'FEMALE',
  blood_group: 'O+',
  address: '1 Student Road',
  emergency_contact: '9990001111',
  secondary_phone: '8880001111',
  course_title: 'Certified CAD',
  course_code: 'CAD101',
  ongoing_batch: { id: 'batch1', name: 'Morning Batch', code: 'M-1' },
  completed_batches: [{ id: 'batch0', name: 'Fundamentals', code: 'F-1' }],
  pending_batches: [{ id: 'batch2', name: 'Advanced', code: 'A-1' }],
  softwares: ['AutoCAD', 'SolidWorks'],
  guardian_name: 'Parent Name',
  guardian_phone: '7770001111',
  guardian_relationship: 'FATHER',
  guardian: { name: 'Parent Name', phone: '7770001111', relationship: 'FATHER' },
  agreed_fee: '12000.00',
  total_paid: '5000.00',
  pending_balance: '7000.00',
  next_due_date: '2026-12-20',
  fee_status: 'PARTIALLY_PAID',
  fee_summary: { agreed_fee: '12000.00', total_paid: '5000.00', pending_balance: '7000.00', next_due_date: '2026-12-20', fee_status: 'PARTIALLY_PAID' },
};

describe('ProfilePage authenticated per-student details', () => {
  beforeEach(() => {
    user = {
      id: 'student1', username: 'asha@reg', first_name: 'Asha', last_name: 'Kumar', email: 'asha@x.com',
      phone: '9999999999', role_code: 'STUDENT', role_name: 'Student', branch_name: 'Shivaji Nagar Campus', must_change_password: false,
    };
    apiMock.get.mockReset(); apiMock.patch.mockReset(); apiMock.post.mockReset(); apiMock.delete.mockReset();
    apiMock.get.mockImplementation((url) => {
      if (url === '/profiles/students/') return Promise.resolve({ success: true, data: { results: [studentProfile], count: 1 } });
      return Promise.resolve({ success: true, data: [] });
    });
  });

  it('renders the logged-in student real profile, academic, batch, guardian, fee, and account data without hardcoded fallbacks', async () => {
    render(<ProfilePage />);
    expect(await screen.findByText('ENR-1')).toBeTruthy();
    for (const text of [
      'Shivaji Nagar Campus', 'Graphix College', 'Mechanical', 'Certified CAD · CAD101', 'CAD101',
      'Morning Batch (M-1)', 'Fundamentals (F-1)', 'Advanced (A-1)', 'AutoCAD, SolidWorks',
      'Parent Name', '7770001111', 'FATHER', '1 Student Road', 'PARTIALLY_PAID',
    ]) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    expect(screen.getByText('₹12,000')).toBeTruthy();
    expect(screen.getByText('₹5,000')).toBeTruthy();
    expect(screen.getByText('₹7,000')).toBeTruthy();
    expect(screen.queryByText('Super Admin')).toBeNull();
    expect(screen.queryByText('Main Campus')).toBeNull();
    expect(screen.queryByText('127.0.0.1')).toBeNull();
    expect(screen.getByText(/asha@x.com/i)).toBeTruthy();
    expect(screen.getByText(/@\s*asha@reg/i)).toBeTruthy();
  });

  it('password tab renders all exact backend reasons for new_password, old_password, and confirm_password', async () => {
    render(<ProfilePage />);
    fireEvent.click(screen.getByRole('tab', { name: /Change Password/i }));
    apiMock.post.mockRejectedValueOnce({
      code: 'password_too_weak',
      message: 'That password does not meet the security requirements.',
      errors: {
        old_password: ['Your current password is incorrect.'],
        new_password: [
          'This password is too short. It must contain at least 8 characters.',
          'This password is too common.',
          'This password is entirely numeric.',
          'The password is too similar to your name.',
        ],
        confirm_password: ['The two passwords do not match.'],
      },
    });

    const oldPassword = screen.getByLabelText(/Current Password/i);
    const newPassword = screen.getByLabelText(/^New Password/i);
    const confirmPassword = screen.getByLabelText(/Confirm New Password/i);
    fireEvent.change(oldPassword, { target: { value: 'wrong' } });
    fireEvent.change(newPassword, { target: { value: '123' } });
    fireEvent.change(confirmPassword, { target: { value: '123' } });
    fireEvent.click(screen.getByRole('button', { name: /Update Password/i }));

    expect((await screen.findAllByText(/This password is too short. It must contain at least 8 characters./i)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/This password is too common./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/This password is entirely numeric./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/The password is too similar to your name./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Your current password is incorrect./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/The two passwords do not match./i).length).toBeGreaterThan(0);
    expect(oldPassword.getAttribute('aria-invalid')).toBe('true');
    expect(newPassword.getAttribute('aria-invalid')).toBe('true');
    expect(confirmPassword.getAttribute('aria-invalid')).toBe('true');
  });
});
