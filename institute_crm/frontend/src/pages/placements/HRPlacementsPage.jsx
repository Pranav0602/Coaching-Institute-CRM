import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogTitle, FormControl, Grid, InputLabel, MenuItem, Select, Stack,
  Tab, Tabs, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Add, Campaign, Refresh } from '@mui/icons-material';
import { PageHeader, MetricCards } from '../PageLayout';
import placementsApi from '../../services/placements';

const JOB_TYPES = ['FULL_TIME', 'INTERNSHIP', 'APPRENTICESHIP'];
const WORK_MODES = ['ONSITE', 'HYBRID', 'REMOTE'];
const STATUSES = ['DRAFT', 'OPEN', 'CLOSED', 'COMPLETED', 'CANCELLED'];
const APP_STATUSES = ['INTERESTED', 'APPLIED', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'SELECTED', 'OFFER_ACCEPTED', 'REJECTED', 'WITHDRAWN'];

const emptyOffer = {
  company_name: '', job_title: '', job_type: 'FULL_TIME', location: '', work_mode: 'ONSITE',
  package_ctc: '', stipend: '', description: '', skills_required: '', application_deadline: '',
  drive_date: '', external_apply_url: '', status: 'DRAFT', min_attendance_pct: '', notes: '',
  target_courses: [], target_batches: [],
};

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : '—');
const statusColor = (s) => ({
  OPEN: 'success', DRAFT: 'default', CLOSED: 'warning', COMPLETED: 'info', CANCELLED: 'error',
  APPLIED: 'primary', SHORTLISTED: 'info', INTERVIEW_SCHEDULED: 'warning', SELECTED: 'success',
  OFFER_ACCEPTED: 'success', REJECTED: 'error', WITHDRAWN: 'default', INTERESTED: 'info',
}[s] || 'default');

export const HRPlacementsPage = () => {
  const [tab, setTab] = useState(0);
  const [offers, setOffers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [metrics, setMetrics] = useState(null);

  const [courses, setCourses] = useState([]);
  const [batches, setBatches] = useState([]);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyOffer);
  const [saving, setSaving] = useState(false);

  const [applicants, setApplicants] = useState([]);
  const [applicantOffer, setApplicantOffer] = useState(null);
  const [eligibleCount, setEligibleCount] = useState(0);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const [list, m, c, b] = await Promise.all([
        placementsApi.listOffers(),
        placementsApi.analytics().catch(() => null),
        placementsApi.courses().catch(() => []),
        placementsApi.batches().catch(() => []),
      ]);
      setOffers(list);
      setMetrics(m);
      setCourses(c || []);
      setBatches(b || []);
    } catch (e) {
      setError(e?.message || 'Could not load job offers.');
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const openCreate = () => { setEditing(null); setForm(emptyOffer); setDialogOpen(true); };
  const openEdit = (o) => {
    setEditing(o);
    setForm({
      ...emptyOffer, ...o,
      package_ctc: o.package_ctc ?? '', stipend: o.stipend ?? '',
      skills_required: Array.isArray(o.skills_required) ? o.skills_required.join(', ') : (o.skills_required || ''),
      application_deadline: o.application_deadline ? o.application_deadline.slice(0, 16) : '',
      drive_date: o.drive_date ? o.drive_date.slice(0, 16) : '',
      min_attendance_pct: o.min_attendance_pct ?? '',
      target_courses: o.target_courses || [], target_batches: o.target_batches || [],
    });
    setDialogOpen(true);
  };

  const saveOffer = async () => {
    setSaving(true); setError(null);
    try {
      const payload = {
        ...form,
        package_ctc: form.package_ctc === '' ? null : Number(form.package_ctc),
        stipend: form.stipend === '' ? null : Number(form.stipend),
        min_attendance_pct: form.min_attendance_pct === '' ? null : Number(form.min_attendance_pct),
        application_deadline: form.application_deadline ? new Date(form.application_deadline).toISOString() : null,
        drive_date: form.drive_date ? new Date(form.drive_date).toISOString() : null,
        skills_required: typeof form.skills_required === 'string'
          ? form.skills_required.split(',').map((s) => s.trim()).filter(Boolean) : (form.skills_required || []),
        external_apply_url: form.external_apply_url || null,
      };
      if (editing) await placementsApi.updateOffer(editing.id, payload);
      else await placementsApi.createOffer(payload);
      setDialogOpen(false);
      await load();
    } catch (e) {
      setError(e?.message || e?.detail || 'Could not save job offer.');
    } finally { setSaving(false); }
  };

  const setStatus = async (o, status) => { await placementsApi.setOfferStatus(o.id, status); await load(); };
  const removeOffer = async (o) => { if (window.confirm(`Delete offer "${o.job_title}"?`)) { await placementsApi.deleteOffer(o.id); await load(); } };

  const viewApplicants = async (o) => {
    setApplicantOffer(o);
    setTab(1);
    const [apps, elig] = await Promise.all([
      placementsApi.applicants(o.id).catch(() => []),
      placementsApi.eligibleStudents(o.id).catch(() => []),
    ]);
    setApplicants(apps);
    setEligibleCount(Array.isArray(elig) ? elig.length : 0);
  };

  const updateAppStatus = async (app, status) => {
    await placementsApi.setApplicationStatus(app.id, { status });
    if (applicantOffer) await viewApplicants(applicantOffer);
    await load();
  };

  const updateAppInterview = async (app, value) => {
    await placementsApi.setApplicationStatus(app.id, { status: app.status, interview_date: value ? new Date(value).toISOString() : null });
    if (applicantOffer) await viewApplicants(applicantOffer);
  };

  const sendAlert = async (o) => {
    await placementsApi.sendAlertForOffer(o.id, {});
    window.alert('Placement alert sent to targeted batches.');
  };

  const metricItems = [
    { label: 'Open Offers', value: metrics?.open_offers ?? offers.filter((o) => o.status === 'OPEN').length },
    { label: 'Total Applications', value: metrics?.total_applications ?? 0 },
    { label: 'Interviews Scheduled', value: metrics?.interviews_scheduled ?? 0 },
    { label: 'Placed Students', value: metrics?.placed_students ?? 0 },
  ];

  return (
    <Box>
      <PageHeader title="Job Offers & Placements" subtitle="Create, manage and track placement offers." />
      <MetricCards items={metricItems} />
      <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
        <Button variant="contained" startIcon={<Add />} onClick={openCreate}>Post Job Offer</Button>
        <Button variant="outlined" startIcon={<Refresh />} onClick={load}>Refresh</Button>
      </Stack>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Job Offers" />
        <Tab label="Applicants" />
      </Tabs>

      {tab === 0 && (loading ? <CircularProgress /> : (
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>Company</TableCell><TableCell>Role</TableCell><TableCell>Type</TableCell>
            <TableCell>Status</TableCell><TableCell>Deadline</TableCell><TableCell>Applicants</TableCell>
            <TableCell>Eligible</TableCell><TableCell>Actions</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {offers.length === 0 ? <TableRow><TableCell colSpan={8} align="center"><Typography color="text.secondary" sx={{ py: 3 }}>No job offers yet.</Typography></TableCell></TableRow>
              : offers.map((o) => (
                <TableRow key={o.id} hover>
                  <TableCell>{o.company_name}</TableCell>
                  <TableCell>{o.job_title}</TableCell>
                  <TableCell>{(o.job_type || '').replace(/_/g, ' ')}</TableCell>
                  <TableCell><Chip size="small" label={o.status} color={statusColor(o.status)} /></TableCell>
                  <TableCell>{fmtDate(o.application_deadline)}</TableCell>
                  <TableCell>{o.applicants_count ?? 0}</TableCell>
                  <TableCell>{o.eligible_students_count ?? '—'}</TableCell>
                  <TableCell>
                    <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                      <Button size="small" onClick={() => openEdit(o)}>Edit</Button>
                      <Button size="small" onClick={() => viewApplicants(o)}>Applicants</Button>
                      <Button size="small" startIcon={<Campaign />} onClick={() => sendAlert(o)}>Send Alert</Button>
                      {o.status !== 'OPEN' && <Button size="small" onClick={() => setStatus(o, 'OPEN')}>Open</Button>}
                      {o.status === 'OPEN' && <Button size="small" onClick={() => setStatus(o, 'CLOSED')}>Close</Button>}
                      <Button size="small" color="error" onClick={() => removeOffer(o)}>Delete</Button>
                    </Stack>
                  </TableCell>
                </TableRow>
              ))}
          </TableBody>
        </Table>
      ))}

      {tab === 1 && (
        <Box>
          <Typography variant="subtitle1" sx={{ mb: 1 }}>
            {applicantOffer ? `${applicantOffer.company_name} — ${applicantOffer.job_title}` : 'Select an offer'}
            {applicantOffer && ` · ${eligibleCount} eligible student(s)`}
          </Typography>
          <Table size="small">
            <TableHead><TableRow>
              <TableCell>Student</TableCell><TableCell>Reg No</TableCell><TableCell>Batch</TableCell>
              <TableCell>Attendance</TableCell><TableCell>Status</TableCell><TableCell>Interview</TableCell>
              <TableCell>HR Notes</TableCell><TableCell>Update stage</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {applicants.length === 0 ? <TableRow><TableCell colSpan={8} align="center"><Typography color="text.secondary" sx={{ py: 3 }}>No applicants.</Typography></TableCell></TableRow>
                : applicants.map((a) => (
                  <TableRow key={a.id} hover>
                    <TableCell>{a.student_name}</TableCell>
                    <TableCell>{a.student_reg_no}</TableCell>
                    <TableCell>{a.batch_name || '—'}</TableCell>
                    <TableCell>{a.attendance_pct != null ? `${a.attendance_pct}%` : '—'}</TableCell>
                    <TableCell><Chip size="small" label={a.status} color={statusColor(a.status)} /></TableCell>
                    <TableCell>
                      <TextField type="datetime-local" size="small" value={a.interview_date ? a.interview_date.slice(0, 16) : ''}
                        onChange={(e) => updateAppInterview(a, e.target.value)} InputLabelProps={{ shrink: true }} />
                    </TableCell>
                    <TableCell>{a.hr_notes || '—'}</TableCell>
                    <TableCell>
                      <FormControl size="small" sx={{ minWidth: 150 }}>
                        <InputLabel>Stage</InputLabel>
                        <Select label="Stage" value={a.status} onChange={(e) => updateAppStatus(a, e.target.value)}>
                          {APP_STATUSES.map((s) => <MenuItem key={s} value={s}>{s.replace(/_/g, ' ')}</MenuItem>)}
                        </Select>
                      </FormControl>
                    </TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
        </Box>
      )}

      {/* Create / edit dialog */}
      <Dialog open={dialogOpen} onClose={() => !saving && setDialogOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>{editing ? 'Edit Job Offer' : 'Post Job Offer'}</DialogTitle>
        <DialogContent>
          <Grid container spacing={2} sx={{ mt: 0.5 }}>
            <Grid item xs={12} sm={6}><TextField fullWidth label="Company name" value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} /></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth label="Job title" value={form.job_title} onChange={(e) => setForm({ ...form, job_title: e.target.value })} /></Grid>
            <Grid item xs={12} sm={4}><FormControl fullWidth><InputLabel>Job type</InputLabel><Select label="Job type" value={form.job_type} onChange={(e) => setForm({ ...form, job_type: e.target.value })}>{JOB_TYPES.map((t) => <MenuItem key={t} value={t}>{t.replace(/_/g, ' ')}</MenuItem>)}</Select></FormControl></Grid>
            <Grid item xs={12} sm={4}><FormControl fullWidth><InputLabel>Work mode</InputLabel><Select label="Work mode" value={form.work_mode} onChange={(e) => setForm({ ...form, work_mode: e.target.value })}>{WORK_MODES.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}</Select></FormControl></Grid>
            <Grid item xs={12} sm={4}><FormControl fullWidth><InputLabel>Status</InputLabel><Select label="Status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>{STATUSES.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}</Select></FormControl></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth label="Location" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} /></Grid>
            <Grid item xs={12} sm={3}><TextField fullWidth type="number" label="Package CTC" value={form.package_ctc} onChange={(e) => setForm({ ...form, package_ctc: e.target.value })} /></Grid>
            <Grid item xs={12} sm={3}><TextField fullWidth type="number" label="Stipend" value={form.stipend} onChange={(e) => setForm({ ...form, stipend: e.target.value })} /></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth label="Skills required (comma separated)" value={form.skills_required} onChange={(e) => setForm({ ...form, skills_required: e.target.value })} /></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth type="number" label="Min attendance %" value={form.min_attendance_pct} onChange={(e) => setForm({ ...form, min_attendance_pct: e.target.value })} /></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth type="datetime-local" label="Application deadline" value={form.application_deadline || ''} onChange={(e) => setForm({ ...form, application_deadline: e.target.value })} InputLabelProps={{ shrink: true }} /></Grid>
            <Grid item xs={12} sm={6}><TextField fullWidth type="datetime-local" label="Drive date" value={form.drive_date || ''} onChange={(e) => setForm({ ...form, drive_date: e.target.value })} InputLabelProps={{ shrink: true }} /></Grid>
            <Grid item xs={12}><TextField fullWidth label="External apply URL" value={form.external_apply_url || ''} onChange={(e) => setForm({ ...form, external_apply_url: e.target.value })} /></Grid>
            <Grid item xs={12}><TextField fullWidth multiline minRows={2} label="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Grid>
            <Grid item xs={12} sm={6}>
              <FormControl fullWidth><InputLabel>Target courses</InputLabel>
                <Select multiple label="Target courses" value={form.target_courses} onChange={(e) => setForm({ ...form, target_courses: e.target.value })}
                  renderValue={(sel) => sel.map((id) => courses.find((c) => c.id === id)?.title || id).join(', ')}>
                  {courses.map((c) => <MenuItem key={c.id} value={c.id}>{c.title}</MenuItem>)}
                </Select></FormControl>
            </Grid>
            <Grid item xs={12} sm={6}>
              <FormControl fullWidth><InputLabel>Target batches</InputLabel>
                <Select multiple label="Target batches" value={form.target_batches} onChange={(e) => setForm({ ...form, target_batches: e.target.value })}
                  renderValue={(sel) => sel.map((id) => batches.find((b) => b.id === id)?.name || id).join(', ')}>
                  {batches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
                </Select></FormControl>
            </Grid>
            <Grid item xs={12}><TextField fullWidth multiline minRows={2} label="Notes" value={form.notes || ''} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Grid>
          </Grid>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)} disabled={saving}>Cancel</Button>
          <Button variant="contained" onClick={saveOffer} disabled={saving}>{saving ? 'Saving…' : 'Save'}</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default HRPlacementsPage;

