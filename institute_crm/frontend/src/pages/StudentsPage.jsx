import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Avatar, Box, Button, Card, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogTitle, Grid, IconButton, MenuItem,
  Paper, Snackbar, Alert, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TablePagination, TableRow, TableSortLabel, TextField, Tooltip, Typography,
} from '@mui/material';
import Visibility from '@mui/icons-material/Visibility';
import Refresh from '@mui/icons-material/Refresh';
import PersonAdd from '@mui/icons-material/PersonAdd';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import Block from '@mui/icons-material/Block';
import { useSearchParams } from 'react-router-dom';
import { PageHeader, MetricCards } from './PageLayout';
import { AddStudentModal } from '../components/students/AddStudentModal';
import { StudentProfileDialog } from '../components/students/StudentProfileDialog';
import api, { unwrapList } from '../services/api';
import { useAuth, ROLES } from '../context/AuthContext';
import { useBranch } from '../context/BranchContext';

const formatDate = (value) => {
  if (!value) return '—';
  try { return new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' }); } catch { return value; }
};

const extractError = (err, fallback) => {
  const data = err?.response?.data ?? err ?? {};
  if (typeof data?.message === 'string' && data.message) return data.message;
  if (typeof data?.detail === 'string' && data.detail) return data.detail;
  const errors = data?.errors;
  if (errors) {
    const first = Array.isArray(errors) ? errors[0] : Object.values(errors)[0];
    if (typeof first === 'string') return first;
    if (Array.isArray(first) && first.length) return first[0];
  }
  return err?.message || fallback;
};

const rowProfileKey = (row) => row?.profile_id || row?.profile?.reg_no || row?.reg_no || row?.id;

const sameStudentRow = (a, b) => {
  const aKeys = [a?.profile_id, a?.profile?.reg_no, a?.reg_no, a?.id, a?.profile?.id].filter(Boolean).map(String);
  const bKeys = [b?.profile_id, b?.profile?.reg_no, b?.reg_no, b?.id, b?.profile?.id].filter(Boolean).map(String);
  if (aKeys.some((key) => bKeys.includes(key))) return true;
  return Boolean(a?.user?.id && b?.user?.id && String(a.user.id) === String(b.user.id));
};

// map a /profiles/students/ row (already includes user_detail + branch) to table row
const mapProfileRow = (profile) => {
  if (!profile || typeof profile !== 'object' || Array.isArray(profile)) return null;
  const user = profile.user_detail || {};
  const branchId = profile.branch || user.branch || '';
  return {
    id: profile.user || user.id,
    user,
    profile,
    full_name: profile.student_name || user.full_name || `${user.first_name || ''} ${user.last_name || ''}`.trim() || user.username,
    reg_no: profile.reg_no || '—',
    course_id: profile.course || profile.ongoing_batch?.course_id || '',
    course_title: profile.course_title || '—',
    batch_id: profile.batch || '',
    batch_name: profile.batch_name || 'Not assigned',
    branch_id: branchId,
    branch_name: profile.branch_name || '—',
    contact: [user.phone, user.email].filter(Boolean).join(' · '),
    mobile: user.phone || profile.phone || '',
    secondary_phone: profile.secondary_phone || '',
    softwares: Array.isArray(profile.softwares) ? profile.softwares : [],
    admission_date: user.date_joined || profile.created_at,
    status: user.is_active === false ? 'INACTIVE' : 'ACTIVE',
    admission_status: profile.admission_status || 'PENDING',
    cancellation_reason: profile.cancellation_reason || '',
    is_enrolled: Boolean(profile.is_enrolled),
    deletion_eligible: Boolean(profile.deletion_eligible),
    profile_id: profile.id || profile.reg_no || '',
  };
};

export const StudentsPage = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const isReceptionDesk = [ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR].includes(user?.role_code);
  const canManageAdmissions = [ROLES.RECEPTIONIST, ROLES.BRANCH_ADMIN, ROLES.SUPER_ADMIN].includes(user?.role_code);
  // Receptionist (receptionist student directory) may cancel admissions only.
  const canCancelAdmissions = user?.role_code === ROLES.RECEPTIONIST;
  // Super admin + branch admin may delete ANY student from the directory.
  const canDeleteStudents = user?.is_superuser || [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN].includes(user?.role_code);

  // Branch scope: Super Admin uses the single top-nav selection; role detection
  // uses useBranch().isSuperAdmin (matching activeRole).
  const branchCtx = useBranch() || {};
  const { selectedBranchId, branches: ctxBranches } = branchCtx;
  const isSuperAdmin = branchCtx.isSuperAdmin ?? false;

  const [rows, setRows] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [metrics, setMetrics] = useState([
    { label: 'Active Students', value: 0 },
    { label: 'Recently Enrolled', value: 0, note: 'Last 30 days', color: 'success.main' },
    { label: 'Cancelled Admissions', value: 0 },
  ]);
  const [courses, setCourses] = useState([]);
  const [batches, setBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState('');

  const [showAdd, setShowAdd] = useState(false);
  const [selectedRow, setSelectedRow] = useState(null);
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });

  const [filters, setFilters] = useState({ search: '', branch: [], course: '', batch: '', status: '', admission_status: '' });
  const [searchInput, setSearchInput] = useState('');
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);

  // Admission cancellation + removal dialogs.
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelReason, setCancelReason] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteReason, setDeleteReason] = useState('');
  const [actionBusy, setActionBusy] = useState(false);

  // Monotonic request id: a slower response for a previously selected branch
  // can never overwrite the currently selected branch (no stale-branch leakage).
  const requestSeq = useRef(0);

  // reuse branches from BranchContext for SuperAdmin; fetch for other roles
  const [fetchedBranches, setFetchedBranches] = useState([]);
  const branches = isSuperAdmin && ctxBranches?.length ? ctxBranches : fetchedBranches;

  const selectedBranches = isSuperAdmin
    ? (selectedBranchId ? [selectedBranchId] : [])
    : (Array.isArray(filters.branch) ? filters.branch : (filters.branch ? [filters.branch] : []));
  const selectedBranchesKey = selectedBranches.join(',');

  const branchParams = useMemo(() => {
    if (selectedBranches.length === 1) return { branch_id: selectedBranches[0] };
    if (selectedBranches.length > 1) return { branch_ids: selectedBranches };
    return {};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBranchesKey]);

  // reset course/batch filter selections when the selected branch changes
  useEffect(() => {
    setFilters((prev) => ({ ...prev, course: '', batch: '' }));
    setPage(0);
  }, [selectedBranchId]);

  // debounced server-side search
  useEffect(() => {
    const id = setTimeout(() => setFilters((prev) => ({ ...prev, search: searchInput })), 300);
    return () => clearTimeout(id);
  }, [searchInput]);

  // ---- fetch branches (non-super-admin only; SuperAdmin reuses BranchContext)
  useEffect(() => {
    if (isSuperAdmin) return;
    let cancelled = false;
    api.get('/accounts/branches/').then((res) => { if (!cancelled) setFetchedBranches(unwrapList(res)); }).catch(() => { if (!cancelled) setFetchedBranches([]); });
    return () => { cancelled = true; };
  }, [isSuperAdmin]);

  // ---- fetch filter dropdown data with branch scoping (separate, not racing roster)
  useEffect(() => {
    if (isSuperAdmin && !selectedBranchId) { setCourses([]); setBatches([]); return; }
    let cancelled = false;
    Promise.all([
      api.get('/academics/courses/', { params: branchParams }).catch(() => ({ data: [] })),
      api.get('/academics/batches/', { params: branchParams }).catch(() => ({ data: [] })),
    ]).then(([courseRes, batchRes]) => {
      if (cancelled) return;
      setCourses(unwrapList(courseRes));
      setBatches(unwrapList(batchRes));
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBranchesKey, isSuperAdmin, selectedBranchId]);

  // ---- single paginated endpoint, server-side filtering, requestSeq guard
  const fetchData = useCallback(async () => {
    if (isSuperAdmin && !selectedBranchId) {
      requestSeq.current += 1;
      setRows([]); setTotalCount(0); setLoading(false);
      return [];
    }
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    setErrorDetail('');

    const params = {
      page: page + 1,
      page_size: rowsPerPage,
      ...branchParams,
    };
    if (filters.search.trim()) params.search = filters.search.trim();
    if (filters.course) params.course_id = filters.course;
    if (filters.batch) params.batch_id = filters.batch;
    if (filters.status === 'ACTIVE') params.is_active = true;
    else if (filters.status === 'INACTIVE') params.is_active = false;
    if (filters.admission_status) params.admission_status = filters.admission_status;

    // surface real API errors; do NOT mask /profiles/students/ failures
    try {
      const res = await api.get('/profiles/students/', { params });
      if (seq !== requestSeq.current) return null; // stale branch response
      const body = res?.data ?? res;
      const data = body?.data ?? body;
      const results = Array.isArray(data) ? data : (data?.results || []);
      const count = Array.isArray(data) ? data.length : (data?.count ?? results.length);
      const mapped = (results || []).map(mapProfileRow).filter(Boolean);
      setRows(mapped);
      setTotalCount(count);
      setSelectedRow((current) => {
        if (!current) return current;
        return mapped.find((row) => sameStudentRow(row, current)) || current;
      });
      return mapped;
    } catch (err) {
      if (seq !== requestSeq.current) return null;
      setRows([]);
      setTotalCount(0);
      setError(extractError(err, 'Could not load students.'));
      setErrorDetail(err?.message || '');
      return [];
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isSuperAdmin, selectedBranchId, selectedBranchesKey, filters, page, rowsPerPage]);

  useEffect(() => { fetchData(); }, [fetchData]);
  useEffect(() => { setPage(0); }, [filters, selectedBranchesKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- branch-scoped metrics from SQL aggregates
  useEffect(() => {
    if (isSuperAdmin && !selectedBranchId) return;
    let cancelled = false;
    api.get('/profiles/students/metrics/', { params: branchParams })
      .then((res) => {
        if (cancelled) return;
        const m = res?.data ?? res;
        const d = m?.data ?? m;
        setMetrics([
          { label: 'Active Students', value: d.active_count ?? 0 },
          { label: 'Recently Enrolled', value: d.recent_count ?? 0, note: 'Last 30 days', color: 'success.main' },
          { label: 'Cancelled Admissions', value: d.cancelled_count ?? 0 },
        ]);
      })
      .catch(() => { /* metrics are best-effort */ });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBranchesKey, isSuperAdmin, selectedBranchId]);

  useEffect(() => {
    if (isReceptionDesk && user?.branch) {
      setFilters((prev) => {
        const cur = Array.isArray(prev.branch) ? prev.branch : [];
        return cur.includes(user.branch) && cur.length === 1 ? prev : { ...prev, branch: [user.branch] };
      });
    }
  }, [isReceptionDesk, user?.branch]);

  useEffect(() => {
    if (searchParams.get('add') === '1') {
      setShowAdd(true);
      const next = new URLSearchParams(searchParams);
      next.delete('add');
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  // Command palette deep-link: /students?search=<reg no | name>
  useEffect(() => {
    const term = searchParams.get('search');
    if (term) {
      setSearchInput(term);
      const next = new URLSearchParams(searchParams);
      next.delete('search');
      setSearchParams(next, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const [sort, setSort] = useState({ key: null, direction: 'asc' });
  const toggleSort = (key) => {
    setSort((prev) => (
      prev.key === key
        ? { key, direction: prev.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' }
    ));
  };

  // Server-side filtering/pagination; sorting applies to the visible page.
  const filteredRows = useMemo(() => {
    if (!sort.key) return rows;
    const factor = sort.direction === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const av = a[sort.key] ?? '';
      const bv = b[sort.key] ?? '';
      const aTime = Date.parse(av);
      const bTime = Date.parse(bv);
      if (!Number.isNaN(aTime) && !Number.isNaN(bTime) && /^\d{4}-\d{2}/.test(String(av))) {
        return factor * (aTime - bTime);
      }
      return factor * String(av).localeCompare(String(bv), undefined, { numeric: true, sensitivity: 'base' });
    });
  }, [rows, sort]);

  const metricCards = [...metrics, { label: 'Batches', value: batches.length }];

  const filterBatches = useMemo(
    () => batches.filter((b) => {
      if (selectedBranches.length && !selectedBranches.includes(b.branch)) return false;
      if (filters.course && b.course !== filters.course) return false;
      return true;
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [batches, selectedBranchesKey, filters.course],
  );

  const handleCreated = async (data) => {
    // No password is ever returned. `welcome_email` is a truthful delivery status.
    const email = data?.welcome_email;
    let message = 'Student created successfully.';
    let severity = 'success';
    if (email) {
      if (email.sent) {
        message = 'Student created. Welcome email sent with sign-in details.';
        severity = 'success';
      } else {
        message = `Student created. Welcome email was not sent${email.reason ? `: ${email.reason}` : ''}. ${email.follow_up || 'Use the existing account recovery process to help the student sign in.'}`;
        severity = 'warning';
      }
    }
    setToast({ open: true, message, severity });
    await fetchData();
  };

  const handleUpdated = async () => {
    const current = selectedRow;
    const results = await fetchData();
    if (!current || results === null) return;

    const match = (results || []).find((row) => sameStudentRow(row, current));
    if (match) {
      setSelectedRow(match);
      return;
    }

    const key = rowProfileKey(current);
    if (!key) return;
    try {
      const res = await api.get(`/profiles/students/${encodeURIComponent(key)}/`);
      const payload = res?.data ?? res;
      const serverProfile = Array.isArray(payload)
        ? payload[0]
        : (payload?.results?.[0] || payload?.data?.results?.[0] || payload || null);
      if (serverProfile && typeof serverProfile === 'object' && !Array.isArray(serverProfile)) {
        const mapped = mapProfileRow(serverProfile);
        if (mapped) setSelectedRow(mapped);
      }
    } catch { }
  };

  const clearFilters = () => {
    setSearchInput('');
    setFilters({ search: '', branch: isReceptionDesk ? [(user?.branch || '')].filter(Boolean) : [], course: '', batch: '', status: '', admission_status: '' });
  };

  const showToast = (message, severity = 'success') => setToast({ open: true, message, severity });

  // Cancel admission: receptionist directory only; still requires no live enrolment.
  const canCancelAdmission = (row) => canCancelAdmissions && row.profile_id && !row.is_enrolled && row.admission_status !== 'CANCELLED';
  // Delete student: super admin + branch admin, for EVERY student (not only cancelled).
  const canDeleteStudent = (row) => canDeleteStudents && row.profile_id;

  const handleCancelAdmission = async () => {
    if (!cancelTarget) return;
    setActionBusy(true);
    try {
      await api.post(`/profiles/students/${encodeURIComponent(cancelTarget.profile_id)}/cancel-admission/`, { reason: cancelReason.trim() || undefined });
      showToast(`Admission cancelled for ${cancelTarget.full_name}.`, 'success');
      setCancelTarget(null); setCancelReason(''); fetchData();
    } catch (err) { showToast(extractError(err, 'Could not cancel admission.'), 'error'); }
    finally { setActionBusy(false); }
  };

  const handleDeleteStudent = async () => {
    if (!deleteTarget) return;
    setActionBusy(true);
    try {
      await api.delete(`/profiles/students/${encodeURIComponent(deleteTarget.profile_id)}/`, { data: { confirm: true, reason: deleteReason.trim() || undefined } });
      showToast(`${deleteTarget.full_name} deleted from the directory. History is retained for audit.`, 'success');
      setDeleteTarget(null); setDeleteReason(''); fetchData();
    } catch (err) { showToast(extractError(err, 'Could not remove student.'), 'error'); }
    finally { setActionBusy(false); }
  };

  return (
    <Box>
      <PageHeader
        title="Students Directory"
        subtitle="Search, filter and open complete student profiles across your branch."
        actions={(
          <Stack direction="row" spacing={1.5} flexWrap="wrap">
            <Button variant="outlined" startIcon={<Refresh />} onClick={fetchData} disabled={loading}>Refresh</Button>
            <Button variant="contained" startIcon={<PersonAdd />} onClick={() => setShowAdd(true)}>Add New Student</Button>
          </Stack>
        )}
      />

      {error && (
        <Card sx={{ mb: 2, p: 2, borderLeft: '4px solid', borderLeftColor: 'error.main' }}>
          <Typography color="error" variant="body2" sx={{ fontWeight: 700 }}>{error}</Typography>
          {errorDetail && <Typography color="error" variant="caption">{errorDetail}</Typography>}
          <Box sx={{ mt: 1 }}><Button size="small" variant="outlined" color="error" onClick={fetchData}>Retry</Button></Box>
        </Card>
      )}

      {!error && <MetricCards items={loading ? metricCards.map((m) => ({ ...m, value: '—' })) : metricCards} />}

      <Paper sx={{ p: 2, mb: 2, borderRadius: 3 }}>
        <Grid container spacing={2}>
          <Grid item xs={12} md={4}>
            <TextField fullWidth size="small" label="Search name, roll no, email or phone" value={searchInput} onChange={(e) => setSearchInput(e.target.value)} />
          </Grid>
          {!isSuperAdmin && (
            <Grid item xs={6} sm={3} md={2}>
              <TextField
                select fullWidth size="small" label="Branch" value={selectedBranches}
                SelectProps={{ renderValue: (selected) => { const sel = Array.isArray(selected) ? selected : [selected]; if (sel.length === 0) return 'All branches'; return sel.map((id) => branches.find((b) => b.id === id)?.name || id).join(', '); } }}
                onChange={(e) => { const value = e.target.value; const list = typeof value === 'string' ? value.split(',') : value; const next = list.slice(0, 1); setFilters((prev) => ({ ...prev, branch: next, batch: '' })); }}
                disabled={isReceptionDesk} helperText={isReceptionDesk ? 'Assigned branch' : 'Limited to your branch'}
              >
                {branches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
              </TextField>
            </Grid>
          )}
          <Grid item xs={6} sm={3} md={2}>
            <TextField select fullWidth size="small" label="Course" value={filters.course} onChange={(e) => setFilters((prev) => ({ ...prev, course: e.target.value, batch: '' }))}>
              <MenuItem value="">All</MenuItem>
              {courses.map((c) => <MenuItem key={c.id} value={c.id}>{c.title}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={6} sm={3} md={2}>
            <TextField select fullWidth size="small" label="Batch" value={filters.batch} onChange={(e) => setFilters({ ...filters, batch: e.target.value })}>
              <MenuItem value="">All</MenuItem>
              {filterBatches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
            </TextField>
          </Grid>
        </Grid>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mt: 1.5 }} aria-label="Quick status filter">
          {[
            { value: 'ALL', label: 'All', patch: { status: '', admission_status: '' } },
            { value: 'ACTIVE', label: 'Active', patch: { status: 'ACTIVE', admission_status: '' } },
            { value: 'INACTIVE', label: 'Inactive', patch: { status: 'INACTIVE', admission_status: '' } },
            { value: 'CANCELLED', label: 'Cancelled', patch: { status: '', admission_status: 'CANCELLED' } },
          ].map((pill) => {
            const current = filters.admission_status === 'CANCELLED' ? 'CANCELLED' : (filters.status || 'ALL');
            const selected = current === pill.value;
            return (
              <Chip
                key={pill.value}
                label={pill.label}
                color={selected ? 'primary' : 'default'}
                variant={selected ? 'filled' : 'outlined'}
                onClick={() => setFilters((prev) => ({ ...prev, ...pill.patch }))}
              />
            );
          })}
        </Stack>
        {(filters.search || searchInput || (!isSuperAdmin && selectedBranches.length > (isReceptionDesk ? 1 : 0)) || filters.course || filters.batch || filters.status || filters.admission_status) && (
          <Box sx={{ mt: 1 }}><Button size="small" onClick={clearFilters}>Clear filters</Button></Box>
        )}
      </Paper>

      <Card sx={{ borderRadius: 3, overflow: 'hidden' }}>
        <Box sx={{ p: 2.5, pb: 1, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>Student roster</Typography>
          <Typography variant="body2" color="text.secondary">{totalCount} student(s)</Typography>
        </Box>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress /></Box>
        ) : (
          <TableContainer sx={{ overflowX: 'auto' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>BRANCH</TableCell>
                  {[
                    { key: 'reg_no', label: 'REG NO' },
                    { key: 'full_name', label: 'STUDENT NAME' },
                  ].map((col) => (
                    <TableCell
                      key={col.key}
                      sx={{ fontWeight: 700, bgcolor: 'background.paper' }}
                      sortDirection={sort.key === col.key ? (sort.direction === 'asc' ? 'asc' : 'desc') : false}
                      aria-sort={sort.key === col.key ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined}
                    >
                      <TableSortLabel active={sort.key === col.key} direction={sort.key === col.key ? sort.direction : 'asc'} onClick={() => toggleSort(col.key)}>
                        {col.label}
                      </TableSortLabel>
                    </TableCell>
                  ))}
                  <TableCell sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>MOB.NO</TableCell>
                  <TableCell
                    sx={{ fontWeight: 700, bgcolor: 'background.paper' }}
                    sortDirection={sort.key === 'course_title' ? (sort.direction === 'asc' ? 'asc' : 'desc') : false}
                    aria-sort={sort.key === 'course_title' ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined}
                  >
                    <TableSortLabel active={sort.key === 'course_title'} direction={sort.key === 'course_title' ? sort.direction : 'asc'} onClick={() => toggleSort('course_title')}>
                      COURSE
                    </TableSortLabel>
                  </TableCell>
                  <TableCell sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>SOFTWARES</TableCell>
                  <TableCell
                    sx={{ fontWeight: 700, bgcolor: 'background.paper', display: { xs: 'none', sm: 'table-cell' } }}
                    sortDirection={sort.key === 'admission_date' ? (sort.direction === 'asc' ? 'asc' : 'desc') : false}
                    aria-sort={sort.key === 'admission_date' ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined}
                  >
                    <TableSortLabel active={sort.key === 'admission_date'} direction={sort.key === 'admission_date' ? sort.direction : 'asc'} onClick={() => toggleSort('admission_date')}>
                      Admission Date
                    </TableSortLabel>
                  </TableCell>
                  <TableCell sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>Status</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>{canManageAdmissions ? 'Actions' : 'View'}</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {filteredRows.length === 0 ? (
                  <TableRow><TableCell colSpan={9} align="center"><Typography color="text.secondary" sx={{ py: 4 }}>{totalCount === 0 ? 'No students yet. Use “Add New Student” to enrol the first one.' : 'No students match the current filters.'}</Typography></TableCell></TableRow>
                ) : filteredRows.map((row) => (
                  <TableRow key={row.id} hover onClick={() => setSelectedRow(row)} sx={{ cursor: 'pointer' }}>
                    <TableCell><Typography variant="body2" sx={{ fontWeight: 600 }}>{row.branch_name}</Typography></TableCell>
                    <TableCell sx={{ fontWeight: 600 }}>{row.reg_no}</TableCell>
                    <TableCell>
                      <Stack direction="row" spacing={1.5} alignItems="center">
                        <Avatar sx={{ width: 34, height: 34, bgcolor: 'primary.main', fontSize: 14 }}>{(row.full_name || 'S').charAt(0)}</Avatar>
                        <Box><Typography variant="body2" sx={{ fontWeight: 700 }}>{row.full_name}</Typography><Typography variant="caption" color="text.secondary">{row.user?.username}</Typography></Box>
                      </Stack>
                    </TableCell>
                    <TableCell><Typography variant="body2">{row.mobile || '—'}</Typography>{row.secondary_phone && <Typography variant="caption" color="text.secondary" display="block">Alt: {row.secondary_phone}</Typography>}</TableCell>
                    <TableCell><Typography variant="body2">{row.course_title}</Typography><Typography variant="caption" color="text.secondary">{row.batch_name}</Typography></TableCell>
                    <TableCell>
                      {row.softwares && row.softwares.length > 0 ? (
                        <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap sx={{ maxWidth: 220 }}>{row.softwares.map((sw, idx) => <Chip key={idx} label={sw} size="small" sx={{ fontSize: '0.72rem', height: 20 }} />)}</Stack>
                      ) : <Typography variant="caption" color="text.secondary">—</Typography>}
                    </TableCell>
                    <TableCell sx={{ display: { xs: 'none', sm: 'table-cell' } }}>{formatDate(row.admission_date)}</TableCell>
                    <TableCell>
                      <Stack spacing={0.5} alignItems="flex-start">
                        <Chip size="small" label={row.status === 'ACTIVE' ? 'Active' : 'Inactive'} color={row.status === 'ACTIVE' ? 'success' : 'default'} />
                        {row.admission_status === 'CANCELLED' && <Chip size="small" color="error" variant="outlined" label="Admission cancelled" />}
                      </Stack>
                    </TableCell>
                    <TableCell align="right">
                      <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                        <Tooltip title="View profile"><IconButton size="small" onClick={(e) => { e.stopPropagation(); setSelectedRow(row); }}><Visibility fontSize="small" /></IconButton></Tooltip>
                        {canCancelAdmission(row) && (<Tooltip title="Cancel admission"><IconButton size="small" color="warning" aria-label="Cancel admission" onClick={(e) => { e.stopPropagation(); setCancelTarget(row); setCancelReason(''); }}><Block fontSize="small" /></IconButton></Tooltip>)}
                        {canDeleteStudent(row) && (<Tooltip title="Delete student"><IconButton size="small" color="error" aria-label="Delete student" onClick={(e) => { e.stopPropagation(); setDeleteTarget(row); setDeleteReason(''); }}><DeleteOutline fontSize="small" /></IconButton></Tooltip>)}
                      </Stack>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
        {!loading && totalCount > 0 && (
          <TablePagination
            component="div" count={totalCount} page={page} onPageChange={(_, p) => setPage(p)}
            rowsPerPage={rowsPerPage} onRowsPerPageChange={(e) => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
            rowsPerPageOptions={[10, 25, 50, 100]}
          />
        )}
      </Card>

      <AddStudentModal
        open={showAdd}
        onClose={() => setShowAdd(false)}
        onCreated={handleCreated}
        branches={branches}
        courses={courses}
        batches={batches}
        defaultBranchId={isSuperAdmin ? (selectedBranchId || '') : (user?.branch || '')}
      />

      <StudentProfileDialog open={Boolean(selectedRow)} row={selectedRow} onClose={() => setSelectedRow(null)} onUpdated={handleUpdated} />

      {/* Cancel admission confirmation */}
      <Dialog open={Boolean(cancelTarget)} onClose={() => !actionBusy && setCancelTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Cancel admission?</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 2 }}>Cancel admission for <strong>{cancelTarget?.full_name}</strong>? They will no longer count as active/enrolled. Records and history are retained. A cancelled-admission student with no live enrolment can then be removed from active views.</Typography>
          <TextField fullWidth multiline minRows={2} label="Cancellation reason (optional)" value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCancelTarget(null)} disabled={actionBusy}>Keep student</Button>
          <Button variant="contained" color="warning" onClick={handleCancelAdmission} disabled={actionBusy}>{actionBusy ? 'Cancelling…' : 'Cancel admission'}</Button>
        </DialogActions>
      </Dialog>

      {/* Delete student confirmation */}
      <Dialog open={Boolean(deleteTarget)} onClose={() => !actionBusy && setDeleteTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Delete student?</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 1 }}>Delete <strong>{deleteTarget?.full_name}</strong> from the student directory? The student is not permanently erased - history, related records (enrolment, fee plan, audit trail) are retained; the student is removed from active views and cannot sign in.</Typography>
          {deleteTarget?.cancellation_reason && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>Cancellation reason: {deleteTarget.cancellation_reason}</Typography>}
          <TextField fullWidth multiline minRows={2} label="Deletion reason (optional)" value={deleteReason} onChange={(e) => setDeleteReason(e.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)} disabled={actionBusy}>Keep student</Button>
          <Button variant="contained" color="error" onClick={handleDeleteStudent} disabled={actionBusy}>{actionBusy ? 'Deleting…' : 'Delete student'}</Button>
        </DialogActions>
      </Dialog>

      <Snackbar open={toast.open} autoHideDuration={5000} onClose={() => setToast({ ...toast, open: false })} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}>
        <Alert onClose={() => setToast({ ...toast, open: false })} severity={toast.severity} sx={{ width: '100%' }}>{toast.message}</Alert>
      </Snackbar>
    </Box>
  );
};
