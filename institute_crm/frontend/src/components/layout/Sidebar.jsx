import React, { useState, useEffect } from 'react';
import {
  Drawer, List, ListItem, ListItemButton, ListItemIcon, ListItemText,
  Box, Typography, Divider, Chip, Button, IconButton, Tooltip, useMediaQuery,
} from '@mui/material';
import {
  Dashboard, People, School, Assignment, EventNote,
  AttachMoney, Analytics, MenuBook, Badge,
  SupportAgent, Quiz, ReceiptLong, FiberManualRecord, LibraryBooks, PersonAdd,
  WorkOutline, Campaign, ChevronLeft, ChevronRight,
} from '@mui/icons-material';
import { useAuth, ROLES } from '../../context/AuthContext';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { PIPELINE_STAGES, STAGE_COLORS } from '../../constants/pipeline';

export const DRAWER_WIDTH = 260;
export const DRAWER_COLLAPSED_WIDTH = 72;
// Below the md breakpoint the navigation becomes an overlay (temporary)
// drawer; on desktop it is a persistent rail that can collapse to icons.
export const SIDEBAR_MOBILE_QUERY = '(max-width: 899.95px)';

export const Sidebar = ({ open, onClose, collapsed = false, onToggleCollapse }) => {
  const { activeRole } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [stageCounts, setStageCounts] = useState({});
  const isMobile = useMediaQuery(SIDEBAR_MOBILE_QUERY);
  const railCollapsed = collapsed && !isMobile;
  const drawerWidth = railCollapsed ? DRAWER_COLLAPSED_WIDTH : DRAWER_WIDTH;

  const isLeadDesk = activeRole === ROLES.RECEPTIONIST || activeRole === ROLES.ADMISSION_COUNSELOR;

  useEffect(() => {
    if (!isLeadDesk) {
      setStageCounts({});
      return;
    }
    let cancelled = false;
    api.get('/crm/leads/stage-counts/')
      .then(res => {
        const d = res.data || res;
        if (!cancelled && d && typeof d === 'object') setStageCounts(d);
      })
      .catch(() => { if (!cancelled) setStageCounts({}); });
    return () => { cancelled = true; };
  }, [isLeadDesk, location.pathname]);

  // Menu items grouped into collapsible sections so long role menus scan as
  // Overview / Admissions / Academics / Finance / Placements instead of one
  // flat list. Item labels and paths are unchanged from the flat menu.
  const getRoleMenuGroups = () => {
    const G = (label, items) => ({ label, items });
    switch (activeRole) {
      case ROLES.SUPER_ADMIN:
        return [
          G('Overview', [
            { text: 'Overview Dashboard', icon: <Dashboard />, path: '/' },
          ]),
          G('Admissions & CRM', [
            { text: 'Lead Management CRM', icon: <SupportAgent />, path: '/leads' },
            { text: 'Scheduled Follow-ups', icon: <EventNote />, path: '/followups' },
          ]),
          G('Academics', [
            { text: 'Academic Courses', icon: <MenuBook />, path: '/courses' },
            { text: 'Course Syllabi', icon: <MenuBook />, path: '/course-syllabi' },
            { text: 'Batches Progress', icon: <School />, path: '/batches' },
            { text: 'Assignments & Submissions', icon: <Assignment />, path: '/assignments' },
            { text: 'Exams & Performance', icon: <Quiz />, path: '/exams' },
            { text: 'Knowledge Base', icon: <LibraryBooks />, path: '/knowledge-base' },
            { text: 'Students Directory', icon: <People />, path: '/students' },
            { text: 'Staff Members', icon: <Badge />, path: '/teachers' },
          ]),
          G('Finance', [
            { text: 'Financial Accounts', icon: <AttachMoney />, path: '/finance' },
            { text: 'Reports & Analytics', icon: <Analytics />, path: '/reports' },
          ]),
          G('Placements', [
            { text: 'Job Offers & Placements', icon: <WorkOutline />, path: '/placements' },
            { text: 'Placement Alerts', icon: <Campaign />, path: '/placement-alerts' },
          ]),
        ];
      case ROLES.BRANCH_ADMIN:
        return [
          G('Overview', [
            { text: 'Branch Dashboard', icon: <Dashboard />, path: '/' },
          ]),
          G('Admissions & CRM', [
            { text: 'Scheduled Follow-ups', icon: <EventNote />, path: '/followups' },
          ]),
          G('Academics', [
            { text: 'Students & Batches', icon: <People />, path: '/students' },
            { text: 'Teachers & Staff', icon: <Badge />, path: '/teachers' },
            { text: 'Timetables', icon: <EventNote />, path: '/timetable' },
            { text: 'Batches Progress', icon: <School />, path: '/batches' },
            { text: 'Assignments & Submissions', icon: <Assignment />, path: '/assignments' },
            { text: 'Exams & Performance', icon: <Quiz />, path: '/exams' },
            { text: 'Create Course', icon: <MenuBook />, path: '/create-course' },
            { text: 'Create Batch', icon: <School />, path: '/create-batch' },
            { text: 'Course Syllabi', icon: <MenuBook />, path: '/course-syllabi' },
            { text: 'Knowledge Base', icon: <LibraryBooks />, path: '/knowledge-base' },
          ]),
          G('Finance', [
            { text: 'Branch Revenue', icon: <AttachMoney />, path: '/finance' },
          ]),
          G('Placements', [
            { text: 'Job Offers & Placements', icon: <WorkOutline />, path: '/placements' },
            { text: 'Placement Alerts', icon: <Campaign />, path: '/placement-alerts' },
          ]),
        ];
      case ROLES.ADMISSION_COUNSELOR: // legacy alias - same desk as RECEPTIONIST
        return [
          G('Overview', [
            { text: 'Reception Desk', icon: <Dashboard />, path: '/' },
          ]),
          G('Admissions & CRM', [
            { text: 'Students Directory', icon: <People />, path: '/students' },
            { text: 'Scheduled Follow-ups', icon: <EventNote />, path: '/followups' },
            { text: 'Lead Conversion', icon: <School />, path: '/convert' },
          ]),
          G('Academics', [
            { text: 'Course Syllabi', icon: <MenuBook />, path: '/course-syllabi' },
            { text: 'Knowledge Base', icon: <LibraryBooks />, path: '/knowledge-base' },
          ]),
        ];
      case ROLES.RECEPTIONIST:
        // Reception runs the former admission-counselor desk plus direct student
        // onboarding and the student directory. Pipeline stages are rendered below.
        // Receptionists may CREATE batches (not edit/assign-teachers/delete).
        return [
          G('Overview', [
            { text: 'Reception Desk', icon: <Dashboard />, path: '/' },
          ]),
          G('Admissions & CRM', [
            { text: 'Students Directory', icon: <People />, path: '/students' },
            { text: 'Scheduled Follow-ups', icon: <EventNote />, path: '/followups' },
            { text: 'Lead Conversion', icon: <School />, path: '/convert' },
          ]),
          G('Academics', [
            { text: 'Create Batch', icon: <School />, path: '/create-batch' },
            { text: 'Course Syllabi', icon: <MenuBook />, path: '/course-syllabi' },
            { text: 'Knowledge Base', icon: <LibraryBooks />, path: '/knowledge-base' },
          ]),
        ];
      case ROLES.TEACHER:
        return [
          G('Overview', [
            { text: 'Teacher Portal', icon: <Dashboard />, path: '/' },
          ]),
          G('Academics', [
            { text: 'Today Lectures & Attendance', icon: <EventNote />, path: '/attendance' },
            { text: 'Assignments & Evaluation', icon: <Assignment />, path: '/assignments' },
            { text: 'Study Materials Upload', icon: <MenuBook />, path: '/materials' },
            { text: 'Exams & Marks', icon: <Quiz />, path: '/exams' },
          ]),
        ];
      case ROLES.STUDENT:
        return [
          G('Overview', [
            { text: 'Student Portal', icon: <Dashboard />, path: '/' },
          ]),
          G('Academics', [
            { text: 'Class Timetable', icon: <EventNote />, path: '/timetable' },
            { text: 'My Assignments', icon: <Assignment />, path: '/assignments' },
            // No /marks or /fees routes exist; every other tap fell through to `*`
            // and bounced to `/` with no explanation. Point at the real pages.
            { text: 'Exam Performance', icon: <Quiz />, path: '/exams' },
            { text: 'Study Materials', icon: <MenuBook />, path: '/materials' },
          ]),
          G('Placements', [
            { text: 'Placements', icon: <WorkOutline />, path: '/placements' },
          ]),
          G('Finance', [
            { text: 'Fee Receipts', icon: <ReceiptLong />, path: '/finance' },
          ]),
        ];
      case ROLES.HR:
        return [
          G('Overview', [
            { text: 'HR Dashboard', icon: <Dashboard />, path: '/' },
          ]),
          G('Placements', [
            { text: 'Job Offers & Placements', icon: <WorkOutline />, path: '/placements' },
            { text: 'Placement Alerts', icon: <Campaign />, path: '/placement-alerts' },
            { text: 'Student Placement Directory', icon: <People />, path: '/placement-students' },
          ]),
          G('Academics', [
            { text: 'Students Directory', icon: <People />, path: '/students' },
          ]),
        ];
      case ROLES.PARENT:
        // No dedicated child-attendance/marks/fees routes exist; the ParentDashboard
        // at `/` renders the child's attendance, scores and dues. Listing dead
        // paths only bounced to `/` via the `*` route, so keep the single entry.
        return [
          G('Overview', [
            { text: 'Parent Portal', icon: <Dashboard />, path: '/' },
          ]),
        ];
      case ROLES.ACCOUNTANT:
        // No /collection, /installments, /receipts or /refunds routes exist; the
        // FinancePage at `/finance` covers collection, installments, receipts and
        // refunds. Listing dead paths only bounced to `/` via the `*` route.
        return [
          G('Overview', [
            { text: 'Accountant Desk', icon: <Dashboard />, path: '/' },
          ]),
          G('Finance', [
            { text: 'Financial Accounts', icon: <AttachMoney />, path: '/finance' },
            { text: 'Reports & Analytics', icon: <Analytics />, path: '/reports' },
          ]),
        ];
      default:
        return [G('Overview', [{ text: 'Dashboard', icon: <Dashboard />, path: '/' }])];
    }
  };

  const menuGroups = getRoleMenuGroups();

  const pipelineItems = PIPELINE_STAGES.map((stage) => ({
    stage,
    path: `/pipeline/${encodeURIComponent(stage)}`,
    count: stageCounts[stage] || 0,
  }));

  const handleNavigate = (path) => {
    navigate(path);
    if (isMobile) onClose?.();
  };

  const renderMenuItem = (item) => (
    <ListItem key={item.path} disablePadding sx={{ mb: 0.5 }}>
      <ListItemButton
        component={NavLink}
        to={item.path}
        end={item.path === '/'}
        selected={item.path === '/' ? location.pathname === '/' : location.pathname.startsWith(item.path)}
        onClick={() => { if (isMobile) onClose?.(); }}
        sx={{
          borderRadius: 2,
          justifyContent: railCollapsed ? 'center' : 'flex-start',
          px: railCollapsed ? 1 : 1.5,
          '&.Mui-selected': {
            backgroundColor: 'primary.main',
            color: 'primary.contrastText',
            '& .MuiListItemIcon-root': { color: 'primary.contrastText' },
          },
          '&:hover': { backgroundColor: 'action.hover' },
        }}
      >
        <ListItemIcon sx={{ minWidth: railCollapsed ? 0 : 40, color: 'text.secondary', justifyContent: 'center' }}>
          {railCollapsed ? <Tooltip title={item.text} placement="right">{item.icon}</Tooltip> : item.icon}
        </ListItemIcon>
        {!railCollapsed && (
          <ListItemText
            primary={item.text}
            primaryTypographyProps={{ fontSize: '0.9rem', fontWeight: 600 }}
          />
        )}
      </ListItemButton>
    </ListItem>
  );

  return (
    <Drawer
      variant={isMobile ? 'temporary' : 'persistent'}
      open={isMobile ? Boolean(open) : true}
      onClose={onClose}
      ModalProps={{ keepMounted: isMobile }}
      sx={{
        width: drawerWidth,
        flexShrink: 0,
        '& .MuiDrawer-paper': {
          width: drawerWidth,
          boxSizing: 'border-box',
          borderRight: '1px solid',
          borderColor: 'divider',
          backgroundColor: 'background.paper',
          transition: 'width 0.2s ease-in-out',
        },
      }}
    >
      <Box sx={{ p: railCollapsed ? 1.5 : 2.5, display: 'flex', alignItems: 'center', justifyContent: railCollapsed ? 'center' : 'space-between', gap: 1 }}>
        {!railCollapsed && (
          <Chip
            label={`${activeRole.replaceAll('_', ' ')} MODE`}
            color="secondary"
            size="small"
            sx={{ fontWeight: 700, borderRadius: 2 }}
          />
        )}
        {!isMobile && onToggleCollapse && (
          <IconButton
            size="small"
            onClick={onToggleCollapse}
            aria-label={railCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            sx={{ color: 'text.secondary' }}
          >
            {railCollapsed ? <ChevronRight /> : <ChevronLeft />}
          </IconButton>
        )}
      </Box>
      <Divider />
      {isLeadDesk && !railCollapsed && (
        <Box sx={{ px: 2, pt: 1.5 }}>
          <Button
            fullWidth
            variant="contained"
            color="secondary"
            startIcon={<PersonAdd />}
            onClick={() => handleNavigate('/students?add=1')}
            sx={{ borderRadius: 2, fontWeight: 700 }}
          >
            Add New Student
          </Button>
        </Box>
      )}
      {isLeadDesk && railCollapsed && (
        <Box sx={{ px: 1, pt: 1.5, display: 'flex', justifyContent: 'center' }}>
          <Tooltip title="Add New Student" placement="right">
            <IconButton color="secondary" onClick={() => handleNavigate('/students?add=1')} aria-label="Add New Student">
              <PersonAdd />
            </IconButton>
          </Tooltip>
        </Box>
      )}
      <List sx={{ px: railCollapsed ? 1 : 1.5, py: 1, flexGrow: 1 }}>
        {menuGroups.map((group) => (
          <React.Fragment key={group.label}>
            {!railCollapsed && (
              <ListItem disablePadding sx={{ pl: 1.5, pt: 1.5, pb: 0.5 }}>
                <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700, fontSize: '0.68rem', letterSpacing: 1.2 }}>
                  {group.label}
                </Typography>
              </ListItem>
            )}
            {group.items.map(renderMenuItem)}
          </React.Fragment>
        ))}

        {isLeadDesk && (
          <>
            {!railCollapsed && (
              <ListItem disablePadding sx={{ pl: 1.5, pt: 1, pb: 0.5 }}>
                <Typography variant="overline" color="text.secondary" sx={{ fontWeight: 700, fontSize: '0.68rem', letterSpacing: 1.2 }}>
                  Lead Pipeline
                </Typography>
              </ListItem>
            )}
            {pipelineItems.map(({ stage, path, count }) => (
              <ListItem key={stage} disablePadding sx={{ mb: 0.5 }}>
                <ListItemButton
                  selected={location.pathname === path}
                  onClick={() => handleNavigate(path)}
                  sx={{
                    borderRadius: 2,
                    justifyContent: railCollapsed ? 'center' : 'flex-start',
                    px: railCollapsed ? 1 : 1.5,
                    '&.Mui-selected': {
                      backgroundColor: 'primary.main',
                      color: 'primary.contrastText',
                      '& .MuiListItemIcon-root': { color: 'primary.contrastText' },
                    },
                  }}
                >
                  <ListItemIcon sx={{ minWidth: railCollapsed ? 0 : 40, justifyContent: 'center' }}>
                    <FiberManualRecord sx={{ color: STAGE_COLORS[stage], fontSize: 12 }} />
                  </ListItemIcon>
                  {!railCollapsed && (
                    <>
                      <ListItemText
                        primary={stage}
                        primaryTypographyProps={{ fontSize: '0.85rem', fontWeight: 500 }}
                      />
                      <Chip
                        label={count}
                        size="small"
                        sx={{
                          height: 20,
                          minWidth: 20,
                          fontSize: '0.68rem',
                          bgcolor: STAGE_COLORS[stage],
                          color: '#fff',
                        }}
                      />
                    </>
                  )}
                </ListItemButton>
              </ListItem>
            ))}
          </>
        )}
      </List>
    </Drawer>
  );
};
