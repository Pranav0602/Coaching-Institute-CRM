import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Dialog, DialogContent, TextField, InputAdornment, List, ListItemButton,
  ListItemText, ListSubheader, Typography, Box,
} from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { useAuth, ROLES } from '../../context/AuthContext';
import { useBranch } from '../../context/BranchContext';
import api, { unwrapList } from '../../services/api';

// Pages offered in Ctrl+K, filtered to the signed-in role (mirrors the
// sidebar entries / route guards; navigation itself is still guard-checked).
export const COMMAND_PAGES = [
  { label: 'Dashboard', path: '/', roles: null },
  { label: 'Branch Management', path: '/branches', roles: [ROLES.SUPER_ADMIN] },
  { label: 'Lead Pipeline Board', path: '/leads', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'Scheduled Follow-ups', path: '/followups', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'Lead Conversion', path: '/convert', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'Students Directory', path: '/students', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR, ROLES.HR] },
  { label: 'Staff Members', path: '/teachers', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN] },
  { label: 'Academic Courses', path: '/courses', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN] },
  { label: 'Batches Progress', path: '/batches', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN] },
  { label: 'Financial Accounts', path: '/finance', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ACCOUNTANT] },
  { label: 'Reports & Analytics', path: '/reports', roles: [ROLES.SUPER_ADMIN] },
  { label: 'Job Offers & Placements', path: '/placements', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.HR, ROLES.STUDENT] },
];

// Quick-create actions shared by the palette and the header Quick Create menu.
export const QUICK_ACTIONS = [
  { label: 'Add New Student', hint: 'Open admission form', path: '/students?add=1', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'New Lead', hint: 'Add to the lead pipeline', path: '/leads?add=1', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'Schedule Follow-up', hint: 'Plan the next touchpoint', path: '/followups', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR] },
  { label: 'Record Payment', hint: 'Record a fee payment', path: '/finance', roles: [ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ACCOUNTANT] },
];

const roleAllows = (roles, activeRole) => !roles || roles.includes(activeRole);

export const CommandPalette = ({ open, onClose }) => {
  const navigate = useNavigate();
  const { activeRole } = useAuth() || {};
  const { selectedBranchId } = useBranch() || {};
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const [apiResults, setApiResults] = useState([]);
  const debounceRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIndex(0);
      setApiResults([]);
    }
  }, [open]);

  // Debounced student/lead search against the same endpoints the pages use.
  useEffect(() => {
    if (!open) return undefined;
    const term = query.trim();
    if (term.length < 2) {
      setApiResults([]);
      return undefined;
    }
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      const branchParams = selectedBranchId ? { branch_id: selectedBranchId } : {};
      const [studentRes, leadRes] = await Promise.all([
        api.get('/profiles/students/', { params: { search: term, page_size: 5, ...branchParams } }).catch(() => null),
        api.get('/crm/leads/', { params: { search: term, page_size: 5, ...branchParams } }).catch(() => null),
      ]);
      const results = [];
      unwrapList(studentRes).slice(0, 5).forEach((s) => {
        const name = s.student_name || s.user_detail?.full_name || s.user_detail?.username || 'Student';
        results.push({
          kind: 'Student',
          title: name,
          sub: [s.reg_no, s.course_title].filter(Boolean).join(' · '),
          run: () => navigate(`/students?search=${encodeURIComponent(s.reg_no || name)}`),
        });
      });
      unwrapList(leadRes).slice(0, 5).forEach((l) => {
        results.push({
          kind: 'Lead',
          title: l.name || 'Lead',
          sub: [l.stage, l.course_title || l.target_course].filter(Boolean).join(' · '),
          run: () => navigate(`/leads?stage=${encodeURIComponent(l.stage || '')}`),
        });
      });
      setApiResults(results);
    }, 300);
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current); };
  }, [query, open, selectedBranchId, navigate]);

  const entries = useMemo(() => {
    const term = query.trim().toLowerCase();
    const pages = COMMAND_PAGES
      .filter((p) => roleAllows(p.roles, activeRole))
      .map((p) => ({ kind: 'Page', title: p.label, sub: p.path, run: () => navigate(p.path) }));
    const actions = QUICK_ACTIONS
      .filter((a) => roleAllows(a.roles, activeRole))
      .map((a) => ({ kind: 'Action', title: a.label, sub: a.hint, run: () => navigate(a.path) }));
    const all = [...pages, ...actions, ...apiResults];
    if (!term) return all.slice(0, 12);
    return all.filter((e) => `${e.title} ${e.sub} ${e.kind}`.toLowerCase().includes(term)).slice(0, 12);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, activeRole, apiResults]);

  useEffect(() => { setActiveIndex(0); }, [entries.length]);

  const runEntry = (entry) => {
    onClose?.();
    entry?.run?.();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((i) => Math.min(i + 1, entries.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      runEntry(entries[activeIndex]);
    }
  };

  let flatIndex = -1;

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" aria-label="Command palette">
      <DialogContent sx={{ p: 2, pt: 2.5 }}>
        <TextField
          autoFocus
          fullWidth
          size="small"
          placeholder="Jump to a page, student, lead, or run an action…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start"><SearchIcon color="action" /></InputAdornment>
            ),
          }}
        />
        <Box sx={{ mt: 1.5, maxHeight: 380, overflowY: 'auto' }}>
          {entries.length === 0 ? (
            <Typography color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
              No matches{query.trim() ? ` for “${query.trim()}”` : ''}.
            </Typography>
          ) : (
            <List disablePadding>
              {['Page', 'Action', 'Student', 'Lead'].map((kind) => {
                const group = entries.filter((e) => e.kind === kind);
                if (!group.length) return null;
                return (
                  <React.Fragment key={kind}>
                    <ListSubheader sx={{ bgcolor: 'transparent', lineHeight: '28px' }}>{kind}s</ListSubheader>
                    {group.map((entry) => {
                      flatIndex += 1;
                      const idx = flatIndex;
                      return (
                        <ListItemButton
                          key={`${entry.kind}-${entry.title}-${idx}`}
                          selected={idx === activeIndex}
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => runEntry(entry)}
                        >
                          <ListItemText
                            primary={entry.title}
                            secondary={entry.sub}
                            primaryTypographyProps={{ fontWeight: 600 }}
                          />
                          <Typography variant="caption" color="text.secondary">{entry.kind}</Typography>
                        </ListItemButton>
                      );
                    })}
                  </React.Fragment>
                );
              })}
            </List>
          )}
        </Box>
      </DialogContent>
    </Dialog>
  );
};
