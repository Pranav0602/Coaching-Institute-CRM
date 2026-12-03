import React, { useEffect, useMemo, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from '@mui/material';
import api from '../../services/api';
import { CourseSoftwareSelector, softwareSelectionValid } from './CourseSoftwareSelector';

const errMsg = (err, fallback) => {
  const data = err?.response?.data ?? err ?? {};
  if (typeof data?.message === 'string' && data.message) return data.message;
  if (typeof data?.detail === 'string' && data.detail) return data.detail;
  const errs = data?.errors;
  if (errs && typeof errs === 'object') {
    const first = Array.isArray(errs) ? errs[0] : Object.values(errs)[0];
    if (typeof first === 'string') return first;
    if (Array.isArray(first) && first.length) return String(first[0]);
    if (first && typeof first === 'object') {
      const v = Object.values(first)[0];
      if (Array.isArray(v) && v.length) return String(v[0]);
      if (typeof v === 'string') return v;
    }
  }
  return err?.message || fallback;
};

const STATUSES = [
  { value: 'ACTIVE', label: 'ACTIVE (ongoing)' },
  { value: 'PENDING', label: 'PENDING' },
  { value: 'COMPLETED', label: 'COMPLETED' },
];

/** Edit an existing enrolment's batch + status + softwares (server-enforced). */
export const EnrolmentEditDialog = ({
  open, onClose, enrolment, batches = [], studentBranchId, profileKey, onSaved, courses = [],
}) => {
  const [batch, setBatch] = useState('');
  const [status, setStatus] = useState('ACTIVE');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [selectedSoftwares, setSelectedSoftwares] = useState([]);
  const [selectedDomains, setSelectedDomains] = useState([]);

  const courseId = enrolment?.course_id || '';
  const course = useMemo(
    () => (courses || []).find((c) => String(c.id) === String(courseId)) || null,
    [courses, courseId],
  );
  const softwareCheckbox = !!course?.software_options?.length;
  const domainCheckbox = !!course?.domain_options?.length;
  const checkboxSelection = softwareCheckbox || domainCheckbox;

  useEffect(() => {
    if (!open || !enrolment) return;
    setBatch(enrolment.id || '');
    setStatus(['ACTIVE', 'PENDING', 'COMPLETED'].includes(enrolment.enrolment_status) ? enrolment.enrolment_status : 'ACTIVE');
    setError(null);
    const combined = Array.isArray(enrolment.softwares) ? enrolment.softwares : [];
    const mandatorySW = course?.mandatory_softwares || [];
    const optionalPool = (course?.software_options || []).filter((s) => !mandatorySW.includes(s));
    setSelectedSoftwares(combined.filter((s) => optionalPool.includes(s)));
    const mandatoryDom = course?.mandatory_domains || [];
    const optionalDomainPool = (course?.domain_options || []).filter((d) => !mandatoryDom.includes(d));
    setSelectedDomains(combined.filter((d) => optionalDomainPool.includes(d)));
  }, [open, enrolment, course]);

  const validBatches = (batches || []).filter((b) => {
    if (b.is_deleted) return false;
    const branchOk = !studentBranchId || b.branch === studentBranchId;
    const courseOk = !courseId || b.course === courseId;
    return branchOk && courseOk;
  });

  const softwareValid = softwareSelectionValid(course, selectedSoftwares, selectedDomains);

  const handleSave = async () => {
    if (!enrolment?.enrolment_id) return;
    if (checkboxSelection && !softwareValid) {
      setError('Please select the required number of softwares' + (domainCheckbox ? ' and domains' : '') + ' before saving.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const payload = { batch, status };
      if (checkboxSelection) {
        payload.softwares = selectedSoftwares;
        payload.domains = selectedDomains;
      }
      const res = await api.post(
        `/profiles/students/${encodeURIComponent(profileKey)}/enrolments/${encodeURIComponent(enrolment.enrolment_id)}/edit/`,
        payload,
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
        <TextField select fullWidth label="Status" value={status} onChange={(e) => setStatus(e.target.value)} sx={{ mb: 2 }}>
          {STATUSES.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}
        </TextField>
        {checkboxSelection && (
          <CourseSoftwareSelector
            course={course}
            value={selectedSoftwares}
            onChange={setSelectedSoftwares}
            domains={selectedDomains}
            onDomainsChange={setSelectedDomains}
            showSoftware={softwareCheckbox}
          />
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Cancel</Button>
        <Button variant="contained" onClick={handleSave} disabled={saving || !batch || (checkboxSelection && !softwareValid)}>{saving ? 'Saving…' : 'Save'}</Button>
      </DialogActions>
    </Dialog>
  );
};
