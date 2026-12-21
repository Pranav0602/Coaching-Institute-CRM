import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, IconButton, MenuItem, Paper, Snackbar, Stack, Table, TableBody,
  TableCell, TableHead, TablePagination, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add, DeleteOutline, PersonOff, Refresh } from '@mui/icons-material';
import api from '../services/api';
import { unwrapList } from '../services/api';
import { useAuth, ROLES } from '../context/AuthContext';
import { useBranch } from '../context/BranchContext';
import { TeacherAssignmentsPanel } from '../components/teachers/TeacherAssignmentsPanel';
import { STAFF_ROLES, filterStaffMembers, roleLabel } from '../components/teachers/staffFilters';

const emptyForm = { first_name: '', last_name: '', username: '', email: '', phone: '', role: '', password: '', branch: '' };
const emptyFilters = { search: '', branch: [], role: '', status: '' };
const responseData = (response) => response?.data ?? response;
const errorMessage = (error) => {
  const data = error?.response?.data ?? error ?? {};
  if (typeof data?.message === 'string' && data.message) return data.message;
  const detail = data?.detail || data?.message;
  if (typeof detail === 'string') return detail;
  const firstField = Object.values(data || {})[0];
  return Array.isArray(firstField) ? firstField[0] : 'Unable to complete that request.';
};

export const TeachersPage = () => {
  const { user } = useAuth();
  // SuperAdmin detection: use useBranch().isSuperAdmin (matching activeRole),
  // not user?.role_code.
  const branchCtx = useBranch() || {};
  const { selectedBranchId, branches: ctxBranches } = branchCtx;
  const isSuperAdmin = branchCtx.isSuperAdmin ?? false;
  const canManage = [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN].includes(user?.role_code);

  const [staff, setStaff] = useState([]);
  const [roles, setRoles] = useState([]);
  const [branches, setBranches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [addOpen, setAddOpen] = useState(false);
  const [removing, setRemoving] = useState(null);
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);

  // Staff filters. Branch scope: Super Admin uses the single top-nav selection
  // (no per-page branch filter); other roles keep their own handling.
  const [filters, setFilters] = useState(emptyFilters);

  const selectedBranches = isSuperAdmin
    ? (selectedBranchId ? [selectedBranchId] : [])
    : (Array.isArray(filters.branch) ? filters.branch : (filters.branch ? [filters.branch] : []));
  const branchKey = selectedBranches.join(',');

  const requestSeq = React.useRef(0);
  const loadStaff = useCallback(async () => {
    const seq = ++requestSeq.current;
    // Super admins are always branch-scoped; never fetch/show all branches at once.
    if (isSuperAdmin && !selectedBranchId) {
      setStaff([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const params = {};
      if (selectedBranches.length === 1) params.branch_id = selectedBranches[0];
      else if (selectedBranches.length > 1) params.branch_ids = selectedBranches;
      // Server-side staff-role filtering: no full roster (no STUDENT) download.
      // `search` is applied client-side so typing doesn't trigger a fetch per keystroke.
      if (filters.role) params.role = filters.role;
      else {
        params.staff_only = true;
        params.roles = STAFF_ROLES.join(',');
      }
      if (filters.status === 'ACTIVE') params.is_active = true;
      else if (filters.status === 'INACTIVE') params.is_active = false;
      const [usersResponse, rolesResponse, branchesResponse] = await Promise.all([
        api.get('/accounts/users/', { params }),
        api.get('/accounts/roles/'),
        api.get('/accounts/branches/').catch(() => ({ data: [] })),
      ]);
      if (seq !== requestSeq.current) return; // a newer request superseded this one
      const users = responseData(usersResponse);
      const allRoles = responseData(rolesResponse);
      setStaff((Array.isArray(users) ? users : users.results || []).filter((u) => STAFF_ROLES.includes(u.role_code)));
      setRoles((Array.isArray(allRoles) ? allRoles : allRoles.results || []).filter((role) => STAFF_ROLES.includes(role.code)));
      setBranches(unwrapList(branchesResponse).length ? unwrapList(branchesResponse) : (ctxBranches || []));
    } catch (error) {
      if (seq !== requestSeq.current) return;
      setToast({ open: true, message: errorMessage(error), severity: 'error' });
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [branchKey, filters.role, filters.status, isSuperAdmin, selectedBranchId]);

  useEffect(() => { loadStaff(); }, [loadStaff]);

  const filteredStaff = useMemo(
    () => filterStaffMembers(staff, filters),
    [staff, filters.search, filters.role, filters.status, branchKey], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const teacherCount = useMemo(() => filteredStaff.filter((u) => u.role_code === 'TEACHER').length, [filteredStaff]);
  const pagedStaff = useMemo(() => filteredStaff.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage), [filteredStaff, page, rowsPerPage]);
  useEffect(() => { setPage(0); }, [filters]); // eslint-disable-line react-hooks/exhaustive-deps

  const updateForm = (field) => (event) => setForm((current) => ({ ...current, [field]: event.target.value }));
  const closeAddDialog = () => { if (!saving) { setAddOpen(false); setForm(emptyForm); } };

  // Default the Add Staff dialog's branch to the selected branch (SuperAdmin)
  // or the user's own branch; reset when opening.
  const openAddDialog = () => {
    const defaultBranch = isSuperAdmin ? (selectedBranchId || '') : (user?.branch || '');
    setForm({ ...emptyForm, branch: defaultBranch });
    setAddOpen(true);
  };

  const addStaff = async () => {
    if (!form.first_name || !form.last_name || !form.username || !form.email || !form.role || !form.password) {
      setToast({ open: true, message: 'Complete all required fields before saving.', severity: 'warning' });
      return;
    }
    setSaving(true);
    try {
      const payload = { ...form };
      if (!payload.branch) delete payload.branch;
      responseData(await api.post('/accounts/users/', payload));
      setToast({ open: true, message: 'Staff member added.', severity: 'success' });
      setForm(emptyForm);
      setAddOpen(false);
      await loadStaff();
    } catch (error) {
      setToast({ open: true, message: errorMessage(error), severity: 'error' });
    } finally {
      setSaving(false);
    }
  };

  const deleteStaff = async () => {
    if (!removing) return;
    setSaving(true);
    try {
      await api.delete(`/accounts/users/${removing.id}/`);
      setStaff((current) => current.filter((user) => user.id !== removing.id));
      setToast({ open: true, message: 'Staff member removed.', severity: 'success' });
      setRemoving(null);
    } catch (error) {
      setToast({ open: true, message: errorMessage(error), severity: 'error' });
    } finally {
      setSaving(false);
    }
  };

  const updateFilter = (field, value) => setFilters((current) => ({ ...current, [field]: value }));
  const clearFilters = () => setFilters({ search: '', branch: [], role: '', status: '' });

  // Only a Super Admin may create a Branch Admin account (mirrors the backend
  // rule in UserService.create_user); other managers still see existing
  // branch admins in the directory but cannot mint new admin accounts.
  const creatableRoles = roles.filter((r) => isSuperAdmin || r.code !== ROLES.BRANCH_ADMIN);

  const title = isSuperAdmin ? 'Staff Members' : 'Teachers & Staff';
  const subtitle = `Add and manage staff accounts${isSuperAdmin ? ' across branches' : ' for your branch'}.`;

  return <Box>
    <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
      <Box><Typography variant="h4" sx={{ fontWeight: 800 }}>{title}</Typography><Typography color="text.secondary">{subtitle}</Typography></Box>
      <Stack direction="row" spacing={1}><Button variant="outlined" startIcon={<Refresh />} onClick={loadStaff} disabled={loading}>Refresh</Button><Button variant="contained" startIcon={<Add />} onClick={openAddDialog} disabled={!canManage}>Add staff member</Button></Stack>
    </Box>

    {/* Staff filters */}
    <Paper sx={{ p: 2, mb: 2, borderRadius: 3 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ flexWrap: 'wrap' }}>
        <TextField fullWidth size="small" label="Search name, email, phone, role or branch" value={filters.search} onChange={(e) => updateFilter('search', e.target.value)} sx={{ minWidth: 220 }} />
        {/* Super Admins use the single top-nav branch selection; no per-page branch filter. */}
        {!isSuperAdmin && (
        <TextField
          select
          size="small"
          label="Branch"
          value={selectedBranches}
          SelectProps={{
            renderValue: (selected) => {
              const sel = Array.isArray(selected) ? selected : [selected];
              if (!sel.length) return 'All branches';
              return sel.map((id) => branches.find((b) => b.id === id)?.name || id).join(', ');
            },
          }}
          onChange={(e) => {
            const value = e.target.value;
            const list = typeof value === 'string' ? value.split(',') : value;
            updateFilter('branch', list.slice(0, 1));
          }}
          sx={{ minWidth: 200 }}
        >
          {branches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
        </TextField>
        )}
        <TextField select size="small" label="Staff role" value={filters.role} onChange={(e) => updateFilter('role', e.target.value)} sx={{ minWidth: 180 }}>
          <MenuItem value="">All roles</MenuItem>
          {(roles.length ? roles.map((r) => r.code) : STAFF_ROLES).map((code) => <MenuItem key={code} value={code}>{roleLabel(code)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Status" value={filters.status} onChange={(e) => updateFilter('status', e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="">All</MenuItem>
          <MenuItem value="ACTIVE">Active</MenuItem>
          <MenuItem value="INACTIVE">Inactive</MenuItem>
        </TextField>
        <Button onClick={clearFilters}>Clear filters</Button>
      </Stack>
    </Paper>

    <Paper sx={{ overflow: 'hidden' }}>
      {loading ? <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box> : filteredStaff.length === 0 ?
        <Box sx={{ textAlign: 'center', py: 7 }}><PersonOff sx={{ fontSize: 44, color: 'text.disabled' }} /><Typography variant="h6" sx={{ mt: 1 }}>No staff members found</Typography><Typography color="text.secondary">Adjust filters or use “Add staff member”.</Typography></Box> :
        <Table><TableHead><TableRow><TableCell sx={{ fontWeight: 700 }}>Name</TableCell><TableCell sx={{ fontWeight: 700 }}>Role</TableCell><TableCell sx={{ fontWeight: 700 }}>Branch</TableCell><TableCell sx={{ fontWeight: 700 }}>Email</TableCell><TableCell sx={{ fontWeight: 700 }}>Phone</TableCell><TableCell sx={{ fontWeight: 700 }}>Status</TableCell><TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell></TableRow></TableHead><TableBody>
          {pagedStaff.map((user) => <TableRow hover key={user.id}><TableCell>{`${user.first_name} ${user.last_name}`.trim() || user.username}</TableCell><TableCell>{user.role_name || roleLabel(user.role_code)}</TableCell><TableCell>{user.branch_name || '—'}</TableCell><TableCell>{user.email}</TableCell><TableCell>{user.phone || '—'}</TableCell><TableCell><Chip size="small" label={user.is_active === false ? 'Inactive' : 'Active'} color={user.is_active === false ? 'default' : 'success'} /></TableCell><TableCell align="right">{canManage && <Tooltip title="Delete staff member"><IconButton color="error" onClick={() => setRemoving(user)} aria-label={`Delete ${user.username}`}><DeleteOutline /></IconButton></Tooltip>}</TableCell></TableRow>)}
        </TableBody></Table>}
      {!loading && filteredStaff.length > 0 && (
        <TablePagination
          component="div"
          count={filteredStaff.length}
          page={page}
          onPageChange={(_, p) => setPage(p)}
          rowsPerPage={rowsPerPage}
          onRowsPerPageChange={(e) => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
          rowsPerPageOptions={[10, 25, 50, 100]}
        />
      )}
    </Paper>
    <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>{teacherCount} teacher{teacherCount === 1 ? '' : 's'} · {filteredStaff.length - teacherCount} support staff{filteredStaff.length !== staff.length ? ` · ${filteredStaff.length} of ${staff.length} shown` : ''}</Typography>

    {/* Teacher assignment flow */}
    {canManage && <Box sx={{ mt: 3 }}><TeacherAssignmentsPanel /></Box>}

    <Dialog open={addOpen} onClose={closeAddDialog} maxWidth="sm" fullWidth><DialogTitle sx={{ fontWeight: 700 }}>Add staff member</DialogTitle><DialogContent><Stack spacing={2} sx={{ mt: 1 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}><TextField required fullWidth label="First name" value={form.first_name} onChange={updateForm('first_name')} /><TextField required fullWidth label="Last name" value={form.last_name} onChange={updateForm('last_name')} /></Stack>
      <TextField required fullWidth label="Username" value={form.username} onChange={updateForm('username')} helperText="Used by this staff member to sign in." />
      <TextField required fullWidth type="email" label="Email" value={form.email} onChange={updateForm('email')} />
      <TextField fullWidth label="Phone" value={form.phone} onChange={updateForm('phone')} />
      <TextField required select fullWidth label="Role" value={form.role} onChange={updateForm('role')}>{creatableRoles.map((role) => <MenuItem key={role.id} value={role.id}>{role.name}</MenuItem>)}</TextField>
      {isSuperAdmin && <TextField select fullWidth label="Branch" value={form.branch} onChange={updateForm('branch')}><MenuItem value="">No branch</MenuItem>{branches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}</TextField>}
      <TextField required fullWidth type="password" label="Temporary password" value={form.password} onChange={updateForm('password')} helperText="At least 8 characters." />
    </Stack></DialogContent><DialogActions><Button onClick={closeAddDialog} disabled={saving}>Cancel</Button><Button variant="contained" onClick={addStaff} disabled={saving}>{saving ? 'Adding…' : 'Add staff'}</Button></DialogActions></Dialog>

    <Dialog open={Boolean(removing)} onClose={() => !saving && setRemoving(null)} maxWidth="xs" fullWidth><DialogTitle>Delete staff member?</DialogTitle><DialogContent><Typography>This will deactivate and remove {removing?.first_name || removing?.username} from this staff directory. Their historical records are retained.</Typography></DialogContent><DialogActions><Button onClick={() => setRemoving(null)} disabled={saving}>Cancel</Button><Button color="error" variant="contained" onClick={deleteStaff} disabled={saving}>{saving ? 'Deleting…' : 'Delete'}</Button></DialogActions></Dialog>
    <Snackbar open={toast.open} autoHideDuration={4500} onClose={() => setToast((current) => ({ ...current, open: false }))}><Alert severity={toast.severity} onClose={() => setToast((current) => ({ ...current, open: false }))}>{toast.message}</Alert></Snackbar>
  </Box>;
};
