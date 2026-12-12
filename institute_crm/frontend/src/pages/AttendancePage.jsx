import React, { useEffect, useMemo, useState } from 'react';
import { Alert, Box, Card, Checkbox, CircularProgress, FormControlLabel, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useAuth, ROLES } from '../context/AuthContext';
import api, { unwrapList } from '../services/api';
import { apiErrorMessage } from '../services/apiErrors';
import { PageHeader } from './PageLayout';

const formatDate = (value) => {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString(undefined, { dateStyle: 'medium' });
};

export const AttendancePage = () => {
  const { user } = useAuth();
  const isStudent = user?.role_code === ROLES.STUDENT;
  const userId = user?.id || user?.pk || '';
  const [records, setRecords] = useState([]);
  const [summary, setSummary] = useState(null);
  const [registrationNumbers, setRegistrationNumbers] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [summaryError, setSummaryError] = useState('');

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError('');
      setSummaryError('');
      const params = isStudent && userId ? { student_id: userId } : undefined;
      try {
        const res = await api.get('/academics/attendances/', { params });
        if (!cancelled) setRecords(unwrapList(res));
      } catch (err) {
        if (!cancelled) {
          setRecords([]);
          setError(apiErrorMessage(err, ['detail'], 'Could not load attendance records.'));
        }
      }

      try {
        const res = await api.get('/academics/attendances/summary/', { params });
        if (!cancelled) setSummary(res?.data ?? res ?? null);
      } catch (err) {
        if (!cancelled) setSummaryError(apiErrorMessage(err, ['detail'], 'Could not load attendance summary.'));
      }

      try {
        const res = await api.get('/profiles/students/');
        const list = unwrapList(res);
        if (!cancelled) {
          setRegistrationNumbers(Object.fromEntries(list.map((profile) => [
            String(profile.user || profile.user_detail?.id || ''), profile.reg_no || profile.enrollment_number || '',
          ])));
        }
      } catch {
        if (!cancelled) setRegistrationNumbers({});
      }

      if (!cancelled) setLoading(false);
    };
    load();
    return () => { cancelled = true; };
  }, [isStudent, userId]);

  const regNo = useMemo(() => registrationNumbers[String(userId)] || '', [registrationNumbers, userId]);
  const percentage = numberOrNull(summary?.percentage ?? summary?.attendance_percentage);
  const ownRegNo = isStudent ? regNo : '';

  return (
    <Box>
      <PageHeader title="Attendance" subtitle="Real attendance records from your classes and cohorts." />
      <Card sx={{ p: 2.5 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 2 }}>Attendance records</Typography>
        {summaryError && <Alert severity="error" sx={{ mb: 2 }}>{summaryError}</Alert>}
        {percentage !== null && <Alert severity="info" sx={{ mb: 2 }}>Attendance percentage: {percentage.toFixed(1)}%</Alert>}
        {loading ? <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}><CircularProgress /></Box> : error ? (
          <Alert severity="error">{error}</Alert>
        ) : records.length === 0 ? <Alert severity="info">No attendance records recorded yet.</Alert> : (
          <Table>
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>REG NO</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Student</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Subject</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Date</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Present</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {records.map((record) => {
                const registration = registrationNumbers[String(record.student || '')] || (record.student === userId ? ownRegNo : '');
                return (
                  <TableRow key={record.id}>
                    <TableCell>{registration || '—'}</TableCell>
                    <TableCell>{record.student_name || (record.student === userId ? [user?.first_name, user?.last_name].filter(Boolean).join(' ') : '') || '—'}</TableCell>
                    <TableCell>{record.subject_title || '—'}</TableCell>
                    <TableCell>{formatDate(record.lecture_date)}</TableCell>
                    <TableCell>
                      <FormControlLabel
                        control={<Checkbox checked={record.status === 'PRESENT'} disabled readOnly />}
                        label={record.status || '—'}
                      />
                    </TableCell>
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
