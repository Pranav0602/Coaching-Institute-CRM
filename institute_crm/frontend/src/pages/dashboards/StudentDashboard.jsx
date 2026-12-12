import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Grid,
  LinearProgress, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import School from '@mui/icons-material/School';
import EventNote from '@mui/icons-material/EventNote';
import Assignment from '@mui/icons-material/Assignment';
import ReceiptLong from '@mui/icons-material/ReceiptLong';
import WorkOutline from '@mui/icons-material/WorkOutline';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import placementsApi from '../../services/placements';
import { useAuth } from '../../context/AuthContext';
import { apiErrorMessage } from '../../services/apiErrors';

const EMPTY = '—';

const asList = (res, nestedKey) => {
  const payload = res?.data ?? res ?? {};
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload.results)) return payload.results;
  if (Array.isArray(payload.data)) return payload.data;
  if (Array.isArray(payload.data?.results)) return payload.data.results;
  if (nestedKey && Array.isArray(payload[nestedKey])) return payload[nestedKey];
  return [];
};

const unwrap = (res) => res?.data ?? res ?? null;
const display = (value, fallback = EMPTY) => (value === null || value === undefined || value === '' ? fallback : value);
const numberOrNull = (value) => {
  if (value === null || value === undefined || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
};

const formatDate = (value, fallback = EMPTY) => {
  if (!value) return fallback;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString(undefined, { dateStyle: 'medium' });
};

const formatDateTime = (value, fallback = EMPTY) => {
  if (!value) return fallback;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
};

const findProfile = (list, userId) => {
  const own = list.find((item) => String(item.user || item.user_detail?.id || '') === String(userId || ''));
  if (own) return own;
  return list.find((item) => !item.user && !item.user_detail?.id) || null;
};

const batchName = (profile) => {
  const ongoing = profile?.ongoing_batch;
  return profile?.batch_name
    || ongoing?.name
    || ongoing?.batch_name
    || profile?.batch?.name
    || profile?.batch?.batch_name
    || 'No batch assigned';
};

const batchCode = (profile) => profile?.batch_code || profile?.ongoing_batch?.code || profile?.batch?.code || '';
const courseName = (profile) => profile?.course_title || profile?.course?.title || profile?.ongoing_batch?.course_title || 'No course assigned';

const DAY_KEYS = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY'];
const timeRange = (row) => [row.start_time, row.end_time].filter(Boolean).join(' - ') || EMPTY;
const EmptyState = ({ children }) => <Typography color="text.secondary" sx={{ py: 2 }}>{children}</Typography>;

export const StudentDashboard = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const userId = user?.id || user?.pk || '';
  const fullName = [user?.first_name, user?.last_name].filter(Boolean).join(' ')
    || user?.full_name || user?.username || 'Student';

  const [profile, setProfile] = useState(null);
  const [attendance, setAttendance] = useState(null);
  const [timetables, setTimetables] = useState([]);
  const [assignments, setAssignments] = useState([]);
  const [submissions, setSubmissions] = useState([]);
  const [exams, setExams] = useState([]);
  const [results, setResults] = useState([]);
  const [placement, setPlacement] = useState(null);
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState({});

  useEffect(() => {
    let cancelled = false;
    if (!userId) { setLoading(false); return undefined; }

    const recordError = (key, err, fallback) => {
      if (cancelled) return;
      setErrors((prev) => ({ ...prev, [key]: apiErrorMessage(err, ['detail'], fallback) }));
    };

    const load = async () => {
      setLoading(true);
      setErrors({});
      let currentProfile = null;

      try {
        const res = await api.get('/profiles/students/');
        currentProfile = findProfile(asList(res), userId);
        if (!cancelled) setProfile(currentProfile);
      } catch (err) {
        recordError('profile', err, 'Could not load your student profile.');
      }

      const batchId = currentProfile?.batch || currentProfile?.ongoing_batch?.id || currentProfile?.batch_id || '';
      const params = batchId ? { batch_id: batchId } : undefined;

      await Promise.allSettled([
        api.get('/academics/attendances/summary/', { params: { student_id: userId } })
          .then((res) => { if (!cancelled) setAttendance(unwrap(res)); })
          .catch((err) => { if (!cancelled) setAttendance(null); recordError('attendance', err, 'Could not load attendance.'); }),
        (batchId
          ? api.get('/academics/timetables/', { params })
          : Promise.resolve({ data: [] }))
          .then((res) => { if (!cancelled) setTimetables(asList(res)); })
          .catch((err) => { if (!cancelled) setTimetables([]); recordError('timetable', err, 'Could not load your timetable.'); }),
        api.get('/assignments/assignments/', { params })
          .then((res) => { if (!cancelled) setAssignments(asList(res)); })
          .catch((err) => { if (!cancelled) setAssignments([]); recordError('assignments', err, 'Could not load assignments.'); }),
        api.get('/assignments/submissions/', { params: { student_id: userId } })
          .then((res) => { if (!cancelled) setSubmissions(asList(res)); })
          .catch((err) => { if (!cancelled) setSubmissions([]); recordError('submissions', err, 'Could not load assignment submissions.'); }),
        api.get('/exams/exams/', { params })
          .then((res) => { if (!cancelled) setExams(asList(res)); })
          .catch((err) => { if (!cancelled) setExams([]); recordError('exams', err, 'Could not load exams.'); }),
        api.get('/exams/results/', { params: { student_id: userId } })
          .then((res) => { if (!cancelled) setResults(asList(res)); })
          .catch((err) => { if (!cancelled) setResults([]); recordError('results', err, 'Could not load exam results.'); }),
        placementsApi.mySummary()
          .then((summary) => { if (!cancelled) setPlacement(summary); })
          .catch((err) => { if (!cancelled) setPlacement(null); recordError('placement', err, 'Could not load placement summary.'); }),
      ]);

      if (!cancelled) setLoading(false);
    };

    load();
    return () => { cancelled = true; };
  }, [userId]);

  const fee = profile?.fee_summary || {};
  const pendingBalance = numberOrNull(fee.pending_balance ?? profile?.pending_balance ?? profile?.outstanding_balance);
  const totalPaid = numberOrNull(fee.total_paid ?? profile?.total_paid ?? profile?.fees_paid);
  const agreedFee = numberOrNull(fee.agreed_fee ?? profile?.agreed_fee ?? fee.billed_total);
  const nextDueDate = fee.next_due_date || profile?.next_due_date || fee.next_due || profile?.next_due;

  const attendancePercentage = numberOrNull(attendance?.percentage ?? attendance?.attendance_percentage);
  const attendanceTotal = numberOrNull(attendance?.total_sessions ?? attendance?.total ?? attendance?.total_classes);
  const attendancePresent = numberOrNull(attendance?.present ?? attendance?.present_sessions ?? attendance?.attended);

  const submissionsByAssignment = useMemo(() => {
    const map = new Map();
    for (const submission of submissions) map.set(String(submission.assignment), submission);
    return map;
  }, [submissions]);

  const assignmentRows = useMemo(() => [...assignments]
    .sort((a, b) => String(a.due_date || '').localeCompare(String(b.due_date || '')))
    .slice(0, 5), [assignments]);

  const examsById = useMemo(() => new Map(exams.map((exam) => [String(exam.id), exam])), [exams]);
  const latestResult = useMemo(() => [...results]
    .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))[0] || null, [results]);
  const latestExam = latestResult ? examsById.get(String(latestResult.exam)) : null;
  const latestTotal = numberOrNull(latestExam?.total_marks ?? latestResult?.total_marks);
  const latestScore = latestResult
    ? `${display(latestResult.marks_obtained, '0')}${latestTotal !== null ? ` / ${latestTotal}` : ''}`
    : 'No exam scores recorded yet';
  const latestScoreDetail = latestResult
    ? [latestExam?.title, latestResult.grade].filter(Boolean).join(' · ')
    : 'No graded results';

  const todayKey = DAY_KEYS[new Date().getDay()];
  const todaysClasses = timetables.filter((row) => String(row.day_of_week || '').toUpperCase() === todayKey);
  const regNo = profile?.reg_no || profile?.enrollment_number || '';
  const enrolledCourse = courseName(profile);
  const enrolledBatch = batchName(profile);
  const batchCodeValue = batchCode(profile);

  return (
    <Box>
      <Box sx={{ mb: 3 }}>
        <Typography variant="h4" sx={{ fontWeight: 800 }}>Student Portal &amp; Academic Overview</Typography>
        <Typography color="text.secondary">
          Welcome back, {fullName}{regNo ? ` | REG NO: ${regNo}` : ''}
        </Typography>
      </Box>

      {errors.profile && <Alert severity="error" sx={{ mb: 2 }}>{errors.profile}</Alert>}
      {!loading && !profile && !errors.profile && <Alert severity="info" sx={{ mb: 2 }}>No student profile found for this account.</Alert>}
      {loading && <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}><CircularProgress /></Box>}

      <Grid container spacing={2.5} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card sx={{ background: 'linear-gradient(135deg, rgba(16,185,129,0.15) 0%, rgba(16,185,129,0.05) 100%)' }}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Attendance Percentage</Typography>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>
                {attendancePercentage === null ? 'No attendance recorded' : `${attendancePercentage.toFixed(1)}%`}
              </Typography>
              {attendancePercentage === null ? null : (
                <LinearProgress variant="determinate" value={Math.max(0, Math.min(100, attendancePercentage))} color="success" sx={{ mt: 1, height: 8, borderRadius: 4 }} />
              )}
              <Typography variant="caption" color="text.secondary">
                {attendanceTotal ? `${attendancePresent ?? 0} of ${attendanceTotal} sessions` : 'No attendance sessions recorded'}
              </Typography>
              {errors.attendance && <Alert severity="error" sx={{ mt: 1 }}>{errors.attendance}</Alert>}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card sx={{ background: 'linear-gradient(135deg, rgba(99,102,241,0.15) 0%, rgba(99,102,241,0.05) 100%)' }}>
            <CardContent>
              <School color="primary" sx={{ mb: 1 }} />
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Enrolled Course</Typography>
              <Typography variant="h6" sx={{ fontWeight: 800 }}>{enrolledCourse}</Typography>
              <Typography variant="caption" color="text.secondary" display="block">
                Batch: {enrolledBatch}{batchCodeValue ? ` (${batchCodeValue})` : ''}
              </Typography>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card sx={{ background: 'linear-gradient(135deg, rgba(245,158,11,0.15) 0%, rgba(245,158,11,0.05) 100%)' }}>
            <CardContent>
              <ReceiptLong color="warning" sx={{ mb: 1 }} />
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Pending Dues</Typography>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>
                {pendingBalance === null ? 'No fee information' : `₹${pendingBalance.toLocaleString('en-IN')}`}
              </Typography>
              <Typography variant="caption" color="warning.main">
                {pendingBalance === null ? 'No dues information recorded' : pendingBalance === 0 ? 'No pending dues' : `Due${nextDueDate ? ` on ${formatDate(nextDueDate)}` : ''}`}
              </Typography>
              {totalPaid !== null && <Typography variant="caption" color="text.secondary" display="block">Fees paid: ₹{totalPaid.toLocaleString('en-IN')}</Typography>}
              {agreedFee !== null && <Typography variant="caption" color="text.secondary" display="block">Billed: ₹{agreedFee.toLocaleString('en-IN')}</Typography>}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card sx={{ background: 'linear-gradient(135deg, rgba(59,130,246,0.15) 0%, rgba(59,130,246,0.05) 100%)' }}>
            <CardContent>
              <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Latest Test Score</Typography>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>{latestScore}</Typography>
              <Typography variant="caption" color={latestResult ? 'success.main' : 'text.secondary'}>{latestScoreDetail}</Typography>
              {(errors.exams || errors.results) && <Alert severity="error" sx={{ mt: 1 }}>{errors.results || errors.exams}</Alert>}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Card sx={{ mb: 4, p: 2.5, borderLeft: '4px solid', borderLeftColor: 'primary.main' }}>
        <Stack direction="row" spacing={2} alignItems="center" justifyContent="space-between" flexWrap="wrap" useFlexGap>
          <Stack direction="row" spacing={1.5} alignItems="center">
            <WorkOutline color="primary" />
            <Box>
              <Typography variant="h6" sx={{ fontWeight: 800 }}>Placements</Typography>
              <Typography variant="body2" color="text.secondary">
                {placement?.placement_status ? placement.placement_status.replace(/_/g, ' ') : 'No placement status recorded'} ·{' '}
                {placement?.eligible_offers_count ?? 0} eligible · {placement?.interested_offers_count ?? 0} interested · {placement?.applied_offers_count ?? 0} applied
              </Typography>
              {errors.placement && <Alert severity="warning" sx={{ mt: 1 }}>{errors.placement}</Alert>}
            </Box>
          </Stack>
          <Button variant="contained" startIcon={<WorkOutline />} onClick={() => navigate('/placements')}>View Placements</Button>
        </Stack>
      </Card>

      <Grid container spacing={3}>
        <Grid item xs={12} md={7}>
          <Card sx={{ p: 2.5, mb: 3 }}>
            <EventNote sx={{ mr: 1, verticalAlign: 'middle' }} />
            <Typography variant="h6" sx={{ display: 'inline', fontWeight: 800 }}>Today&apos;s Class Timetable</Typography>
            {errors.timetable ? <Alert severity="error" sx={{ mt: 2 }}>{errors.timetable}</Alert> : todaysClasses.length === 0 ? (
              <EmptyState>No classes scheduled for today.</EmptyState>
            ) : (
              <Table size="small" sx={{ mt: 2 }}>
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>Time</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Subject</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Teacher</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Room</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {todaysClasses.map((row) => (
                    <TableRow key={row.id}>
                      <TableCell>{timeRange(row)}</TableCell>
                      <TableCell>{display(row.subject_title || row.subject?.title, 'No subject recorded')}</TableCell>
                      <TableCell>{display(row.teacher_name || row.teacher?.full_name || row.teacher?.username, 'No teacher recorded')}</TableCell>
                      <TableCell>{display(row.room_number || row.room, 'No room recorded')}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Card>
        </Grid>

        <Grid item xs={12} md={5}>
          <Card sx={{ p: 2.5 }}>
            <Assignment sx={{ mr: 1, verticalAlign: 'middle' }} />
            <Typography variant="h6" sx={{ display: 'inline', fontWeight: 800 }}>Assignments &amp; Submissions</Typography>
            {errors.assignments || errors.submissions ? (
              <Alert severity="error" sx={{ mt: 2 }}>{errors.assignments || errors.submissions}</Alert>
            ) : assignmentRows.length === 0 ? <EmptyState>No assignments yet.</EmptyState> : (
              <Stack spacing={1.5} sx={{ mt: 2 }}>
                {assignmentRows.map((item) => {
                  const submission = submissionsByAssignment.get(String(item.id));
                  const marks = numberOrNull(submission?.marks_obtained);
                  return (
                    <Box key={item.id} sx={{ p: 1.5, border: '1px solid rgba(255,255,255,0.1)', borderRadius: 2 }}>
                      <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>{display(item.title, 'Untitled assignment')}</Typography>
                      <Typography variant="caption" color="text.secondary" display="block">
                        Due: {formatDateTime(item.due_date, 'No due date')} · Total marks: {display(item.total_marks, '0')}
                      </Typography>
                      <Box sx={{ mt: 1, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1 }}>
                        <Chip
                          label={submission ? `Submitted${marks !== null ? ` · ${marks}` : ''}` : 'Pending / Not submitted'}
                          color={submission ? 'success' : 'default'}
                          size="small"
                        />
                        <Button size="small" variant="outlined" onClick={() => navigate('/assignments')}>Open</Button>
                      </Box>
                      {submission?.feedback && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>{submission.feedback}</Typography>}
                    </Box>
                  );
                })}
              </Stack>
            )}
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
};
