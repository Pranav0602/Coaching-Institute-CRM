import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Grid, MenuItem, Stack, TextField, Typography,
} from '@mui/material';
import api from '../../services/api';
import { useAuth, ROLES } from '../../context/AuthContext';

const EMPTY_FORM = {
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  secondary_phone: '',
  softwares: '',
  dob: '',
  gender: 'MALE',
  branch: '',
  course: '',
  batch: '',
  reg_no: '',
  college_name: '',
  guardian_name: '',
  guardian_phone: '',
  guardian_relationship: '',
  agreed_fee: '',
  fee_notes: '',
  username: '',
  password: 'Welcome@123',
};

const errorMessage = (err) => {
  if (!err) return 'Could not add the student. Please try again.';
  if (typeof err === 'string') return err;
  if (err.detail) return err.detail;
  if (err.message) return err.message;
  const errors = err.errors || err;
  if (errors && typeof errors === 'object') {
    const first = Object.entries(errors).find(([, value]) => value);
    if (first) {
      const [field, value] = first;
      const text = Array.isArray(value) ? value[0] : value;
      return `${field.replace(/_/g, ' ')}: ${text}`;
    }
  }
  return 'Could not add the student. Please check the details and try again.';
};

export const AddStudentModal = ({
  open, onClose, onCreated, branches = [], courses = [], batches = [], defaultBranchId = '',
}) => {
  const { user } = useAuth();
  const isReceptionDesk = [ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR].includes(user?.role_code);
  const lockedBranchId = isReceptionDesk ? (user?.branch || defaultBranchId || '') : (defaultBranchId || '');
  const [form, setForm] = useState(EMPTY_FORM);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  // Installment plan (atomic with admission)
  const [numInstallments, setNumInstallments] = useState('1');
  const [installmentRows, setInstallmentRows] = useState([{ due_date: '', amount: '' }]);

  useEffect(() => {
    if (open) {
      setForm({ ...EMPTY_FORM, branch: lockedBranchId });
      setError(null);
      setSubmitting(false);
      setNumInstallments('1');
      setInstallmentRows([{ due_date: '', amount: '' }]);
    }
  }, [open, lockedBranchId]);

  const setField = (name) => (event) => {
    setForm((prev) => ({ ...prev, [name]: event.target.value }));
  };

  const agreedFeeNum = Number(form.agreed_fee || 0);
  const scheduledSum = installmentRows.reduce((sum, r) => sum + Number(r.amount || 0), 0);
  const scheduleBalanced = Math.abs(scheduledSum - agreedFeeNum) < 0.005;

  const setInstallmentCount = (count) => {
    const n = Math.max(1, Number(count) || 1);
    setNumInstallments(String(n));
    setInstallmentRows((prev) => {
      const rows = [...prev];
      while (rows.length < n) rows.push({ due_date: '', amount: '' });
      return rows.slice(0, n);
    });
  };

  const updateInstallmentRow = (idx, field) => (event) => {
    const value = event.target.value;
    setInstallmentRows((prev) => prev.map((r, i) => (i === idx ? { ...r, [field]: value } : r)));
  };

  const distributeEvenly = () => {
    const n = Math.max(1, Number(numInstallments) || 1);
    const totalCents = Math.round(agreedFeeNum * 100);
    const base = Math.floor(totalCents / n);
    const rows = Array.from({ length: n }, (_, i) => {
      const cents = base + (i < totalCents - base * n ? 1 : 0);
      return { due_date: installmentRows[i]?.due_date || '', amount: (cents / 100).toFixed(2) };
    });
    setInstallmentRows(rows);
  };

  const effectiveBranch = isReceptionDesk ? lockedBranchId : form.branch;
  const availableCourses = useMemo(() => courses, [courses]);
  const availableBatches = useMemo(
    () => batches.filter((b) => {
      if (effectiveBranch && b.branch && b.branch !== effectiveBranch) return false;
      if (form.course) return b.course === form.course;
      return true;
    }),
    [batches, effectiveBranch, form.course],
  );

  const handleSubmit = async () => {
    if (!form.first_name.trim()) {
      setError('First name is required.');
      return;
    }
    if (!form.email.trim()) {
      setError('Email is required.');
      return;
    }
    // installment plan validation (mirrors server rules)
    const rows = installmentRows.map((r) => ({ due_date: r.due_date, amount: Number(r.amount || 0) }));
    if (rows.some((r) => !r.due_date)) { setError('Every installment needs a due date.'); return; }
    if (rows.some((r) => !Number.isFinite(r.amount) || r.amount < 0)) { setError('Every installment needs a non-negative amount.'); return; }
    for (let i = 1; i < rows.length; i += 1) {
      if (new Date(rows[i].due_date) < new Date(rows[i - 1].due_date)) { setError('Installment due dates must be in order.'); return; }
    }
    if (Math.abs(scheduledSum - agreedFeeNum) >= 0.005) { setError(`Installment amounts total ${scheduledSum.toFixed(2)}; must equal agreed fee ${agreedFeeNum.toFixed(2)}.`); return; }
    setSubmitting(true);
    setError(null);
    try {
      const payload = Object.fromEntries(
        Object.entries({ ...form, branch: effectiveBranch || form.branch }).filter(([, value]) => value !== '' && value !== null && value !== undefined),
      );
      if (typeof payload.softwares === 'string') {
        payload.softwares = payload.softwares
          .split(/[,+]/)
          .map((item) => item.trim())
          .filter(Boolean);
      }
      if (payload.agreed_fee !== undefined) payload.agreed_fee = Number(payload.agreed_fee || 0);
      payload.num_installments = Number(numInstallments || 1);
      payload.installments = rows;
      const res = await api.post('/accounts/users/create-student/', payload);
      const data = res?.data ?? res;
      onCreated?.(data);
      onClose?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ fontWeight: 800 }}>Add New Student</DialogTitle>
      <DialogContent dividers>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Basic details
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={6}><TextField label="First Name" fullWidth required value={form.first_name} onChange={setField('first_name')} /></Grid>
          <Grid item xs={12} sm={6}><TextField label="Last Name" fullWidth value={form.last_name} onChange={setField('last_name')} /></Grid>
          <Grid item xs={12} sm={6}><TextField label="Email" type="email" fullWidth required value={form.email} onChange={setField('email')} /></Grid>
          <Grid item xs={12} sm={6}><TextField label="Phone Number" fullWidth value={form.phone} onChange={setField('phone')} /></Grid>
          <Grid item xs={12} sm={6}><TextField label="Alternate Mobile Number" fullWidth value={form.secondary_phone} onChange={setField('secondary_phone')} /></Grid>
          <Grid item xs={12} sm={6}>
            <TextField label="Date of Birth" type="date" fullWidth InputLabelProps={{ shrink: true }} value={form.dob} onChange={setField('dob')} />
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField select label="Gender" fullWidth value={form.gender} onChange={setField('gender')}>
              <MenuItem value="MALE">Male</MenuItem>
              <MenuItem value="FEMALE">Female</MenuItem>
              <MenuItem value="OTHER">Other</MenuItem>
            </TextField>
          </Grid>
        </Grid>

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Academic &amp; enrollment
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={6}>
            <TextField
              select
              label="Enrolled Branch"
              fullWidth
              value={effectiveBranch}
              onChange={setField('branch')}
              disabled={isReceptionDesk}
              helperText={isReceptionDesk ? 'Assigned to your branch' : undefined}
            >
              {!isReceptionDesk && <MenuItem value="">— Select branch —</MenuItem>}
              {branches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField
              select
              label="Target Course"
              fullWidth
              value={form.course}
              onChange={(e) => setForm((prev) => ({ ...prev, course: e.target.value, batch: '' }))}
            >
              <MenuItem value="">— Assign later —</MenuItem>
              {availableCourses.map((c) => <MenuItem key={c.id} value={c.id}>{c.title} ({c.code})</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField
              select
              label="Batch Assignment"
              fullWidth
              value={form.batch}
              onChange={setField('batch')}
              helperText={form.course ? 'Optional — assign the cohort now or later.' : 'Choose a course first to narrow batches.'}
            >
              <MenuItem value="">— Assign later —</MenuItem>
              {availableBatches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField label="REG NO" fullWidth value={form.reg_no} onChange={setField('reg_no')} helperText="Leave blank to auto-generate." />
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField label="College Name" fullWidth value={form.college_name} onChange={setField('college_name')} helperText="Optional. The student's college." />
          </Grid>
          <Grid item xs={12}>
            <TextField
              label="Softwares"
              fullWidth
              value={form.softwares}
              onChange={setField('softwares')}
              helperText="Software(s) for this course enrolment, separated by commas or + (e.g. AutoCAD, SolidWorks)."
            />
          </Grid>
        </Grid>

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Parent / guardian
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={4}><TextField label="Guardian Name" fullWidth value={form.guardian_name} onChange={setField('guardian_name')} /></Grid>
          <Grid item xs={12} sm={4}><TextField label="Guardian Contact" fullWidth value={form.guardian_phone} onChange={setField('guardian_phone')} /></Grid>
          <Grid item xs={12} sm={4}>
            <TextField select label="Relationship" fullWidth value={form.guardian_relationship} onChange={setField('guardian_relationship')}>
              <MenuItem value="">—</MenuItem>
              <MenuItem value="FATHER">Father</MenuItem>
              <MenuItem value="MOTHER">Mother</MenuItem>
              <MenuItem value="GUARDIAN">Guardian</MenuItem>
              <MenuItem value="OTHER">Other</MenuItem>
            </TextField>
          </Grid>
        </Grid>

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Fee terms (INR)
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={6}>
            <TextField label="Agreed Fee (₹)" type="number" fullWidth value={form.agreed_fee} onChange={setField('agreed_fee')} />
          </Grid>
          <Grid item xs={12}>
            <TextField label="Fee Notes / Conditions" fullWidth value={form.fee_notes} onChange={setField('fee_notes')} helperText="Optional rationale for custom fees or payment conditions." />
          </Grid>
        </Grid>

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Installment plan
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 1, alignItems: 'center' }}>
          <Grid item xs={12} sm={4}>
            <TextField
              label="Number of installments"
              type="number"
              fullWidth
              value={numInstallments}
              onChange={(e) => setInstallmentCount(e.target.value)}
              inputProps={{ min: 1, step: 1 }}
              helperText="1 = single payment; any custom count."
            />
          </Grid>
          <Grid item xs={12} sm={4}>
            <Button size="small" variant="outlined" onClick={distributeEvenly}>Distribute evenly</Button>
          </Grid>
          <Grid item xs={12} sm={4}>
            <Typography variant="caption" color={scheduleBalanced ? 'success.main' : 'error.main'}>
              Scheduled ₹{scheduledSum.toFixed(2)} / ₹{agreedFeeNum.toFixed(2)}
            </Typography>
          </Grid>
        </Grid>
        {installmentRows.map((row, idx) => (
          <Grid container spacing={2} sx={{ mb: 1 }} key={idx}>
            <Grid item xs={12} sm={2}>
              <TextField label={`#${idx + 1}`} fullWidth disabled value={idx + 1} />
            </Grid>
            <Grid item xs={12} sm={5}>
              <TextField label="Due date" type="date" fullWidth value={row.due_date} onChange={updateInstallmentRow(idx, 'due_date')} InputLabelProps={{ shrink: true }} />
            </Grid>
            <Grid item xs={12} sm={5}>
              <TextField label="Amount (₹)" type="number" fullWidth value={row.amount} onChange={updateInstallmentRow(idx, 'amount')} inputProps={{ min: 0, step: '0.01' }} />
            </Grid>
          </Grid>
        ))}

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>
          Initial system access
        </Typography>
        <Grid container spacing={2} sx={{ mt: 0.5 }}>
          <Grid item xs={12} sm={6}><TextField label="Username" fullWidth value={form.username} onChange={setField('username')} helperText="Leave blank to auto-generate." /></Grid>
          <Grid item xs={12} sm={6}><TextField label="Temporary Password" fullWidth value={form.password} onChange={setField('password')} /></Grid>
        </Grid>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose} disabled={submitting}>Cancel</Button>
        <Button variant="contained" onClick={handleSubmit} disabled={submitting} startIcon={submitting ? <CircularProgress size={16} color="inherit" /> : null}>
          {submitting ? 'Creating…' : 'Create Student'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
