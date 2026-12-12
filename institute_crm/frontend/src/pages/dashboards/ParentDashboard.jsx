import React, { useEffect, useMemo, useState } from 'react';
import { Box, Typography, Grid, Card, CardContent, Chip, Table, TableBody, TableCell, TableHead, TableRow, Alert } from '@mui/material';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';

const asList = (res) => {
  const payload = res?.data ?? res ?? {};
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload.results)) return payload.results;
  if (Array.isArray(payload.data)) return payload.data;
  if (Array.isArray(payload.data?.results)) return payload.data.results;
  return [];
};

const money = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  const num = Number(value);
  return Number.isFinite(num) ? `₹${num.toLocaleString('en-IN')}` : '—';
};

const percentage = (value) => (value === null || value === undefined || value === '' ? null : Number(value));
const childId = (child) => child?.user || child?.user_detail?.id || child?.user_id || '';
const childName = (child) => child?.student_name || child?.user_detail?.full_name || [child?.user_detail?.first_name, child?.user_detail?.last_name].filter(Boolean).join(' ') || child?.user_detail?.username || 'No child selected';
const batchName = (child) => child?.batch_name || child?.ongoing_batch?.name || 'No batch assigned';
const courseName = (child) => child?.course_title || child?.ongoing_batch?.course_title || 'No course assigned';

export const ParentDashboard = () => {
  const { user } = useAuth();
  const [children, setChildren] = useState([]);
  const [selectedChild, setSelectedChild] = useState(null);
  const [attendance, setAttendance] = useState(null);
  const [results, setResults] = useState([]);
  const [exams, setExams] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    const loadChildren = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await api.get('/profiles/students/');
        const list = asList(res);
        if (!cancelled) {
          setChildren(list);
          setSelectedChild(list[0] || null);
        }
      } catch (err) {
        if (!cancelled) { setChildren([]); setSelectedChild(null); setError('Could not load your children’s student profiles.'); }
      } finally { if (!cancelled) setLoading(false); }
    };
    loadChildren();
    return () => { cancelled = true; };
  }, []);

  const studentId = childId(selectedChild);

  useEffect(() => {
    let cancelled = false;
    if (!studentId) { setAttendance(null); setResults([]); setExams([]); return undefined; }
    const load = async () => {
      const [attendanceRes, resultsRes, examsRes] = await Promise.allSettled([
        api.get('/academics/attendances/summary/', { params: { student_id: studentId } }),
        api.get('/exams/results/', { params: { student_id: studentId } }),
        api.get('/exams/exams/', { params: selectedChild?.batch ? { batch_id: selectedChild.batch } : undefined }),
      ]);
      if (cancelled) return;
      setAttendance(attendanceRes.status === 'fulfilled' ? attendanceRes.value?.data ?? attendanceRes.value ?? null : null);
      setResults(resultsRes.status === 'fulfilled' ? asList(resultsRes.value) : []);
      setExams(examsRes.status === 'fulfilled' ? asList(examsRes.value) : []);
    };
    load();
    return () => { cancelled = true; };
  }, [studentId, selectedChild?.batch]);

  const examsById = useMemo(() => new Map(exams.map((exam) => [String(exam.id), exam])), [exams]);
  const attendancePct = percentage(attendance?.percentage ?? attendance?.attendance_percentage);
  const totalPresent = attendance?.present ?? attendance?.present_sessions ?? attendance?.attended;
  const totalSessions = attendance?.total_sessions ?? attendance?.total ?? attendance?.total_classes;
  const fee = selectedChild?.fee_summary || {};
  const paidFee = numberOrNull(fee.total_paid ?? selectedChild?.total_paid ?? selectedChild?.fees_paid);
  const pendingFee = numberOrNull(fee.pending_balance ?? selectedChild?.pending_balance ?? selectedChild?.outstanding_balance);
  const nextDueDate = fee.next_due_date || selectedChild?.next_due_date;
  const latestResult = [...results].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))[0];
  const latestExam = latestResult ? examsById.get(String(latestResult.exam)) : null;
  const latestScore = latestResult
    ? `${latestResult.marks_obtained}${latestExam?.total_marks ? ` / ${latestExam.total_marks}` : ''}`
    : 'No exam scores recorded yet';
  const remarkRows = results.slice(0, 5);

  const parentName = [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.full_name || user?.username || 'Parent';
  const childLabel = childName(selectedChild);

  return (
    <Box>
      <Box sx={{ mb: 3 }}>
        <Typography variant="h4" sx={{ fontWeight: 800 }}>Parent Monitoring Portal</Typography>
        <Typography color="text.secondary">
          Parent Guardian: {parentName} | Child: {childLabel}{courseName(selectedChild) !== 'No course assigned' ? ` (${courseName(selectedChild)}${batchName(selectedChild) !== 'No batch assigned' ? ` · ${batchName(selectedChild)}` : ''})` : ''}
        </Typography>
      </Box>

      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {children.length > 1 && (
        <Box sx={{ mb: 2, display: 'flex', gap: 1, flexWrap: 'wrap' }}>
          {children.map((child, index) => (
            <Chip key={childId(child) || index} label={childName(child)} color={childId(child) === studentId ? 'primary' : 'default'} onClick={() => setSelectedChild(child)} />
          ))}
        </Box>
      )}
      {!loading && !selectedChild && !error && <Alert severity="info" sx={{ mb: 2 }}>No child student profiles found.</Alert>}

      <Grid container spacing={2.5} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card><CardContent>
            <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Overall Attendance</Typography>
            <Typography variant="h4" sx={{ fontWeight: 800 }}>{attendancePct === null || Number.isNaN(attendancePct) ? 'No attendance recorded' : `${attendancePct.toFixed(1)}%`}</Typography>
            <Typography variant="caption" color="text.secondary">{totalSessions ? `Present ${totalPresent ?? 0} / ${totalSessions}` : 'No sessions recorded'}</Typography>
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card><CardContent>
            <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Latest Test Score</Typography>
            <Typography variant="h4" sx={{ fontWeight: 800 }}>{latestScore}</Typography>
            <Typography variant="caption" color="text.secondary">{latestResult ? (latestResult.grade || 'Recorded result') : 'No graded results'}</Typography>
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card><CardContent>
            <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Paid Fee Total</Typography>
            <Typography variant="h4" sx={{ fontWeight: 800 }}>{paidFee === null ? 'No fee information' : money(paidFee)}</Typography>
            <Typography variant="caption" color="text.secondary">Real recorded payments</Typography>
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card><CardContent>
            <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Upcoming Dues</Typography>
            <Typography variant="h4" sx={{ fontWeight: 800 }}>{pendingFee === null ? 'No fee information' : money(pendingFee)}</Typography>
            <Typography variant="caption" color="warning.main">{pendingFee === 0 ? 'No pending dues' : (nextDueDate ? `Due on ${nextDueDate}` : 'Next installment')}</Typography>
          </CardContent></Card>
        </Grid>
      </Grid>

      <Card sx={{ p: 2.5, mb: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>Teacher Remarks &amp; Subject Performance</Typography>
        {remarkRows.length === 0 ? <Typography color="text.secondary">No teacher remarks or subject results recorded yet.</Typography> : (
          <Table>
            <TableHead><TableRow><TableCell>Subject</TableCell><TableCell>Exam</TableCell><TableCell>Latest Test Score</TableCell><TableCell>Remark</TableCell></TableRow></TableHead>
            <TableBody>
              {remarkRows.map((result) => {
                const exam = examsById.get(String(result.exam));
                return (
                  <TableRow key={result.id}>
                    <TableCell>{exam?.subject_title || exam?.subject?.title || 'No subject recorded'}</TableCell>
                    <TableCell>{exam?.title || 'No exam recorded'}</TableCell>
                    <TableCell>{result.marks_obtained}{exam?.total_marks ? ` / ${exam.total_marks}` : ''}</TableCell>
                    <TableCell>{result.remarks || 'No remark recorded'}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Card>
    </Box>
  );
};

function numberOrNull(value) {
  if (value === null || value === undefined || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}
