import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Box, Typography, Grid, Button, Chip, Dialog,
  DialogTitle, DialogContent, DialogActions, TextField, MenuItem, Stack, CircularProgress,
  Snackbar, Alert, Paper, Card, Tabs, Tab,
} from '@mui/material';
import { Add, Refresh, EventAvailable, CheckCircle, Schedule } from '@mui/icons-material';
import api from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useBranch } from '../context/BranchContext';

const STATUS_COLORS = {
  PENDING: 'warning',
  COMPLETED: 'success',
  CANCELLED: 'default',
};

// Urgency is derived client-side from status + scheduled date so staff can
// triage Overdue / Today / Upcoming without a server round-trip.
const urgencyOf = (fu) => {
  if (fu.status === 'COMPLETED') return 'COMPLETED';
  if (fu.status === 'CANCELLED') return 'CANCELLED';
  const when = new Date(fu.scheduled_date);
  if (Number.isNaN(when.getTime())) return 'UPCOMING';
  const dayStart = new Date();
  dayStart.setHours(0, 0, 0, 0);
  const nextDay = new Date(dayStart);
  nextDay.setDate(nextDay.getDate() + 1);
  if (when < dayStart) return 'OVERDUE';
  if (when < nextDay) return 'TODAY';
  return 'UPCOMING';
};

const URGENCY_META = {
  OVERDUE: { label: 'Overdue', color: 'error', border: 'error.main' },
  TODAY: { label: 'Today', color: 'warning', border: 'warning.main' },
  UPCOMING: { label: 'Upcoming', color: 'info', border: 'primary.main' },
  COMPLETED: { label: 'Completed', color: 'success', border: 'success.main' },
  CANCELLED: { label: 'Cancelled', color: 'default', border: 'text.disabled' },
};

const FOLLOWUP_TABS = ['ALL', 'OVERDUE', 'TODAY', 'UPCOMING', 'COMPLETED'];

const formatDate = (value) => {
  if (!value) return '—';
  try {
    return new Date(value).toLocaleString(undefined, {
      dateStyle: 'medium', timeStyle: 'short',
    });
  } catch {
    return value;
  }
};

export const FollowUpsPage = () => {
  const { user } = useAuth();
  // Branch scope comes solely from the top-nav selection; no per-section branch filter.
  const { selectedBranchId, isSuperAdmin } = useBranch() || {};
  const [followUps, setFollowUps] = useState([]);
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(true);
  const [openDialog, setOpenDialog] = useState(false);
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });
  const [tab, setTab] = useState('ALL');

  const showToast = (message, severity = 'success', action) => {
    setToast({ open: true, message, severity, actionLabel: action?.label, onAction: action?.onClick });
  };
  const [form, setForm] = useState({ lead: '', scheduled_date: '', remarks: '' });
  // Monotonic request id: no stale-branch overwrite on rapid switching.
  const requestSeq = useRef(0);

  const fetchAll = useCallback(async () => {
    const seq = ++requestSeq.current;
    if (isSuperAdmin && !selectedBranchId) { setFollowUps([]); setLeads([]); setLoading(false); return; }
    setLoading(true);
    try {
      const params = selectedBranchId ? { branch_id: selectedBranchId } : {};
      const [fRes, lRes] = await Promise.all([
        api.get('/crm/follow-ups/', { params }),
        api.get('/crm/leads/', { params }),
      ]);
      if (seq !== requestSeq.current) return;
      const fData = fRes.data || fRes;
      const lData = lRes.data || lRes;
      const fList = Array.isArray(fData) ? fData : (fData?.results || []);
      const lList = Array.isArray(lData) ? lData : (lData?.results || []);
      setFollowUps(fList);
      setLeads(lList.map(l => ({
        id: l.id,
        name: l.name,
        stage: l.stage,
        course: l.course_title || l.target_course || 'General',
        branch: l.branch_name,
      })));
    } catch (e) {
      if (seq !== requestSeq.current) return;
      setFollowUps([]);
      setLeads([]);
      showToast(e?.detail || e?.message || 'Could not load follow-ups.', 'error');
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, [selectedBranchId, isSuperAdmin]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const handleSchedule = async () => {
    try {
      await api.post('/crm/follow-ups/', {
        lead: form.lead,
        counselor: user?.id,
        scheduled_date: form.scheduled_date,
        remarks: form.remarks,
      });
    } catch (e) {
      // Keep the dialog open with the typed values; never claim success.
      showToast(e?.detail || e?.message || 'Could not schedule the follow-up.', 'error');
      return;
    }
    setOpenDialog(false);
    setForm({ lead: '', scheduled_date: '', remarks: '' });
    showToast('Follow-up scheduled', 'success');
    fetchAll();
  };

  const markDone = async (fu) => {
    const prevStatus = fu.status;
    setFollowUps(prev => prev.map(f => f.id === fu.id ? { ...f, status: 'COMPLETED' } : f));
    try {
      await api.patch(`/crm/follow-ups/${fu.id}/`, { status: 'COMPLETED' });
    } catch (e) {
      setFollowUps(prev => prev.map(f => f.id === fu.id ? { ...f, status: prevStatus } : f));
      showToast(e?.detail || e?.message || 'Could not mark the follow-up done.', 'error');
      return;
    }
    showToast('Follow-up marked done', 'success', {
      label: 'Undo',
      onClick: async () => {
        setFollowUps(prev => prev.map(f => f.id === fu.id ? { ...f, status: prevStatus } : f));
        try {
          await api.patch(`/crm/follow-ups/${fu.id}/`, { status: prevStatus });
        } catch (err) {
          setFollowUps(prev => prev.map(f => f.id === fu.id ? { ...f, status: 'COMPLETED' } : f));
          showToast(err?.detail || err?.message || 'Could not undo.', 'error');
        }
      },
    });
  };

  const reschedule = async (fu) => {
    const when = new Date(fu.scheduled_date);
    if (Number.isNaN(when.getTime())) {
      showToast('This follow-up has no valid date to reschedule from.', 'error');
      return;
    }
    when.setDate(when.getDate() + 1);
    const nextDate = when.toISOString();
    try {
      await api.patch(`/crm/follow-ups/${fu.id}/`, { scheduled_date: nextDate });
    } catch (e) {
      showToast(e?.detail || e?.message || 'Could not reschedule the follow-up.', 'error');
      return;
    }
    setFollowUps(prev => prev.map(f => f.id === fu.id ? { ...f, scheduled_date: nextDate } : f));
    showToast('Follow-up rescheduled +1 day', 'success');
  };

  const tabCounts = useMemo(() => {
    const counts = { ALL: 0, OVERDUE: 0, TODAY: 0, UPCOMING: 0, COMPLETED: 0 };
    followUps.forEach((fu) => {
      const urgency = urgencyOf(fu);
      if (urgency !== 'CANCELLED') counts.ALL += 1;
      if (counts[urgency] !== undefined) counts[urgency] += 1;
    });
    return counts;
  }, [followUps]);

  const visibleFollowUps = useMemo(() => (
    followUps.filter((fu) => {
      const urgency = urgencyOf(fu);
      if (tab === 'ALL') return urgency !== 'CANCELLED';
      return urgency === tab;
    })
  ), [followUps, tab]);

  const leadLabel = (id) => {
    const lead = leads.find(l => l.id === id);
    return lead ? lead.name : id;
  };

  return (
    <Box>
      <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Scheduled Follow-ups</Typography>
          <Typography color="text.secondary">Plan and track follow-up calls, demos, and touchpoints with leads</Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1.5 }}>
          <Button variant="outlined" startIcon={<Refresh />} onClick={fetchAll} disabled={loading}>Refresh</Button>
          <Button variant="contained" startIcon={<Add />} onClick={() => setOpenDialog(true)}>Schedule Follow-up</Button>
        </Box>
      </Box>

      <Tabs
        value={tab}
        onChange={(_, value) => setTab(value)}
        variant="scrollable"
        scrollButtons="auto"
        aria-label="Filter follow-ups by urgency"
        sx={{ mb: 2, borderBottom: '1px solid', borderColor: 'divider' }}
      >
        {FOLLOWUP_TABS.map((key) => (
          <Tab
            key={key}
            value={key}
            label={`${key === 'ALL' ? 'All' : URGENCY_META[key].label} (${tabCounts[key] || 0})`}
          />
        ))}
      </Tabs>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box>
      ) : visibleFollowUps.length === 0 ? (
        <Paper sx={{ p: 6, textAlign: 'center', borderRadius: 3 }}>
          <EventAvailable sx={{ fontSize: 48, color: 'text.disabled', mb: 1 }} />
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            {followUps.length === 0 ? 'No follow-ups scheduled' : 'No follow-ups in this bucket'}
          </Typography>
          <Typography color="text.secondary">
            {followUps.length === 0
              ? 'Click "Schedule Follow-up" to add the next touchpoint for a lead.'
              : 'Try another urgency tab.'}
          </Typography>
        </Paper>
      ) : (
        <Grid container spacing={2}>
          {visibleFollowUps.map((fu) => {
            const urgency = urgencyOf(fu);
            const meta = URGENCY_META[urgency] || URGENCY_META.UPCOMING;
            const done = fu.status === 'COMPLETED';
            return (
              <Grid item xs={12} sm={6} md={4} key={fu.id}>
                <Card sx={{ p: 2, height: '100%', borderLeft: '4px solid', borderColor: meta.border }}>
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', mb: 1 }}>
                    <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>{fu.lead_name || leadLabel(fu.lead)}</Typography>
                    <Chip label={meta.label} size="small" color={meta.color} />
                  </Box>
                  <Typography variant="body2" sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                    <EventAvailable sx={{ fontSize: 16, color: 'text.secondary' }} />
                    {formatDate(fu.scheduled_date)}
                  </Typography>
                  <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1.5 }}>
                    {fu.remarks || 'No remarks'}
                  </Typography>
                  {!done && fu.status !== 'CANCELLED' ? (
                    <Stack direction="row" spacing={1}>
                      <Button
                        size="small"
                        variant="contained"
                        color="success"
                        startIcon={<CheckCircle />}
                        onClick={() => markDone(fu)}
                      >
                        Mark Done
                      </Button>
                      <Button
                        size="small"
                        variant="outlined"
                        startIcon={<Schedule />}
                        onClick={() => reschedule(fu)}
                      >
                        +1 day
                      </Button>
                    </Stack>
                  ) : (
                    <Chip
                      size="small"
                      variant="outlined"
                      color={STATUS_COLORS[fu.status] || 'default'}
                      icon={done ? <CheckCircle sx={{ fontSize: 14 }} /> : undefined}
                      label={done ? 'Done' : fu.status}
                    />
                  )}
                </Card>
              </Grid>
            );
          })}
        </Grid>
      )}

      <Dialog open={openDialog} onClose={() => setOpenDialog(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Schedule Follow-up</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ mt: 1 }}>
            <TextField select label="Select Lead" fullWidth value={form.lead} onChange={(e) => setForm({ ...form, lead: e.target.value })}>
              {leads.length > 0 ? leads.map(l => (
                <MenuItem key={l.id} value={l.id}>
                  {l.name} — {l.stage}
                </MenuItem>
              )) : (
                <MenuItem value="">No leads available</MenuItem>
              )}
            </TextField>
            <TextField
              label="Scheduled Date & Time"
              type="datetime-local"
              fullWidth
              InputLabelProps={{ shrink: true }}
              value={form.scheduled_date}
              onChange={(e) => setForm({ ...form, scheduled_date: e.target.value })}
            />
            <TextField
              label="Remarks"
              fullWidth
              multiline
              rows={3}
              value={form.remarks}
              onChange={(e) => setForm({ ...form, remarks: e.target.value })}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenDialog(false)}>Cancel</Button>
          <Button variant="contained" onClick={handleSchedule}>Schedule</Button>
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
            <Button color="inherit" size="small" onClick={() => { toast.onAction?.(); setToast({ ...toast, open: false }); }}>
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