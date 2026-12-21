import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Grid, Card, CardContent, Typography, Box, Button, Chip, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper, LinearProgress, Skeleton
} from '@mui/material';
import {
  People, School, AttachMoney, TrendingUp, Business
} from '@mui/icons-material';
import { Line, Bar } from 'react-chartjs-2';
import {
  Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement, BarElement, Title, Tooltip, Legend
} from 'chart.js';
import api, { unwrapData } from '../../services/api';
import { useBranch } from '../../context/BranchContext';
import { Alert } from '@mui/material';
import { Link, useNavigate } from 'react-router-dom';
import { STAGE_COLORS, normalizeStage } from '../../constants/pipeline';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Title, Tooltip, Legend);

export const SuperAdminDashboard = () => {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Branch selection lives in the top navigation bar (BranchContext); every section
  // below renders from this single selected branch. No per-section branch filters,
  // and nothing is shown across all branches at once.
  const { selectedBranchId, selectedBranch, loading: branchesLoading } = useBranch() || {};

  // Monotonic request id: a slower response for a previously selected branch can
  // never overwrite the data of the currently selected branch.
  const requestSeq = useRef(0);

  const fetchDashboard = useCallback(() => {
    // Never fetch unscoped data: wait until a concrete branch is selected.
    if (!selectedBranchId) {
      requestSeq.current += 1;
      setData(null);
      setLoading(false);
      return;
    }
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    api.get('/analytics/dashboard/', { params: { branch_id: selectedBranchId } })
      .then((res) => { if (seq === requestSeq.current) setData(unwrapData(res)); })
      .catch((err) => {
        if (seq !== requestSeq.current) return;
        setError(err?.detail || 'Could not load dashboard analytics. Please make sure the API is running.');
        setData(null);
      })
      .finally(() => { if (seq === requestSeq.current) setLoading(false); });
  }, [selectedBranchId]);

  // Reload every section together whenever the selected branch changes.
  useEffect(() => { fetchDashboard(); }, [fetchDashboard]);

  if (branchesLoading || loading) {
    return (
      <Box sx={{ py: 2 }}>
        <Skeleton variant="text" width={340} height={44} />
        <Skeleton variant="text" width={260} height={24} sx={{ mb: 3 }} />
        <Grid container spacing={2.5}>
          {[0, 1, 2, 3].map((i) => (
            <Grid item xs={12} sm={6} md={3} key={i}>
              <Card><CardContent>
                <Skeleton variant="text" width="55%" height={20} />
                <Skeleton variant="text" width="70%" height={48} />
                <Skeleton variant="text" width="45%" height={18} />
              </CardContent></Card>
            </Grid>
          ))}
        </Grid>
      </Box>
    );
  }

  if (!selectedBranchId) {
    return (
      <Box sx={{ py: 4 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 1 }}>Select a branch</Typography>
        <Typography variant="body2" color="text.secondary">
          Choose a branch from the dropdown in the top navigation bar to view its dashboard data.
        </Typography>
      </Box>
    );
  }

  const cards = data?.cards || {};
  const branchPerformance = data?.charts?.branch_performance || [];
  const recentActivity = data?.charts?.recent_activity || [];
  const leadFunnel = data?.charts?.lead_funnel || [];
  const overdueFees = Number(cards.overdue_fees || 0);
  const pendingFees = Number(cards.pending_fees || 0);
  const funnelMax = Math.max(1, ...leadFunnel.map((row) => Number(row.count || 0)));

  const lineChartData = {
    labels: data?.charts?.growth_and_revenue?.map((d) => d.month) || [],
    datasets: [
      {
        label: 'Admissions Growth',
        data: data?.charts?.growth_and_revenue?.map((d) => d.admissions) || [],
        borderColor: '#6366F1',
        backgroundColor: 'rgba(99, 102, 241, 0.15)',
        fill: true,
        tension: 0.4,
      },
    ],
  };

  const barChartData = {
    labels: branchPerformance.map((d) => d.branch) || [],
    datasets: [
      {
        label: 'Revenue (INR)',
        data: branchPerformance.map((d) => Number(d.revenue || 0)),
        backgroundColor: '#10B981',
        borderRadius: 8,
      },
    ],
  };

  return (
    <Box>
      <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Super Admin Enterprise Dashboard</Typography>
          <Typography color="text.secondary">
            {selectedBranch
              ? `Showing data for ${selectedBranch.name}${selectedBranch.code ? ` (${selectedBranch.code})` : ''}`
              : 'Branch operations, revenue analytics, and system performance'}
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
          <Button size="small" variant="outlined" onClick={fetchDashboard} disabled={loading}>Refresh</Button>
          <Chip
            icon={<Business />}
            label={selectedBranch ? `Live branch scope — ${selectedBranch.name}` : 'Live branch scope'}
            color="success"
            variant="outlined"
          />
        </Box>
      </Box>
      {error && <Alert severity="error" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={fetchDashboard}>Retry</Button>}>{error}</Alert>}

      {!error && (overdueFees > 0 || pendingFees > 0) && (
        <Alert
          severity={overdueFees > 0 ? 'warning' : 'info'}
          sx={{ mb: 3 }}
          action={(
            <Box sx={{ display: 'flex', gap: 1 }}>
              <Button color="inherit" size="small" component={Link} to="/finance">Review fees</Button>
              <Button color="inherit" size="small" component={Link} to="/leads">Open pipeline</Button>
            </Box>
          )}
        >
          {overdueFees > 0
            ? `Action needed: ₹${overdueFees.toLocaleString()} in overdue fees at ${selectedBranch?.name || 'this branch'}.`
            : `₹${pendingFees.toLocaleString()} in pending fees${selectedBranch ? ` at ${selectedBranch.name}` : ''} — ${cards.open_leads ?? 0} open lead(s) in the pipeline.`}
        </Alert>
      )}

      {/* KPI Cards */}
      <Grid container spacing={2.5} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card onClick={() => navigate('/students')} sx={{ cursor: 'pointer', height: '100%', '&:hover': { borderColor: 'primary.main' }, background: 'linear-gradient(135deg, rgba(99,102,241,0.15) 0%, rgba(99,102,241,0.05) 100%)' }}>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Total Students</Typography>
                <People color="primary" />
              </Box>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>{cards.total_students ?? 0}</Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 700 }}>
                {cards.total_students ? 'Live count from database' : 'No students enrolled yet'}
              </Typography>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card onClick={() => navigate('/finance')} sx={{ cursor: 'pointer', height: '100%', '&:hover': { borderColor: 'success.main' }, background: 'linear-gradient(135deg, rgba(16,185,129,0.15) 0%, rgba(16,185,129,0.05) 100%)' }}>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Total Revenue</Typography>
                <AttachMoney color="secondary" />
              </Box>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>₹{(cards.total_fee_collection ?? 0).toLocaleString()}</Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 700 }}>
                {cards.total_fee_collection ? 'All-time collection' : 'No payments recorded yet'}
              </Typography>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card onClick={() => navigate('/batches')} sx={{ cursor: 'pointer', height: '100%', '&:hover': { borderColor: 'warning.main' }, background: 'linear-gradient(135deg, rgba(245,158,11,0.15) 0%, rgba(245,158,11,0.05) 100%)' }}>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Today Attendance</Typography>
                <TrendingUp color="warning" />
              </Box>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>
                {cards.todays_attendance_pct === null || cards.todays_attendance_pct === undefined
                  ? '—'
                  : `${cards.todays_attendance_pct}%`}
              </Typography>
              <Typography variant="caption" sx={{ color: cards.todays_attendance_pct === null ? 'text.secondary' : 'text.secondary', fontWeight: 700 }}>
                {cards.todays_attendance_pct === null
                  ? 'No data yet'
                  : (selectedBranch ? `At ${selectedBranch.name}` : 'At this branch')}
              </Typography>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} sm={6} md={3}>
          <Card onClick={() => navigate('/batches')} sx={{ cursor: 'pointer', height: '100%', '&:hover': { borderColor: 'info.main' }, background: 'linear-gradient(135deg, rgba(59,130,246,0.15) 0%, rgba(59,130,246,0.05) 100%)' }}>
            <CardContent>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Active Batches</Typography>
                <School color="info" />
              </Box>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>{cards.active_batches ?? 0}</Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 700 }}>
                {cards.active_batches ? `${cards.active_courses ?? 0} courses active` : 'No running batches yet'}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Analytics Charts */}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} md={7}>
          <Card sx={{ p: 2.5 }}>
            <Typography variant="h6" sx={{ mb: 2 }}>Monthly Student Admissions Trend</Typography>
            <Box sx={{ height: 300 }}>
              {lineChartData.labels.length > 0 ? (
                <Line data={lineChartData} options={{ responsive: true, maintainAspectRatio: false }} />
              ) : (
                <Typography variant="body2" color="text.secondary">
                  No admissions recorded in the last 6 months yet.
                </Typography>
              )}
            </Box>
          </Card>
        </Grid>

        <Grid item xs={12} md={5}>
          <Card sx={{ p: 2.5 }}>
            <Typography variant="h6" sx={{ mb: 2 }}>
              Revenue by Branch Campus{selectedBranch ? ` — ${selectedBranch.name}` : ''}
            </Typography>
            <Box sx={{ height: 300 }}>
              {branchPerformance.length > 0 ? (
                <Bar data={barChartData} options={{ responsive: true, maintainAspectRatio: false }} />
              ) : (
                <Typography variant="body2" color="text.secondary">
                  No branch revenue recorded yet.
                </Typography>
              )}
            </Box>
          </Card>
        </Grid>
      </Grid>

      {/* Lead funnel: each stage links into the filtered pipeline board */}
      {leadFunnel.length > 0 && (
        <Card sx={{ p: 2.5, mb: 4 }}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
            <Typography variant="h6">Lead Pipeline Funnel{selectedBranch ? ` — ${selectedBranch.name}` : ''}</Typography>
            <Button size="small" component={Link} to="/leads">Open Board →</Button>
          </Box>
          <Grid container spacing={2}>
            {leadFunnel.map((row) => {
              const stage = normalizeStage(row.stage);
              const count = Number(row.count || 0);
              return (
                <Grid item xs={12} sm={6} md={4} key={stage}>
                  <Box
                    component={Button}
                    onClick={() => navigate(`/leads?stage=${encodeURIComponent(stage)}`)}
                    sx={{
                      display: 'block', width: '100%', textAlign: 'left', textTransform: 'none',
                      color: 'text.primary', p: 1.5, border: '1px solid', borderColor: 'divider',
                      borderRadius: 2, '&:hover': { borderColor: 'primary.main', bgcolor: 'action.hover' },
                    }}
                  >
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                      <Typography variant="body2" sx={{ fontWeight: 600 }}>{stage}</Typography>
                      <Typography variant="body2" sx={{ fontWeight: 800 }}>{count}</Typography>
                    </Box>
                    <LinearProgress
                      variant="determinate"
                      value={Math.round((count / funnelMax) * 100)}
                      sx={{ height: 8, borderRadius: 4, bgcolor: 'action.hover', '& .MuiLinearProgress-bar': { bgcolor: STAGE_COLORS[stage] || 'primary.main' } }}
                    />
                  </Box>
                </Grid>
              );
            })}
          </Grid>
        </Card>
      )}

      {/* Recent Activity: scoped to the selected branch */}
      <Card sx={{ p: 2.5, mb: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>
          Recent Activity{selectedBranch ? ` — ${selectedBranch.name}` : ''}
        </Typography>
        {recentActivity.length === 0 ? (
          <Typography variant="body2" color="text.secondary">No recent activity for this branch.</Typography>
        ) : (
          recentActivity.map((item) => (
            <Box key={item.id} sx={{ py: 1, borderBottom: '1px solid', borderColor: 'divider', '&:last-child': { borderBottom: 0 } }}>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.title}</Typography>
              <Typography variant="caption" color="text.secondary">
                {[item.detail, item.batch, item.branch, item.date].filter(Boolean).join(' · ')}
              </Typography>
            </Box>
          ))
        )}
      </Card>

      {/* Batch Progress Quick Pulse */}
      <Card sx={{ p: 2.5, mb: 3, borderLeft: '4px solid #6366F1' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>Batch Progress Quick Pulse</Typography>
            <Typography variant="body2" color="text.secondary">
              Timeline, attendance, assignments and exam health{selectedBranch ? ` for ${selectedBranch.name}` : ''}.
            </Typography>
          </Box>
          <Button variant="contained" component={Link} to="/batches">Open Batches Progress</Button>
        </Box>
      </Card>

      {/* Branch table: scoped to the selected branch */}
      <Card sx={{ p: 2.5 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>
          Branch Campus Performance Matrix{selectedBranch ? ` — ${selectedBranch.name}` : ''}
        </Typography>
        <TableContainer component={Paper} elevation={0}>
          <Table>
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Branch Name</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Students</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Active Enrolments</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Revenue</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {branchPerformance.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={4} style={{ textAlign: 'center', color: 'text.secondary' }}>
                    No data yet
                  </TableCell>
                </TableRow>
              ) : (
                branchPerformance.map((row) => (
                  <TableRow key={row.branch_id}>
                    <TableCell>{row.branch}</TableCell>
                    <TableCell>{row.students ?? 0}</TableCell>
                    <TableCell>{row.active_enrolments ?? 0}</TableCell>
                    <TableCell>₹{Number(row.revenue || 0).toLocaleString()}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </TableContainer>
      </Card>
    </Box>
  );
};
