import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Box, Typography, Grid, Button, Dialog,
  DialogTitle, DialogContent, DialogActions, TextField, MenuItem, Stack, CircularProgress,
  Snackbar, Alert, Paper, FormControl, FormControlLabel, FormLabel, Radio, RadioGroup
} from '@mui/material';
import Refresh from '@mui/icons-material/Refresh';
import CheckCircle from '@mui/icons-material/CheckCircle';
import api from '../services/api';
import { STAGE_COLORS } from '../constants/pipeline';
import { LeadCard } from '../components/leads/LeadCard';
import { CourseSoftwareSelector, softwareSelectionValid } from '../components/students/CourseSoftwareSelector';
import { useBranch } from '../context/BranchContext';
import {
  INSTALLMENT_DURATIONS, DOWN_PAYMENT_MODES, buildSchedulePreview, remainingFee, todayStr,
} from '../components/students/installmentSchedule';

const CONVERTIBLE_STAGES = ['Demo Attended', 'Admission Pending'];

export const LeadConversionPage = () => {
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(true);
  const [courses, setCourses] = useState([]);
  const [batches, setBatches] = useState([]);
  const [openConvert, setOpenConvert] = useState(false);
  const [selectedLead, setSelectedLead] = useState(null);
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });
  const [convertForm, setConvertForm] = useState({
    course_id: '', batch_id: '', agreed_fee: 50000,
    installment_duration: 'MONTHLY', first_payment_date: todayStr(),
    down_payment: 0, down_payment_mode: 'CASH', down_payment_reference: '',
    username_mode: 'default', username: '',
  });
  const [selectedSoftwares, setSelectedSoftwares] = useState([]);
  const [selectedDomains, setSelectedDomains] = useState([]);

  // Branch scope comes solely from the top-nav selection; no per-section branch filter.
  const { selectedBranchId, isSuperAdmin } = useBranch() || {};
  const leadsSeq = useRef(0);
  const coursesSeq = useRef(0);

  const formatLead = (l, stage) => ({
    id: l.id,
    name: l.name,
    phone: l.phone,
    email: l.email,
    course: l.course_title || l.target_course || 'General',
    course_id: l.course || '',
    course_code: l.course_code || '',
    batch: l.batch_name || 'Unassigned',
    batch_id: l.batch || '',
    batch_code: l.batch_code || '',
    branch: l.branch_name || '',
    stage,
    notes: l.notes,
    source: l.source,
  });

  const fetchLeads = useCallback(async () => {
    const seq = ++leadsSeq.current;
    if (isSuperAdmin && !selectedBranchId) { setLeads([]); setLoading(false); return; }
    setLoading(true);
    try {
      const leadParams = selectedBranchId ? { branch_id: selectedBranchId } : {};
      const queries = await Promise.all(CONVERTIBLE_STAGES.map(stage => api.get('/crm/leads/', { params: { stage, ...leadParams } })));
      if (seq !== leadsSeq.current) return;
      const combined = [];
      queries.forEach((res, i) => {
        const data = res.data || res;
        const list = Array.isArray(data) ? data : (data?.results || data?.data || []);
        combined.push(...list.map(l => formatLead(l, CONVERTIBLE_STAGES[i])));
      });
      setLeads(combined);
    } catch (err) {
      if (seq !== leadsSeq.current) return;
      console.warn('Failed to fetch convertible leads', err);
      setLeads([]);
    } finally {
      if (seq === leadsSeq.current) setLoading(false);
    }
  }, [selectedBranchId, isSuperAdmin]);

  const fetchCoursesAndBatches = useCallback(async () => {
    const seq = ++coursesSeq.current;
    try {
      const params = selectedBranchId ? { branch_id: selectedBranchId } : {};
      const [cRes, bRes] = await Promise.all([
        api.get('/academics/courses/', { params }),
        api.get('/academics/batches/', { params }),
      ]);
      if (seq !== coursesSeq.current) return;
      const cList = cRes.data?.results || cRes.data?.data || cRes.data || [];
      const bList = bRes.data?.results || bRes.data?.data || bRes.data || [];
      setCourses(Array.isArray(cList) ? cList : []);
      setBatches(Array.isArray(bList) ? bList : []);
    } catch {
      console.warn('Fallback course/batch selection');
    }
  }, [selectedBranchId]);

  useEffect(() => {
    // reset stale cross-branch state on branch switch
    setLeads([]);
    setCourses([]);
    setBatches([]);
    setOpenConvert(false);
    fetchCoursesAndBatches();
    fetchLeads();
  }, [fetchCoursesAndBatches, fetchLeads, selectedBranchId]);

  // duration-driven preview for conversion dialog
  const convertCourse = useMemo(() => courses.find(c => String(c.id) === String(convertForm.course_id)), [courses, convertForm.course_id]);
  const softwareCheckbox = !!convertCourse?.software_options?.length;
  const domainCheckbox = !!convertCourse?.domain_options?.length;
  const checkboxSelection = softwareCheckbox || domainCheckbox;
  const softwareValid = softwareSelectionValid(convertCourse, selectedSoftwares, selectedDomains);
  const schedulePreview = useMemo(() => buildSchedulePreview({
    agreedFee: Number(convertForm.agreed_fee || 0),
    downPayment: Number(convertForm.down_payment || 0),
    duration: convertForm.installment_duration,
    firstPaymentDate: convertForm.first_payment_date,
    numInstallments: null,
    durationMonths: convertCourse?.duration_months || null,
  }), [convertForm, convertCourse]);

  const handleConvertLead = async () => {
    try {
      if (selectedLead) {
        if (convertForm.username_mode === 'custom') {
          const customUsername = convertForm.username.trim();
          if (!customUsername) throw new Error('Enter a username.');
          if (customUsername.length > 150) throw new Error('Username must be 150 characters or fewer.');
          if (!/^[\p{L}\p{N}\p{M}_@.+-]+$/u.test(customUsername)) throw new Error('Use letters, numbers, and @ . + - _ only; no spaces.');
        }
        const payload = {
          course_id: convertForm.course_id,
          batch_id: convertForm.batch_id,
          agreed_fee: Number(convertForm.agreed_fee || 0),
          installment_duration: convertForm.installment_duration,
          first_payment_date: convertForm.first_payment_date,
          down_payment: Number(convertForm.down_payment || 0),
          down_payment_mode: convertForm.down_payment_mode,
          username_mode: convertForm.username_mode,
          username: convertForm.username_mode === 'custom' ? convertForm.username.trim() : '',
        };
        if (convertForm.down_payment_reference.trim()) payload.down_payment_reference = convertForm.down_payment_reference.trim();
        if (checkboxSelection) {
          payload.softwares = selectedSoftwares;
          payload.domains = selectedDomains;
        }
        await api.post(`/crm/leads/${selectedLead.id}/convert/`, payload);
      }
    } catch (e) {
      setToast({ open: true, message: e?.message || 'Conversion failed', severity: 'error' });
      return;
    }
    setLeads(prev => prev.filter(l => l.id !== selectedLead.id));
    setOpenConvert(false);
    setToast({ open: true, message: `Student account created for ${selectedLead.name}!`, severity: 'success' });
  };

  return (
    <Box>
      <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Lead Conversion</Typography>
          <Typography color="text.secondary">Leads ready for admission — pick course, batch, and fee to create the student account</Typography>
        </Box>
        <Button variant="outlined" startIcon={<Refresh />} onClick={fetchLeads} disabled={loading}>Refresh</Button>
      </Box>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box>
      ) : leads.length === 0 ? (
        <Paper sx={{ p: 6, textAlign: 'center', borderRadius: 3 }}>
          <CheckCircle sx={{ fontSize: 48, color: 'text.disabled', mb: 1 }} />
          <Typography variant="h6" sx={{ fontWeight: 700 }}>No leads ready for conversion</Typography>
          <Typography color="text.secondary">Leads land here once they reach "Demo Attended" or "Admission Pending" stages.</Typography>
        </Paper>
      ) : (
        <Grid container spacing={2.5}>
          {leads.map((lead) => (
            <Grid item xs={12} sm={6} md={4} lg={3} key={lead.id}>
              <LeadCard
                lead={lead}
                stageColor={STAGE_COLORS[lead.stage] || '#14B8A6'}
                batches={batches}
                currentStage={lead.stage}
                showBatchAssign
                onConvert={(l) => {
                  setSelectedLead(l);
                  setConvertForm({
                    course_id: l.course_id, batch_id: l.batch_id, agreed_fee: 50000,
                    installment_duration: 'MONTHLY', first_payment_date: todayStr(),
                    down_payment: 0, down_payment_mode: 'CASH', down_payment_reference: '',
                    username_mode: 'default', username: '',
                  });
                  setSelectedSoftwares([]);
                  setSelectedDomains([]);
                  setOpenConvert(true);
                }}
                onStageChange={async (l, newStage) => {
                  try {
                    await api.patch(`/crm/leads/${l.id}/`, { stage: newStage });
                  } catch (err) {
                    setToast({ open: true, message: err?.detail || err?.message || `Could not move ${l.name} to "${newStage}".`, severity: 'error' });
                    return;
                  }
                  setLeads(prev => prev.filter(x => x.id !== l.id));
                  setToast({ open: true, message: `Moved ${l.name} to stage "${newStage}"`, severity: 'info' });
                }}
                onAssignBatch={async (l, batchId) => {
                  try {
                    await api.patch(`/crm/leads/${l.id}/`, { batch: batchId || null });
                    setLeads(prev => prev.map(x => x.id === l.id ? { ...x, batch_id: batchId } : x));
                    fetchLeads();
                  } catch (e) {
                    setToast({ open: true, message: e?.detail || e?.message || `Could not assign a batch for ${l.name}.`, severity: 'error' });
                  }
                }}
              />
            </Grid>
          ))}
        </Grid>
      )}

      <Dialog open={openConvert} onClose={() => setOpenConvert(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Convert Lead to Admitted Student</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 2, mt: 1 }}>
            Converting <strong>{selectedLead?.name}</strong> ({selectedLead?.branch}) will create a Student User Account, provision login, and assign a batch.
          </Typography>
          <Stack spacing={2}>
            <TextField select label="Select Course" fullWidth value={convertForm.course_id} onChange={(e) => { setConvertForm({ ...convertForm, course_id: e.target.value }); setSelectedSoftwares([]); setSelectedDomains([]); }}>
              {courses.length > 0 ? courses.map(c => <MenuItem key={c.id} value={c.id}>{c.title} ({c.code})</MenuItem>) : <MenuItem value="">Select a course</MenuItem>}
            </TextField>
            <TextField select label="Select Batch Section" fullWidth value={convertForm.batch_id} onChange={(e) => setConvertForm({ ...convertForm, batch_id: e.target.value })}>
              {batches.length > 0 ? batches.map(b => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>) : <MenuItem value="">Select a batch</MenuItem>}
            </TextField>
            <TextField label="Agreed Fee Amount (INR)" fullWidth type="number" value={convertForm.agreed_fee} onChange={(e) => setConvertForm({ ...convertForm, agreed_fee: e.target.value })} />

            <FormControl fullWidth>
              <FormLabel id="lead-username-mode-label">Username</FormLabel>
              <RadioGroup
                row
                aria-labelledby="lead-username-mode-label"
                name="lead_username_mode"
                value={convertForm.username_mode}
                onChange={(e) => setConvertForm({ ...convertForm, username_mode: e.target.value })}
              >
                <FormControlLabel value="default" control={<Radio />} label="Use default username (studentname@Regno)" />
                <FormControlLabel value="custom" control={<Radio />} label="Set custom username" />
              </RadioGroup>
            </FormControl>
            {convertForm.username_mode === 'default' ? (
              <TextField
                label="Default username preview"
                fullWidth
                value={`${((selectedLead?.name || 'studentname').trim().replace(/\s+/g, '_').replace(/[^\p{L}\p{N}\p{M}_.+-]+/gu, '_'))}@Regno`}
                InputProps={{ readOnly: true }}
                helperText="Reg No will be auto-generated; preview shows studentname@Regno."
              />
            ) : (
              <TextField
                label="Custom Username"
                fullWidth
                required
                value={convertForm.username}
                onChange={(e) => setConvertForm({ ...convertForm, username: e.target.value })}
                helperText="Letters, numbers, and @ . + - _ only; no spaces. Must be unique."
                inputProps={{ maxLength: 150 }}
              />
            )}

            <TextField select label="Payment Duration / Interval" fullWidth value={convertForm.installment_duration} onChange={(e) => setConvertForm({ ...convertForm, installment_duration: e.target.value })}>
              {INSTALLMENT_DURATIONS.map((d) => <MenuItem key={d.value} value={d.value}>{d.label}</MenuItem>)}
            </TextField>
            <TextField label="First Payment / Down Payment Date" type="date" fullWidth InputLabelProps={{ shrink: true }} value={convertForm.first_payment_date} onChange={(e) => setConvertForm({ ...convertForm, first_payment_date: e.target.value })} />
            <TextField label="Down Payment (₹)" type="number" fullWidth value={convertForm.down_payment} onChange={(e) => setConvertForm({ ...convertForm, down_payment: e.target.value })} inputProps={{ min: 0, step: '0.01' }} />
            <TextField select label="Payment Mode" fullWidth value={convertForm.down_payment_mode} onChange={(e) => setConvertForm({ ...convertForm, down_payment_mode: e.target.value })} disabled={Number(convertForm.down_payment || 0) <= 0}>
              {DOWN_PAYMENT_MODES.map((m) => <MenuItem key={m} value={m}>{m}</MenuItem>)}
            </TextField>
            <TextField label="Reference Number" fullWidth value={convertForm.down_payment_reference} onChange={(e) => setConvertForm({ ...convertForm, down_payment_reference: e.target.value })} disabled={Number(convertForm.down_payment || 0) <= 0} />

            {checkboxSelection && (
              <CourseSoftwareSelector
                course={convertCourse}
                value={selectedSoftwares}
                onChange={setSelectedSoftwares}
                domains={selectedDomains}
                onDomainsChange={setSelectedDomains}
                showSoftware={softwareCheckbox}
              />
            )}

            <Typography variant="body2"><strong>Remaining / Pending Fee to Schedule:</strong> ₹{remainingFee(Number(convertForm.agreed_fee || 0), Number(convertForm.down_payment || 0)).toFixed(2)}</Typography>

            {schedulePreview.length > 0 && (
              <Paper variant="outlined" sx={{ p: 1, maxHeight: 200, overflow: 'auto' }}>
                {schedulePreview.map((row) => (
                  <Typography key={row.installment_number} variant="caption" sx={{ display: 'block' }}>
                    #{row.installment_number} · {row.due_date} · ₹{row.amount.toFixed(2)}
                  </Typography>
                ))}
              </Paper>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenConvert(false)}>Cancel</Button>
          <Button variant="contained" color="success" onClick={handleConvertLead} startIcon={<CheckCircle />} disabled={checkboxSelection && !softwareValid}>Confirm Admission</Button>
        </DialogActions>
      </Dialog>

      <Snackbar open={toast.open} autoHideDuration={4000} onClose={() => setToast({ ...toast, open: false })} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}>
        <Alert onClose={() => setToast({ ...toast, open: false })} severity={toast.severity} sx={{ width: '100%' }}>{toast.message}</Alert>
      </Snackbar>
    </Box>
  );
};
