import React, { useState, useEffect, useCallback, useRef } from 'react';
import { SimplePage } from './PageLayout';
import { AddRecordModal } from '../components/modals/AddRecordModal';
import { useBranch } from '../context/BranchContext';
import api, { unwrapList } from '../services/api';

const FIELDS = [
  { name: 'code', label: 'Code', required: true },
  { name: 'name', label: 'Branch Name', required: true },
  { name: 'city', label: 'City' },
  { name: 'address', label: 'Address', type: 'textarea' },
  { name: 'phone', label: 'Phone' },
  { name: 'email', label: 'Email', type: 'email' },
];

export const BranchManagementPage = () => {
  const [branches, setBranches] = useState([]);
  const [stats, setStats] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState('');
  const [showModal, setShowModal] = useState(false);

  // Branch scope comes solely from the top-nav selection; no per-section branch filter.
  const { selectedBranchId, refetchBranches } = useBranch() || {};

  // Monotonic request id: no stale cross-branch overwrite.
  const requestSeq = useRef(0);

  const fetchData = useCallback(() => {
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    setErrorDetail('');
    Promise.all([
      api.get('/accounts/branches/'),
      api.get('/accounts/branches/statistics/').catch(() => ({ data: [] })),
    ])
      .then(([branchRes, statsRes]) => {
        if (seq !== requestSeq.current) return;
        setBranches(unwrapList(branchRes));
        setStats(unwrapList(statsRes));
      })
      .catch((err) => {
        if (seq !== requestSeq.current) return;
        setBranches([]);
        setStats([]);
        setError(err?.detail || 'Could not load branches.');
        setErrorDetail(err?.message || '');
      })
      .finally(() => { if (seq === requestSeq.current) setLoading(false); });
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Single source of truth: scope everything to the branch selected in the top nav bar.
  const visibleBranches = selectedBranchId
    ? branches.filter((b) => String(b.id) === String(selectedBranchId))
    : [];
  const visibleStats = selectedBranchId
    ? stats.filter((s) => String(s.id) === String(selectedBranchId))
    : [];

  const totalStudents = visibleStats.reduce((sum, s) => sum + (s.student_count || 0), 0);

  const metrics = [
    { label: 'Active Branches', value: visibleBranches.length },
    { label: 'Total Students', value: totalStudents.toLocaleString() },
    { label: 'Total Teachers', value: visibleStats.reduce((sum, s) => sum + (s.teacher_count || 0), 0) },
  ];

  const refresh = async () => {
    fetchData();
    if (refetchBranches) refetchBranches();
  };

  const handleSubmit = async (data) => {
    await api.post('/accounts/branches/', data);
    setShowModal(false);
    refresh();
  };

  const handleDelete = async (branch) => {
    if (!window.confirm(`Delete branch "${branch.name}"? This is a soft delete.`)) return;
    await api.delete(`/accounts/branches/${branch.id}/`);
    refresh();
  };

  return (
    <>
      <SimplePage
        title="Branch Management"
        subtitle="Monitor and manage every institute branch."
        action="Add Branch"
        onAction={() => setShowModal(true)}
        metrics={metrics}
        loading={loading}
        error={error}
        errorDetail={errorDetail}
        onRetry={fetchData}
        tableTitle="Branch directory"
        columns={[
          { key: 'code', label: 'Code' },
          { key: 'name', label: 'Branch' },
          { key: 'city', label: 'Location' },
          { key: 'phone', label: 'Phone' },
          { key: 'email', label: 'Email' },
        ]}
        rows={visibleBranches}
        onDelete={handleDelete}
        emptyMessage="No branches yet. Use “Add Branch” to create the first one."
      />
      <AddRecordModal
        open={showModal}
        onClose={() => setShowModal(false)}
        title="Add Branch"
        fields={FIELDS}
        onSubmit={handleSubmit}
      />
    </>
  );
};
