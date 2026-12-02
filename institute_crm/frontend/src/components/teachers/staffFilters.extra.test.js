import { describe, it, expect } from 'vitest';
import { filterStaffMembers, STAFF_ROLES } from './staffFilters';

describe('staffFilters', () => {
  it('staff scope never includes student/parent accounts', () => {
    const staff = [
      { id: '1', role_code: 'TEACHER', username: 't', is_active: true },
      { id: '2', role_code: 'STUDENT', username: 's', is_active: true },
      { id: '3', role_code: 'PARENT', username: 'p', is_active: true },
      { id: '4', role_code: 'RECEPTIONIST', username: 'r', is_active: true },
    ];
    const out = filterStaffMembers(staff, {});
    expect(out.map((u) => u.role_code)).toEqual(['TEACHER', 'RECEPTIONIST']);
    expect(STAFF_ROLES).toContain('TEACHER');
  });
});
