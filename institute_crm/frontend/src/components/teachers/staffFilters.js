// Pure staff-list filtering, shared by the page and tests.
// Staff directory scope. BRANCH_ADMIN is included so a Super Admin can see and
// create branch administrators here (the backend allows only Super Admins to
// create admin-role accounts; TeachersPage hides that option for other actors).
// SUPER_ADMIN stays out: it is branchless and never part of a branch roster.
export const STAFF_ROLES = ['TEACHER', 'ADMISSION_COUNSELOR', 'ACCOUNTANT', 'RECEPTIONIST', 'HR', 'BRANCH_ADMIN'];

const toArray = (value) => (Array.isArray(value) ? value : value ? [value] : []);

export const roleLabel = (role) =>
  String(role || '')
    .replaceAll('_', ' ')
    .toLowerCase()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());

/**
 * Narrow the staff roster. Only ever removes rows from an already
 * visibility-scoped list; staff scope (STAFF_ROLES) is always enforced.
 */
export const filterStaffMembers = (staff, filters = {}) => {
  const term = (filters.search || '').trim().toLowerCase();
  const branchSel = toArray(filters.branch);
  const role = filters.role || '';
  const status = filters.status || '';
  return (staff || []).filter((u) => {
    if (!STAFF_ROLES.includes(u.role_code)) return false;
    if (role && u.role_code !== role) return false;
    if (status === 'ACTIVE' && u.is_active === false) return false;
    if (status === 'INACTIVE' && u.is_active !== false) return false;
    if (branchSel.length && !branchSel.includes(u.branch)) return false;
    if (term) {
      const haystack = [u.first_name, u.last_name, u.username, u.email, u.phone, u.role_name, u.branch_name, roleLabel(u.role_code)]
        .filter(Boolean).join(' ').toLowerCase();
      if (!haystack.includes(term)) return false;
    }
    return true;
  });
};
