import { describe, it, expect } from 'vitest';
import { STAFF_ROLES, filterStaffMembers, roleLabel } from './staffFilters';

const staff = [
  { id: '1', first_name: 'Ada', last_name: 'Teacher', username: 'ada', email: 'ada@x.com', phone: '111', role_code: 'TEACHER', role_name: 'Teacher', branch: 'b1', branch_name: 'Branch A', is_active: true },
  { id: '2', first_name: 'Ben', last_name: 'Counsel', username: 'ben', email: 'ben@y.com', phone: '222', role_code: 'ADMISSION_COUNSELOR', role_name: 'Admission Counselor', branch: 'b2', branch_name: 'Branch B', is_active: false },
  { id: '3', first_name: 'Cara', last_name: 'Account', username: 'cara', email: 'cara@z.com', role_code: 'ACCOUNTANT', role_name: 'Accountant', branch: 'b1', branch_name: 'Branch A', is_active: true },
  { id: '4', first_name: 'Dan', last_name: 'Reception', username: 'dan', email: 'dan@z.com', role_code: 'RECEPTIONIST', role_name: 'Receptionist', branch: 'b2', branch_name: 'Branch B', is_active: true },
  // not staff: must never appear
  { id: '5', first_name: 'Eve', last_name: 'Student', username: 'eve', email: 'eve@z.com', role_code: 'STUDENT', branch: 'b1', is_active: true },
  // branch admins are staff-directory members: a Super Admin manages them here
  { id: '6', first_name: 'Fred', last_name: 'Admin', username: 'fred', email: 'fred@z.com', role_code: 'BRANCH_ADMIN', branch: 'b1', is_active: true },
];

describe('STAFF_ROLES', () => {
  it('is exactly the established staff scope', () => {
    expect(STAFF_ROLES).toEqual(['TEACHER', 'ADMISSION_COUNSELOR', 'ACCOUNTANT', 'RECEPTIONIST', 'HR', 'BRANCH_ADMIN']);
  });
});

describe('filterStaffMembers', () => {
  it('keeps only staff roles', () => {
    const names = filterStaffMembers(staff, {}).map((u) => u.username);
    expect(names).not.toContain('eve'); // student
    expect(names).toContain('fred'); // branch admin is in the staff directory
    expect(names.sort()).toEqual(['ada', 'ben', 'cara', 'dan', 'fred']);
  });

  it('searches name, username, email, phone, role and branch', () => {
    expect(filterStaffMembers(staff, { search: 'ada' }).map((u) => u.username)).toEqual(['ada']);
    expect(filterStaffMembers(staff, { search: 'branch b' }).map((u) => u.username).sort()).toEqual(['ben', 'dan']);
    expect(filterStaffMembers(staff, { search: 'accountant' }).map((u) => u.username)).toEqual(['cara']);
    expect(filterStaffMembers(staff, { search: '222' }).map((u) => u.username)).toEqual(['ben']);
  });

  it('filters by staff role', () => {
    expect(filterStaffMembers(staff, { role: 'TEACHER' }).map((u) => u.username)).toEqual(['ada']);
    expect(filterStaffMembers(staff, { role: 'RECEPTIONIST' }).map((u) => u.username)).toEqual(['dan']);
    expect(filterStaffMembers(staff, { role: 'BRANCH_ADMIN' }).map((u) => u.username)).toEqual(['fred']);
  });

  it('filters by active/inactive status', () => {
    expect(filterStaffMembers(staff, { status: 'ACTIVE' }).map((u) => u.username).sort()).toEqual(['ada', 'cara', 'dan', 'fred']);
    expect(filterStaffMembers(staff, { status: 'INACTIVE' }).map((u) => u.username)).toEqual(['ben']);
  });

  it('filters by one or multiple branches', () => {
    expect(filterStaffMembers(staff, { branch: ['b1'] }).map((u) => u.username).sort()).toEqual(['ada', 'cara', 'fred']);
    expect(filterStaffMembers(staff, { branch: ['b1', 'b2'] }).map((u) => u.username).sort()).toEqual(['ada', 'ben', 'cara', 'dan', 'fred']);
  });

  it('composes search + branch + role + status', () => {
    const result = filterStaffMembers(staff, { search: 'a', branch: ['b1'], role: 'TEACHER', status: 'ACTIVE' });
    expect(result.map((u) => u.username)).toEqual(['ada']);
  });

  it('returns empty when nothing matches', () => {
    expect(filterStaffMembers(staff, { role: 'TEACHER', status: 'INACTIVE' })).toEqual([]);
  });
});

describe('roleLabel', () => {
  it('humanises role codes', () => {
    expect(roleLabel('ADMISSION_COUNSELOR')).toBe('Admission Counselor');
    expect(roleLabel('TEACHER')).toBe('Teacher');
  });
});
