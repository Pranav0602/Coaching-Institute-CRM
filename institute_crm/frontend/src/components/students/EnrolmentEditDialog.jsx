import React, { useEffect, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from '@mui/material';
import api from '../../services/api';

const errMsg = (err, fallback) => {
  const data = err?.response?.data ?? err ?? {};
  if (typeof data?.message === 'string' && data.message) return data.message;
  if (typeof data?.detail === 'string' && data.detail) return data.detail;
  const errs = data?.errors;
  if (errs && typeof errs === 'object') {
    const first = Array.isArray(errs) ? errs[0] : Object.values(errs)[0];
    if (typeof first === 'string') return first;
    if (Array.isArray(first) && first.length) return String(first[0]);
  }
  return err?.message || fallback;
};

const STATUSES = [
  { value: 'ACTIVE', label: 'ACTIVE (ongoing)' },
  { value: 'PENDING', label: 'PENDING' },
  { value: 'COMPLETED', label: 'COMPLETED' },
];

/** Edit an existing enrolment's batch + status (server-enforced). */
export const EnrolmentEditDialog = ({
  open, onClose, enrolment, batches = [], studentBranchId, profileKey, onSaved,
}) => {
  const [batch, setBatch] = useState('');
  const [status, setStatus] = useState('ACTIVE');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open || !enrolment) return;
    setBatch(enrolment.id || '');
    setStatus(['ACTIVE', 'PENDING', 'COMPLETED'].includes(enrolment.enrolment_status) ? enrolment.enrolment_status : 'ACTIVE');
    setError(null);
  }, [open, enrolment]);

  const courseId = enrolment?.course_id || '';
  const validBatches = (batches || []).filter((b) => {
    if (b.is_deleted) return false;
    const branchOk = !studentBranchId || b.branch === studentBranchId;
    const courseOk = !courseId || b.course === courseId;
    return branchOk && courseOk;
  });

  const handleSave = async () => {
    if (!enrolment?.enrolment_id) return;
    setSaving(true);
    setError(null);
    try {
      const res = await api.post(
        `/profiles/students/${encodeURIComponent(profileKey)}/enrolments/${encodeURIComponent(enrolment.enrolment_id)}/edit/`,
        { batch, status },
      );
      onSaved?.(res?.data ?? res);
      onClose?.();
    } catch (err) {
      setError(errMsg(err, 'Could not update enrolment.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={() => !saving && onClose?.()} maxWidth="xs" fullWidth>
      <DialogTitle sx={{ fontWeight: 800 }}>Edit enrolment</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <TextField select fullWidth label="Batch" value={batch} onChange={(e) => setBatch(e.target.value)} sx={{ mt: 1, mb: 2 }}>
          {validBatches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>)}
        </TextField>
        <TextField select fullWidth label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          {STATUSES.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}
        </TextField>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Cancel</Button>
        <Button variant="contained" onClick={handleSave} disabled={saving || !batch}>{saving ? 'Saving…' : 'Save'}</Button>
      </DialogActions>
    </Dialog>
  );
};
