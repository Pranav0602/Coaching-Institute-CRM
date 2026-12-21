import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import {
  Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, MenuItem, Paper, Snackbar, Alert, Stack, TextField, Typography,
} from '@mui/material';
import { CheckCircle, DeleteOutline, Refresh } from '@mui/icons-material';
import { useSearchParams } from 'react-router-dom';
import { PageHeader, MetricCards } from './PageLayout';
import { AddRecordModal } from '../components/modals/AddRecordModal';
import { LeadCard } from '../components/leads/LeadCard';
import { useBranch } from '../context/BranchContext';
import api, { unwrapList } from '../services/api';
import { PIPELINE_STAGES, STAGE_COLORS, normalizeStage } from '../constants/pipeline';

const SOURCE_OPTIONS = ['WEBSITE', 'WALK_IN', 'REFERRAL', 'SOCIAL_MEDIA', 'CAMPAIGN'];
const money = (v) => `₹${Number(v || 0).toLocaleString('en-IN')}`;

const formatLead = (l) => ({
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
  stage: normalizeStage(l.stage),
  notes: l.notes,
  source: l.source,
  created_at: l.created_at,
});

export const LeadManagementPage = () => {
  const [leads, setLeads] = useState([]);
  const [branches, setBranches] = useState([]);
  const [courses, setCourses] = useState([]);
  const [batches, setBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState('');
  const [showModal, setShowModal] = useState(false);
  const [search, setSearch] = useState('');
  const [dragOverStage, setDragOverStage] = useState(null);
  const [deletingLead, setDeletingLead] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [convertLead, setConvertLead] = useState(null);
  const [convertForm, setConvertForm] = useState({ course_id: '', batch_id: '', agreed_fee: 50000, down_payment: 0 });
  const [convertBusy, setConvertBusy] = useState(false);
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });

  // Branch scope comes solely from the top-nav selection; no per-section branch filter.
  const branchCtx = useBranch() || {};
  const { selectedBranchId, isSuperAdmin, branches: ctxBranches } = branchCtx;
  const [searchParams, setSearchParams] = useSearchParams();
  const stageFilter = (() => {
    const raw = searchParams.get('stage');
    return raw ? normalizeStage(raw) : 'ALL';
  })();
  // Monotonic request id: no stale-branch overwrite on rapid switching.
  const requestSeq = useRef(0);

  const showToast = (message, severity = 'success', action) => {
    setToast({ open: true, message, severity, actionLabel: action?.label, onAction: action?.onClick });
  };

  const fetchLeads = useCallback(() => {
    const seq = ++requestSeq.current;
    // Super admins are always branch-scoped; never fetch/show all branches at once.
    if (isSuperAdmin && !selectedBranchId) { setLeads([]); setLoading(false); return; }
    setLoading(true);
    setError(null);
    setErrorDetail('');
    const leadParams = selectedBranchId ? { branch_id: selectedBranchId } : {};
    const courseParams = selectedBranchId ? { branch_id: selectedBranchId } : {};
    Promise.all([
      api.get('/crm/leads/', { params: leadParams }),
      api.get('/accounts/branches/').catch(() => ({ data: [] })),
      api.get('/academics/courses/', { params: courseParams }).catch(() => ({ data: [] })),
      api.get('/academics/batches/', { params: courseParams }).catch(() => ({ data: [] })),
    ])
      .then(([leadRes, branchRes, courseRes, batchRes]) => {
        if (seq !== requestSeq.current) return;
        setLeads(unwrapList(leadRes).map(formatLead));
        const branchList = unwrapList(branchRes);
        setBranches(branchList.length ? branchList : (ctxBranches || []));
        setCourses(unwrapList(courseRes));
        setBatches(unwrapList(batchRes));
      })
      .catch((err) => {
        if (seq !== requestSeq.current) return;
        setLeads([]);
        setError(err?.detail || 'Could not load leads.');
        setErrorDetail(err?.message || '');
      })
      .finally(() => { if (seq === requestSeq.current) setLoading(false); });
  }, [selectedBranchId, isSuperAdmin, ctxBranches]);

  useEffect(() => {
    fetchLeads();
  }, [fetchLeads]);

  // Header Quick Create / command palette deep-links: /leads?add=1
  useEffect(() => {
    if (searchParams.get('add') === '1') {
      setShowModal(true);
      const next = new URLSearchParams(searchParams);
      next.delete('add');
      setSearchParams(next, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const weekAgo = new Date();
  weekAgo.setDate(weekAgo.getDate() - 7);
  const newThisWeek = leads.filter(
    (l) => l.created_at && new Date(l.created_at) >= weekAgo
  ).length;
  const inFollowUp = leads.filter(
    (l) => !['Admitted', 'Lost'].includes(normalizeStage(l.stage))
  ).length;
  const converted = leads.filter((l) => normalizeStage(l.stage) === 'Admitted').length;

  const metrics = [
    { label: 'New This Week', value: newThisWeek, color: 'success.main' },
    { label: 'In Follow-up', value: inFollowUp },
    { label: 'Converted', value: converted },
  ];

  const stageCounts = useMemo(() => {
    const counts = {};
    PIPELINE_STAGES.forEach((s) => { counts[s] = 0; });
    leads.forEach((l) => {
      const s = normalizeStage(l.stage);
      counts[s] = (counts[s] || 0) + 1;
    });
    return counts;
  }, [leads]);

  const visibleStages = stageFilter === 'ALL' ? PIPELINE_STAGES : [stageFilter];
  const searchTerm = search.trim().toLowerCase();
  const matchesSearch = (lead) => !searchTerm || `${lead.name} ${lead.phone || ''} ${lead.course || ''} ${lead.email || ''}`.toLowerCase().includes(searchTerm);

  const handleSubmit = async (data) => {
    await api.post('/crm/leads/', {
      ...data,
      target_course: data.target_course || 'General',
    });
    setShowModal(false);
    fetchLeads();
  };

  // Optimistic stage move with Undo; reverts and surfaces an error on failure
  // (never silently pretends the move saved).
  const moveStage = async (lead, newStageRaw) => {
    const newStage = normalizeStage(newStageRaw);
    const oldStage = normalizeStage(lead.stage);
    if (newStage === oldStage) return;
    setLeads((prev) => prev.map((l) => (l.id === lead.id ? { ...l, stage: newStage } : l)));
    try {
      await api.patch(`/crm/leads/${lead.id}/`, { stage: newStage });
      showToast(`Moved ${lead.name} to "${newStage}"`, 'success', {
        label: 'Undo',
        onClick: async () => {
          setLeads((prev) => prev.map((l) => (l.id === lead.id ? { ...l, stage: oldStage } : l)));
          try {
            await api.patch(`/crm/leads/${lead.id}/`, { stage: oldStage });
          } catch {
            setLeads((prev) => prev.map((l) => (l.id === lead.id ? { ...l, stage: newStage } : l)));
            showToast(`Could not undo the move for ${lead.name}.`, 'error');
          }
        },
      });
    } catch (err) {
      setLeads((prev) => prev.map((l) => (l.id === lead.id ? { ...l, stage: oldStage } : l)));
      showToast(err?.detail || err?.message || `Could not move ${lead.name} to "${newStage}".`, 'error');
    }
  };

  const assignBatch = async (lead, batchId) => {
    try {
      await api.patch(`/crm/leads/${lead.id}/`, { batch: batchId || null });
      setLeads((prev) => prev.map((l) => {
        if (l.id !== lead.id) return l;
        const batch = batches.find((b) => String(b.id) === String(batchId));
        return { ...l, batch_id: batchId, batch: batch ? batch.name : 'Unassigned' };
      }));
      showToast(`Assigned batch for ${lead.name}`, 'success');
    } catch (err) {
      showToast(err?.detail || err?.message || `Could not assign a batch for ${lead.name}.`, 'error');
    }
  };

  const confirmDelete = async () => {
    if (!deletingLead) return;
    setDeleteBusy(true);
    try {
      await api.delete(`/crm/leads/${deletingLead.id}/`);
      setLeads((prev) => prev.filter((l) => l.id !== deletingLead.id));
      showToast(`Deleted lead "${deletingLead.name}".`, 'success');
      setDeletingLead(null);
    } catch (err) {
      showToast(err?.detail || err?.message || 'Could not delete the lead.', 'error');
    } finally {
      setDeleteBusy(false);
    }
  };

  const openConvert = (lead) => {
    setConvertLead(lead);
    setConvertForm({ course_id: lead.course_id || '', batch_id: lead.batch_id || '', agreed_fee: 50000, down_payment: 0 });
  };

  const remaining = Math.max(0, Number(convertForm.agreed_fee || 0) - Number(convertForm.down_payment || 0));
  const installmentAmount = Math.round(remaining / 3);

  const confirmConvert = async () => {
    if (!convertLead) return;
    setConvertBusy(true);
    try {
      const today = new Date();
      const firstPaymentDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
      await api.post(`/crm/leads/${convertLead.id}/convert/`, {
        course_id: convertForm.course_id,
        batch_id: convertForm.batch_id,
        agreed_fee: Number(convertForm.agreed_fee || 0),
        down_payment: Number(convertForm.down_payment || 0),
        down_payment_mode: 'CASH',
        installment_duration: 'MONTHLY',
        first_payment_date: firstPaymentDate,
        username_mode: 'default',
        username: '',
      });
      setLeads((prev) => prev.filter((l) => l.id !== convertLead.id));
      showToast(`Student account created for ${convertLead.name}!`, 'success');
      setConvertLead(null);
    } catch (err) {
      showToast(err?.detail || err?.message || 'Conversion failed. Please retry.', 'error');
    } finally {
      setConvertBusy(false);
    }
  };

  const setStageFilterParam = (stage) => {
    const next = new URLSearchParams(searchParams);
    if (stage === 'ALL') next.delete('stage');
    else next.set('stage', stage);
    setSearchParams(next, { replace: true });
  };

  return (
    <Box>
      <PageHeader
        title="Lead Pipeline Board"
        subtitle="All stages in one board — drag cards (or use the stage selector on mobile/keyboard) to move leads."
        action="Add Lead"
        onAction={() => setShowModal(true)}
      />
      <Box sx={{ display: 'flex', gap: 1, mb: 2 }}>
        <Button variant="outlined" startIcon={<Refresh />} onClick={fetchLeads} disabled={loading}>Refresh</Button>
      </Box>
      {!error && <MetricCards items={loading ? metrics.map((m) => ({ ...m, value: '—' })) : metrics} />}

      {error && (
        <Paper sx={{ p: 2, mb: 2, borderLeft: '4px solid', borderLeftColor: 'error.main' }}>
          <Typography color="error" variant="body2" sx={{ fontWeight: 700 }}>{error}</Typography>
          {errorDetail && <Typography color="error" variant="caption" sx={{ display: 'block', mt: 0.5 }}>{errorDetail}</Typography>}
          <Button size="small" variant="outlined" color="error" sx={{ mt: 1 }} onClick={fetchLeads}>Retry</Button>
        </Paper>
      )}

      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ mb: 2 }} alignItems={{ sm: 'center' }}>
        <TextField
          size="small"
          label="Search name, phone, course or email"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          sx={{ minWidth: 260 }}
        />
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Chip
            label={`All Stages (${leads.length})`}
            color={stageFilter === 'ALL' ? 'primary' : 'default'}
            variant={stageFilter === 'ALL' ? 'filled' : 'outlined'}
            onClick={() => setStageFilterParam('ALL')}
          />
          {PIPELINE_STAGES.map((stage) => (
            <Chip
              key={stage}
              label={`${stage} (${stageCounts[stage] || 0})`}
              color={stageFilter === stage ? 'primary' : 'default'}
              variant={stageFilter === stage ? 'filled' : 'outlined'}
              onClick={() => setStageFilterParam(stage)}
            />
          ))}
        </Stack>
      </Stack>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box>
      ) : (
        <Box sx={{ display: 'flex', gap: 2, overflowX: 'auto', pb: 2, alignItems: 'flex-start' }}>
          {visibleStages.map((stage) => {
            const cards = leads.filter((l) => normalizeStage(l.stage) === stage && matchesSearch(l));
            const isDragOver = dragOverStage === stage;
            return (
              <Box
                key={stage}
                onDragOver={(e) => { e.preventDefault(); setDragOverStage(stage); }}
                onDragLeave={() => setDragOverStage((cur) => (cur === stage ? null : cur))}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOverStage(null);
                  const id = e.dataTransfer.getData('text/plain');
                  const lead = leads.find((l) => String(l.id) === String(id));
                  if (lead) moveStage(lead, stage);
                }}
                sx={{
                  flex: '0 0 300px',
                  width: 300,
                  bgcolor: isDragOver ? 'action.hover' : 'background.paper',
                  border: '1px solid',
                  borderColor: isDragOver ? 'primary.main' : 'divider',
                  borderRadius: 3,
                  p: 1.5,
                }}
              >
                <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5, px: 0.5 }}>
                  <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: STAGE_COLORS[stage] || 'primary.main' }} />
                  <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>{stage}</Typography>
                  <Chip size="small" label={cards.length} sx={{ ml: 'auto', height: 20 }} />
                </Stack>
                <Stack spacing={1.5} sx={{ minHeight: 120 }}>
                  {cards.map((lead) => (
                    <Box
                      key={lead.id}
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData('text/plain', String(lead.id));
                        e.dataTransfer.effectAllowed = 'move';
                      }}
                      sx={{ cursor: 'grab' }}
                    >
                      <LeadCard
                        lead={lead}
                        stageColor={STAGE_COLORS[stage] || '#6366F1'}
                        batches={batches}
                        currentStage={stage}
                        showBatchAssign={['Demo Scheduled', 'Demo Attended', 'Admission Pending'].includes(stage)}
                        onStageChange={moveStage}
                        onAssignBatch={assignBatch}
                        onConvert={openConvert}
                        onDelete={setDeletingLead}
                      />
                    </Box>
                  ))}
                  {cards.length === 0 && (
                    <Paper variant="outlined" sx={{ borderStyle: 'dashed', p: 3, textAlign: 'center' }}>
                      <Typography variant="body2" color="text.secondary">Drop a lead here</Typography>
                    </Paper>
                  )}
                </Stack>
              </Box>
            );
          })}
        </Box>
      )}

      <AddRecordModal
        open={showModal}
        onClose={() => setShowModal(false)}
        title="Add Lead"
        fields={[
          { name: 'name', label: 'Full Name', required: true },
          { name: 'email', label: 'Email', type: 'email' },
          { name: 'phone', label: 'Phone', required: true },
          {
            name: 'branch',
            label: 'Branch',
            type: 'select',
            options: branches.map((b) => ({ value: b.id, label: b.name })),
          },
          {
            name: 'target_course',
            label: 'Target Course',
            type: 'select',
            options: courses.map((c) => ({ value: c.title, label: c.title })),
          },
          {
            name: 'source',
            label: 'Source',
            type: 'select',
            options: SOURCE_OPTIONS,
            default: 'WEBSITE',
          },
          {
            name: 'stage',
            label: 'Stage',
            type: 'select',
            options: [...PIPELINE_STAGES],
            default: 'New',
          },
        ]}
        onSubmit={handleSubmit}
      />

      {/* Convert dialog with live installment preview */}
      <Dialog open={Boolean(convertLead)} onClose={() => !convertBusy && setConvertLead(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Convert Lead to Admitted Student</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 2, mt: 1 }}>
            Converting <strong>{convertLead?.name}</strong> will create a Student User Account, provision login, and assign a batch.
          </Typography>
          <Stack spacing={2}>
            <TextField
              select
              label="Select Course"
              fullWidth
              value={convertForm.course_id}
              onChange={(e) => setConvertForm({ ...convertForm, course_id: e.target.value })}
            >
              {courses.length > 0 ? courses.map((c) => (
                <MenuItem key={c.id} value={c.id}>{c.title} ({c.code})</MenuItem>
              )) : (
                <MenuItem value="">Select a course</MenuItem>
              )}
            </TextField>
            <TextField
              select
              label="Select Batch Section"
              fullWidth
              value={convertForm.batch_id}
              onChange={(e) => setConvertForm({ ...convertForm, batch_id: e.target.value })}
            >
              {batches.length > 0 ? batches.map((b) => (
                <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>
              )) : (
                <MenuItem value="">Select a batch</MenuItem>
              )}
            </TextField>
            <Stack direction="row" spacing={2}>
              <TextField
                label="Agreed Fee (₹)"
                fullWidth
                type="number"
                value={convertForm.agreed_fee}
                onChange={(e) => setConvertForm({ ...convertForm, agreed_fee: e.target.value })}
              />
              <TextField
                label="Down Payment (₹)"
                fullWidth
                type="number"
                value={convertForm.down_payment}
                onChange={(e) => setConvertForm({ ...convertForm, down_payment: e.target.value })}
                inputProps={{ min: 0, step: '0.01' }}
              />
            </Stack>
            <Alert severity="info">
              Preview: {money(convertForm.down_payment)} now + 3 monthly installments of {money(installmentAmount)} (remaining {money(remaining)}).
            </Alert>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConvertLead(null)} disabled={convertBusy}>Cancel</Button>
          <Button
            variant="contained"
            color="success"
            startIcon={<CheckCircle />}
            onClick={confirmConvert}
            disabled={convertBusy || !convertForm.course_id}
          >
            {convertBusy ? 'Converting…' : 'Confirm Admission'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Delete confirmation (replaces window.confirm) */}
      <Dialog open={Boolean(deletingLead)} onClose={() => !deleteBusy && setDeletingLead(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Delete lead?</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            Delete lead <strong>{deletingLead?.name}</strong>? This cannot be undone from here.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeletingLead(null)} disabled={deleteBusy}>Keep lead</Button>
          <Button
            variant="contained"
            color="error"
            startIcon={<DeleteOutline />}
            onClick={confirmDelete}
            disabled={deleteBusy}
          >
            {deleteBusy ? 'Deleting…' : 'Delete lead'}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={toast.open}
        autoHideDuration={toast.actionLabel ? 6000 : 4000}
        onClose={() => setToast({ ...toast, open: false })}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert
          onClose={() => setToast({ ...toast, open: false })}
          severity={toast.severity}
          sx={{ width: '100%' }}
          action={toast.actionLabel ? (
            <Button
              color="inherit"
              size="small"
              onClick={() => { toast.onAction?.(); setToast({ ...toast, open: false }); }}
            >
              {toast.actionLabel}
            </Button>
          ) : undefined}
        >
          {toast.message}
        </Alert>
      </Snackbar>
    </Box>
  );
};
