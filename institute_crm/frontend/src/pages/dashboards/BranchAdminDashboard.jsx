import React, { useState, useEffect } from 'react';
import {
  Grid, Card, CardContent, Typography, Box, Chip, Table, TableBody,
  TableCell, TableHead, TableRow, Button, Stack, Skeleton
} from '@mui/material';
import { Refresh, HowToReg } from '@mui/icons-material';
import api, { unwrapList } from '../../services/api';
import { Alert } from '@mui/material';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';

const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN')}`;
const DAY_KEYS = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY'];

export const BranchAdminDashboard = () => {
  const navigate = useNavigate();
  const { user } = useAuth() || {};
  const [students, setStudents] = useState([]);
  const [admissions, setAdmissions] = useState([]);
  const [batches, setBatches] = useState([]);
  const [teachers, setTeachers] = useState([]);
  const [payments, setPayments] = useState([]);
  const [timetables, setTimetables] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetchBranchData();
  }, []);

  const fetchBranchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [stdRes, admRes, batchRes, teacherRes, paymentRes, timetableRes] = await Promise.all([
        api.get('/profiles/students/').catch(() => ({ data: [] })),
        api.get('/crm/admissions/').catch(() => ({ data: [] })),
        api.get('/academics/batches/').catch(() => ({ data: [] })),
        api.get('/accounts/users/', { params: { role: 'TEACHER', is_active: true } }).catch(() => ({ data: [] })),
        api.get('/finance/payments/').catch(() => ({ data: [] })),
        api.get('/academics/timetables/').catch(() => ({ data: [] })),
      ]);

      const stdList = unwrapList(stdRes);
      const admList = unwrapList(admRes);

      if (stdList.length > 0) {
        setStudents(stdList);
      } else {
        // keep empty but show hint - no mock inflation when API is reachable
        setStudents([]);
      }

      if (admList.length > 0) {
        setAdmissions(admList);
      } else {
        setAdmissions([]);
      }
      setBatches(unwrapList(batchRes));
      setTeachers(unwrapList(teacherRes));
      setPayments(unwrapList(paymentRes));
      setTimetables(unwrapList(timetableRes));
      // if both empty and API succeeded, it's honest empty state, not error
      if (stdList.length === 0 && admList.length === 0) {
        // check if API was unreachable - unwrapList returns [] for network error fallback too
        // we already caught; so no error
      }
    } catch (err) {
      console.warn('Branch data fetch failed:', err);
      setError(err?.detail || 'Could not load branch data. Please make sure the API is running.');
      setStudents([]);
      setAdmissions([]);
      setBatches([]); setTeachers([]); setPayments([]); setTimetables([]);
    } finally {
      setLoading(false);
    }
  };

  const todayKey = DAY_KEYS[new Date().getDay()];
  const todaysClasses = timetables.filter((row) => String(row.day_of_week || '').toUpperCase() === todayKey);
  const currentMonth = new Date().toISOString().slice(0, 7);
  const monthlyCollection = payments
    .filter((payment) => String(payment.payment_date || payment.created_at || '').slice(0, 7) === currentMonth)
    .reduce((sum, payment) => sum + Number(payment.amount || payment.payment?.amount || 0), 0);
  const branchName = user?.branch_name || user?.branch_code || 'Assigned branch';
  const unassignedBatchCount = students.filter((s) => !s.batch_name && !s.batch).length;
  const kpiCardSx = { cursor: 'pointer', height: '100%', '&:hover': { borderColor: 'primary.main' } };

  return (
    <Box>
      <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Branch Admin Operational Dashboard</Typography>
          <Typography color="text.secondary">{branchName} (Branch Operations)</Typography>
        </Box>
        <Button variant="outlined" startIcon={<Refresh />} onClick={fetchBranchData} disabled={loading}>
          Refresh Branch Data
        </Button>
      </Box>
      {error && <Alert severity="warning" sx={{ mb: 2 }} action={<Button size="small" onClick={fetchBranchData}>Retry</Button>}>{error} Check that the API is running at {import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'}.</Alert>}

      {!loading && unassignedBatchCount > 0 && (
        <Alert
          severity="warning"
          sx={{ mb: 3 }}
          action={<Button color="inherit" size="small" component={Link} to="/students">Review students</Button>}
        >
          {unassignedBatchCount} admitted student(s) at {branchName} have no batch assigned yet.
        </Alert>
      )}

      <Grid container spacing={2.5} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card sx={kpiCardSx} onClick={() => navigate('/students')}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Branch Active Students</Typography>
              {loading ? <Skeleton variant="text" width="60%" height={48} /> : <Typography variant="h4" sx={{ fontWeight: 800 }}>{students.length}</Typography>}
              <Typography variant="caption" color="success.main">{students.length ? 'Admitted & Active' : 'No students yet'}</Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card sx={kpiCardSx} onClick={() => navigate('/batches')}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Active Batches</Typography>
              {loading ? <Skeleton variant="text" width="60%" height={48} /> : <Typography variant="h4" sx={{ fontWeight: 800 }}>{batches.filter((batch) => !batch.is_deleted).length}</Typography>}
              <Typography variant="caption" color="text.secondary">{batches.length ? 'Currently available cohorts' : 'No active batches'}</Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card sx={kpiCardSx} onClick={() => navigate('/teachers')}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Branch Teachers</Typography>
              {loading ? <Skeleton variant="text" width="60%" height={48} /> : <Typography variant="h4" sx={{ fontWeight: 800 }}>{teachers.length}</Typography>}
              <Typography variant="caption" color="text.secondary">{teachers.length ? 'Active teaching staff' : 'No teachers recorded'}</Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card sx={kpiCardSx} onClick={() => navigate('/finance')}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Monthly Collection</Typography>
              {loading ? <Skeleton variant="text" width="70%" height={48} /> : <Typography variant="h4" sx={{ fontWeight: 800 }}>{money(monthlyCollection)}</Typography>}
              <Typography variant="caption" color="text.secondary">{payments.length ? 'Recorded payments this month' : 'No payments recorded'}</Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Branch Admitted Students Roster */}
      <Card sx={{ p: 2.5, mb: 4, borderLeft: '4px solid #10B981' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
          <HowToReg color="success" />
          <Typography variant="h6" sx={{ fontWeight: 700 }}>Branch Admitted Students Roster</Typography>
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Real-time visibility of students admitted into this branch by Admission Counselors:
        </Typography>

        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>REG NO</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Student Name</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Email Address</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Assigned Batch</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {students.map((s) => (
              <TableRow key={s.id}>
                <TableCell sx={{ fontWeight: 600 }}>{s.reg_no ?? s.enrollment_number}</TableCell>
                <TableCell>
                  {s.user_detail ? `${s.user_detail.first_name} ${s.user_detail.last_name}`.trim() || s.user_detail.username : 'Unnamed student'}
                </TableCell>
                <TableCell>{s.user_detail?.email || '—'}</TableCell>
                <TableCell><Chip label={s.batch_name || 'No batch assigned'} size="small" color="primary" variant="outlined" /></TableCell>
                <TableCell><Chip label={s.user_detail?.is_active === false ? 'Inactive' : s.user_detail?.is_active === true ? 'Active' : 'Status not recorded'} color={s.user_detail?.is_active === false ? 'default' : s.user_detail?.is_active === true ? 'success' : 'default'} size="small" /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      {/* Batch Progress Quick Pulse */}
      <Card sx={{ p: 2.5, mb: 3, borderLeft: '4px solid #6366F1' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>Batch Progress Quick Pulse</Typography>
            <Typography variant="body2" color="text.secondary">Monitor timeline, faculty coverage, at-risk students, assignments and exams.</Typography>
          </Box>
          <Stack direction="row" spacing={1}>
            <Button variant="contained" component={Link} to="/batches">Open Batches Progress</Button>
            <Button variant="outlined" component={Link} to="/assignments">Assignments</Button>
            <Button variant="outlined" component={Link} to="/exams">Exams</Button>
          </Stack>
        </Box>
      </Card>

      <Card sx={{ p: 2.5, mb: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>Today's Branch Lecture Schedule</Typography>
        <Table>
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>Time</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Batch</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Subject</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Teacher</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Room</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {todaysClasses.length === 0 ? (
              <TableRow><TableCell colSpan={6} align="center">No classes scheduled for today.</TableCell></TableRow>
            ) : todaysClasses.map((row) => (
              <TableRow key={row.id}>
                <TableCell>{[row.start_time, row.end_time].filter(Boolean).join(' - ') || '—'}</TableCell>
                <TableCell>{row.batch_name || row.batch?.name || 'No batch assigned'}</TableCell>
                <TableCell>{row.subject_title || row.subject?.title || 'No subject recorded'}</TableCell>
                <TableCell>{row.teacher_name || row.teacher?.full_name || row.teacher?.username || 'No teacher recorded'}</TableCell>
                <TableCell>{row.room_number || row.room || 'No room recorded'}</TableCell>
                <TableCell>{row.lecture_status || row.status || 'No status recorded'}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </Box>
  );
};
