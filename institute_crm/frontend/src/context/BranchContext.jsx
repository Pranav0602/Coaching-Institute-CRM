import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api, { unwrapList } from '../services/api';
import { useAuth, ROLES } from './AuthContext';

const BranchContext = createContext(null);

/**
 * Global branch selection for the Super Admin dashboard.
 *
 * The selected branch lives here - not in individual dashboard sections - so every
 * section (summary cards, charts, tables, activity lists) reads the same branch and
 * updates together. There is deliberately no "all branches" option: a concrete branch
 * is always selected once branches have loaded.
 */
export const BranchProvider = ({ children }) => {
  const { activeRole, user } = useAuth();
  const isSuperAdmin = activeRole === ROLES.SUPER_ADMIN;

  const [branches, setBranches] = useState([]);
  const [selectedBranchId, setSelectedBranchIdState] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchBranches = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get('/accounts/branches/');
      const list = unwrapList(res);
      setBranches(list);
      return list;
    } catch (err) {
      setBranches([]);
      setError(err?.detail || 'Could not load branches.');
      return [];
    } finally {
      setLoading(false);
    }
  }, []);

  // Branch list is only needed for super admins; other roles are locked to their own branch.
  useEffect(() => {
    if (!user || !isSuperAdmin) {
      setBranches([]);
      setSelectedBranchIdState('');
      return;
    }
    fetchBranches();
  }, [user, isSuperAdmin, fetchBranches]);

  // Always keep a concrete branch selected: default to the first branch, reset if the
  // current selection disappears, and never fall back to "all branches".
  useEffect(() => {
    if (!branches.length) {
      setSelectedBranchIdState((prev) => (prev ? '' : prev));
      return;
    }
    setSelectedBranchIdState((prev) => {
      if (prev && branches.some((b) => String(b.id) === String(prev))) return prev;
      return String(branches[0].id);
    });
  }, [branches]);

  const setSelectedBranchId = useCallback((id) => {
    setSelectedBranchIdState(id ? String(id) : '');
  }, []);

  const selectedBranch =
    branches.find((b) => String(b.id) === String(selectedBranchId)) || null;

  return (
    <BranchContext.Provider
      value={{
        branches,
        selectedBranchId,
        selectedBranch,
        setSelectedBranchId,
        loading,
        error,
        isSuperAdmin,
        refetchBranches: fetchBranches,
      }}
    >
      {children}
    </BranchContext.Provider>
  );
};

export const useBranch = () => useContext(BranchContext);
