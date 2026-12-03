import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Grid, MenuItem, Paper, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import api from '../../services/api';
import { useAuth, ROLES } from '../../context/AuthContext';
import {
  INSTALLMENT_DURATIONS, DOWN_PAYMENT_MODES, buildSchedulePreview, remainingFee,
  numInstallmentsForDuration, todayStr,
} from './installmentSchedule';
import { CourseSoftwareSelector, softwareSelectionValid } from './CourseSoftwareSelector';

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
  // structured checkbox software + domain selection for checkbox-configured courses
  const [selectedSoftwares, setSelectedSoftwares] = useState([]);
  const [selectedDomains, setSelectedDomains] = useState([]);

  // ---- duration-driven installment scheduling + down payment ---------------
  const [installmentDuration, setInstallmentDuration] = useState('MONTHLY');
  const [firstPaymentDate, setFirstPaymentDate] = useState(todayStr());
  const [numInstallments, setNumInstallments] = useState(''); // blank = auto from duration
  const [downPayment, setDownPayment] = useState('0');
  const [downPaymentMode, setDownPaymentMode] = useState('CASH');
  const [downPaymentReference, setDownPaymentReference] = useState('');

  useEffect(() => {
    if (open) {
      setForm({ ...EMPTY_FORM, branch: lockedBranchId });
      setError(null);
      setSubmitting(false);
      setInstallmentDuration('MONTHLY');
      setFirstPaymentDate(todayStr());
      setNumInstallments('');
      setDownPayment('0');
      setDownPaymentMode('CASH');
      setDownPaymentReference('');
    }
  }, [open, lockedBranchId]);

  const setField = (name) => (event) => {
    setForm((prev) => ({ ...prev, [name]: event.target.value }));
  };

  const agreedFeeNum = Number(form.agreed_fee || 0);
  const downPaymentNum = Number(downPayment || 0);
  const remainingFeeNum = remainingFee(agreedFeeNum, downPaymentNum);
  const downPaymentValid = downPaymentNum >= 0 && downPaymentNum <= agreedFeeNum + 1e-9;

  // selected course tenure -> automatic installment count
  const selectedCourse = useMemo(
    () => courses.find((c) => String(c.id) === String(form.course)),
    [courses, form.course],
  );
  const softwareCheckbox = !!selectedCourse?.software_options?.length;
  const domainCheckbox = !!selectedCourse?.domain_options?.length;
  const checkboxSelection = softwareCheckbox || domainCheckbox;
  const softwareValid = softwareSelectionValid(selectedCourse, selectedSoftwares, selectedDomains);
  const durationMonths = selectedCourse?.duration_months || null;
  const autoCount = numInstallmentsForDuration(durationMonths, installmentDuration, 1);
  const effectiveCount = numInstallments !== '' ? Math.max(1, Number(numInstallments) || 1) : autoCount;

  const schedulePreview = useMemo(
    () => buildSchedulePreview({
      agreedFee: agreedFeeNum,
      downPayment: downPaymentNum,
      duration: installmentDuration,
      firstPaymentDate,
      numInstallments: effectiveCount,
      durationMonths,
    }),
    [agreedFeeNum, downPaymentNum, installmentDuration, firstPaymentDate, effectiveCount, durationMonths],
  );
  const scheduledSum = schedulePreview.reduce((s, r) => s + r.amount, 0);
  const scheduleBalanced = Math.abs(scheduledSum - remainingFeeNum) < 0.005;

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
    if (!form.first_name.trim()) { setError('First name is required.'); return; }
    if (!form.email.trim()) { setError('Email is required.'); return; }
    if (!downPaymentValid) { setError('Down payment must be between 0 and the agreed fee.'); return; }
    if (!firstPaymentDate) { setError('First payment date is required.'); return; }
    if (checkboxSelection && !softwareValid) {
      setError('Please select the required number of softwares' + (domainCheckbox ? ' and domains' : '') + ' before submitting.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const payload = Object.fromEntries(
        Object.entries({ ...form, branch: effectiveBranch || form.branch }).filter(([, value]) => value !== '' && value !== null && value !== undefined),
      );
      if (typeof payload.softwares === 'string') {
        payload.softwares = payload.softwares.split(/[,+]/).map((item) => item.trim()).filter(Boolean);
      }
      if (checkboxSelection) {
        if (softwareCheckbox) payload.softwares = selectedSoftwares;
        payload.domains = selectedDomains;
      }
      if (payload.agreed_fee !== undefined) payload.agreed_fee = Number(payload.agreed_fee || 0);
      // duration-driven schedule + down payment (backend recomputes + validates)
      payload.installment_duration = installmentDuration;
      payload.first_payment_date = firstPaymentDate;
      payload.down_payment = downPaymentNum;
      payload.down_payment_mode = downPaymentMode;
      if (downPaymentReference.trim()) payload.down_payment_reference = downPaymentReference.trim();
      if (numInstallments !== '') payload.num_installments = effectiveCount;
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

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Basic details</Typography>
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

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Academic &amp; enrollment</Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={6}>
            <TextField select label="Enrolled Branch" fullWidth value={effectiveBranch} onChange={setField('branch')} disabled={isReceptionDesk} helperText={isReceptionDesk ? 'Assigned to your branch' : undefined}>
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
              onChange={(e) => {
                setForm((prev) => ({ ...prev, course: e.target.value, batch: '', softwares: '' }));
                // Reset selected softwares whenever Target Course changes.
                setSelectedSoftwares([]);
                setSelectedDomains([]);
              }}
            >
              <MenuItem value="">— Assign later —</MenuItem>
              {availableCourses.map((c) => <MenuItem key={c.id} value={c.id}>{c.title} ({c.code})</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField select label="Batch Assignment" fullWidth value={form.batch} onChange={setField('batch')} helperText={form.course ? 'Optional — assign the cohort now or later.' : 'Choose a course first to narrow batches.'}>
              <MenuItem value="">— Assign later —</MenuItem>
              {availableBatches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={6}><TextField label="REG NO" fullWidth value={form.reg_no} onChange={setField('reg_no')} helperText="Leave blank to auto-generate." /></Grid>
          <Grid item xs={12} sm={6}><TextField label="College Name" fullWidth value={form.college_name} onChange={setField('college_name')} helperText="Optional. The student's college." /></Grid>
          <Grid item xs={12}>
            {checkboxSelection ? (
              <CourseSoftwareSelector
                course={selectedCourse}
                value={selectedSoftwares}
                onChange={setSelectedSoftwares}
                domains={selectedDomains}
                onDomainsChange={setSelectedDomains}
                showSoftware={softwareCheckbox}
              />
            ) : (
              <TextField label="Softwares" fullWidth value={form.softwares} onChange={setField('softwares')} helperText="Software(s) for this course enrolment, separated by commas or + (e.g. AutoCAD, SolidWorks)." />
            )}
          </Grid>
        </Grid>

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Parent / guardian</Typography>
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

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Fee terms (INR)</Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 2 }}>
          <Grid item xs={12} sm={6}>
            <TextField label="Agreed Fee (₹)" type="number" fullWidth value={form.agreed_fee} onChange={setField('agreed_fee')} />
          </Grid>
          <Grid item xs={12}><TextField label="Fee Notes / Conditions" fullWidth value={form.fee_notes} onChange={setField('fee_notes')} helperText="Optional rationale for custom fees or payment conditions." /></Grid>
        </Grid>

        {/* ---- Installment plan: duration + down payment + live preview ---- */}
        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Installment plan</Typography>
        <Grid container spacing={2} sx={{ mt: 0.5, mb: 1 }}>
          <Grid item xs={12} sm={4}>
            <TextField select label="Payment Duration / Interval" fullWidth value={installmentDuration} onChange={(e) => setInstallmentDuration(e.target.value)}>
              {INSTALLMENT_DURATIONS.map((d) => <MenuItem key={d.value} value={d.value}>{d.label}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={4}>
            <TextField label="First Payment / Down Payment Date" type="date" fullWidth InputLabelProps={{ shrink: true }} value={firstPaymentDate} onChange={(e) => setFirstPaymentDate(e.target.value)} />
          </Grid>
          <Grid item xs={12} sm={4}>
            <TextField label="Number of installments (optional)" type="number" fullWidth value={numInstallments} onChange={(e) => setNumInstallments(e.target.value)} inputProps={{ min: 1, step: 1 }} helperText={`Auto: ${autoCount} from course duration`} />
          </Grid>

          <Grid item xs={12} sm={4}>
            <TextField label="Down Payment (₹)" type="number" fullWidth value={downPayment} onChange={(e) => setDownPayment(e.target.value)} inputProps={{ min: 0, step: '0.01' }} error={!downPaymentValid} helperText={!downPaymentValid ? '0 ≤ down payment ≤ agreed fee' : 'Paid upfront; deducted from balance'} />
          </Grid>
          <Grid item xs={12} sm={4}>
            <TextField select label="Payment Mode" fullWidth value={downPaymentMode} onChange={(e) => setDownPaymentMode(e.target.value)} disabled={downPaymentNum <= 0}>
              {DOWN_PAYMENT_MODES.map((m) => <MenuItem key={m} value={m}>{m}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={4}>
            <TextField label="Reference Number" fullWidth value={downPaymentReference} onChange={(e) => setDownPaymentReference(e.target.value)} disabled={downPaymentNum <= 0} helperText="Optional, for down payment" />
          </Grid>
        </Grid>

        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ mb: 1.5 }}>
          <Typography variant="body2"><strong>Agreed / Total Fee:</strong> ₹{agreedFeeNum.toFixed(2)}</Typography>
          <Typography variant="body2"><strong>Down Payment:</strong> ₹{downPaymentNum.toFixed(2)}</Typography>
          <Typography variant="body2" color={scheduleBalanced ? 'success.main' : 'error.main'}><strong>Remaining / Pending Fee to Schedule:</strong> ₹{remainingFeeNum.toFixed(2)}</Typography>
        </Stack>

        {/* live schedule preview */}
        {schedulePreview.length > 0 ? (
          <TableContainer component={Paper} variant="outlined" sx={{ mb: 2, maxHeight: 260 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell>#</TableCell>
                  <TableCell>Auto-calculated due date</TableCell>
                  <TableCell align="right">Amount (₹)</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {schedulePreview.map((row) => (
                  <TableRow key={row.installment_number}>
                    <TableCell>{row.installment_number}</TableCell>
                    <TableCell>{row.due_date}</TableCell>
                    <TableCell align="right">{row.amount.toFixed(2)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        ) : (
          <Alert severity="info" sx={{ mb: 2 }}>
            {agreedFeeNum > 0 ? 'Full amount covered by down payment — no installments to schedule.' : 'Enter an agreed fee to preview the schedule.'}
          </Alert>
        )}

        <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700 }}>Initial system access</Typography>
        <Grid container spacing={2} sx={{ mt: 0.5 }}>
          <Grid item xs={12} sm={6}><TextField label="Username" fullWidth value={form.username} onChange={setField('username')} helperText="Leave blank to auto-generate." /></Grid>
          <Grid item xs={12} sm={6}>
            <Alert severity="info" sx={{ height: '100%', display: 'flex', alignItems: 'center' }}>
              A strong temporary password is generated securely on the server. It is emailed to the student, never shown here, and the student must set a new password on first sign-in.
            </Alert>
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose} disabled={submitting}>Cancel</Button>
        <Button variant="contained" onClick={handleSubmit} disabled={submitting || !downPaymentValid || (checkboxSelection && !softwareValid)} startIcon={submitting ? <CircularProgress size={16} color="inherit" /> : null}>
          {submitting ? 'Creating…' : 'Create Student'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
