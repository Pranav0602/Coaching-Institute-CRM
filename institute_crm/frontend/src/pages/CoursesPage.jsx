import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Box, Button, Card, Chip, Table, TableHead, TableBody, TableRow, TableCell, Typography,
} from '@mui/material';
import { Visibility } from '@mui/icons-material';
import { PageHeader, MetricCards } from './PageLayout';
import { AddRecordModal } from '../components/modals/AddRecordModal';
import { SyllabusViewerDrawer } from '../components/syllabus/SyllabusViewerDrawer';
import { useBranch } from '../context/BranchContext';
import api, { unwrapList } from '../services/api';

export const CoursesPage = () => {
  const [courses, setCourses] = useState([]);
  const [summary, setSummary] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState('');
  const [showModal, setShowModal] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedCourse, setSelectedCourse] = useState(null);
  const [syllabus, setSyllabus] = useState(null);
  const [syllabusLoading, setSyllabusLoading] = useState(false);

  // Branch scope comes solely from the top-nav selection; no per-section branch filter.
  const { selectedBranchId, isSuperAdmin } = useBranch() || {};
  // Monotonic request id: a slower response for a previously selected branch
  // can never overwrite the currently selected branch.
  const requestSeq = useRef(0);

  const fetchCourses = useCallback(() => {
    // Super admins are always branch-scoped; never fetch/show all branches at once.
    if (isSuperAdmin && !selectedBranchId) { requestSeq.current += 1; setCourses([]); setSummary([]); setLoading(false); return; }
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    setErrorDetail('');
    const branchParams = selectedBranchId ? { branch_id: selectedBranchId } : {};
    Promise.all([
      api.get('/academics/courses/', { params: branchParams }),
      api.get('/academics/courses/summary/', { params: branchParams }).catch(() => ({ data: [] })),
    ])
      .then(([courseRes, summaryRes]) => {
        if (seq !== requestSeq.current) return;
        setCourses(unwrapList(courseRes));
        setSummary(unwrapList(summaryRes));
      })
      .catch((err) => {
        if (seq !== requestSeq.current) return;
        setCourses([]);
        setSummary([]);
        setError(err?.detail || 'Could not load courses.');
        setErrorDetail(err?.message || err?.errors?.detail || '');
      })
      .finally(() => { if (seq === requestSeq.current) setLoading(false); });
  }, [selectedBranchId, isSuperAdmin]);

  useEffect(() => {
    fetchCourses();
  }, [fetchCourses]);

  // clear/refresh syllabus drawer state when the selected branch changes
  useEffect(() => {
    setDrawerOpen(false);
    setSelectedCourse(null);
    setSyllabus(null);
    setSyllabusLoading(false);
  }, [selectedBranchId]);

  // summary rows are keyed by course and carry batch/enrolment counts
  const summaryFor = (courseId) =>
    summary.find((s) => s.course_id === courseId || s.id === courseId) || {};

  const activeCourses = courses.length;
  const liveBatches = summary.reduce((sum, s) => sum + (s.batch_count ?? s.batches ?? 0), 0);
  const totalEnrolments = summary.reduce(
    (sum, s) => sum + (s.enrolment_count ?? s.enrolments ?? 0),
    0
  );

  const metrics = [
    { label: 'Active Courses', value: activeCourses },
    { label: 'Live Batches', value: liveBatches },
    { label: 'Total Enrolments', value: totalEnrolments },
  ];

  const handleSubmit = async (data) => {
    const listFromText = (value) => String(value || '').split(',').map((s) => s.trim()).filter(Boolean);
    await api.post('/academics/courses/', {
      ...data,
      duration_months: data.duration_months ? Number(data.duration_months) : undefined,
      total_fee: data.total_fee ? Number(data.total_fee) : undefined,
      software_options: listFromText(data.software_options),
      mandatory_softwares: listFromText(data.mandatory_softwares),
      selectable_software_count: data.selectable_software_count === '' || data.selectable_software_count === undefined ? null : Number(data.selectable_software_count),
      domain_options: listFromText(data.domain_options),
      mandatory_domains: listFromText(data.mandatory_domains),
      selectable_domain_count: data.selectable_domain_count === '' || data.selectable_domain_count === undefined ? null : Number(data.selectable_domain_count),
    });
    setShowModal(false);
    fetchCourses();
  };

  const handleDelete = async (course) => {
    if (!window.confirm(`Delete course "${course.title}"? This is a soft delete.`)) return;
    await api.delete(`/academics/courses/${course.id}/`);
    fetchCourses();
  };

  const handleViewSyllabus = async (course) => {
    setSelectedCourse(course);
    setSyllabus(null);
    setDrawerOpen(true);
    setSyllabusLoading(true);
    try {
      const res = await api.get(`/academics/courses/${course.id}/syllabus/`);
      const data = res?.data ?? res;
      if (data && data.id) setSyllabus(data);
    } catch {
      setSyllabus(null);
    } finally {
      setSyllabusLoading(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Academic Courses"
        subtitle="Course catalogue, capacity, and current enrolments."
        action="Add Course"
        onAction={() => setShowModal(true)}
      />
      {!loading && !error && <MetricCards items={metrics} />}

      <Card sx={{ overflow: 'hidden' }}>
        <Box sx={{ p: 2.5, pb: 1.5 }}>
          <Typography variant="h6" fontWeight={700}>Course catalogue</Typography>
        </Box>
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Code</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Course</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Field of Engineering</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Duration</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Total Fee</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Software selection</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Syllabus</TableCell>
                <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {courses.map((c) => (
                <TableRow key={c.id} hover>
                  <TableCell>{c.code}</TableCell>
                  <TableCell><Typography variant="body2" fontWeight={600}>{c.title}</Typography></TableCell>
                  <TableCell>{c.field_of_engineering || '—'}</TableCell>
                  <TableCell>{c.duration_months ? `${c.duration_months} months` : '—'}</TableCell>
                  <TableCell>{c.total_fee !== null && c.total_fee !== undefined ? `Rs.${Number(c.total_fee).toLocaleString('en-IN')}` : '—'}</TableCell>
                  <TableCell>
                    {(c.software_options?.length || c.domain_options?.length)
                      ? `${c.software_options?.length || 0} software${c.selectable_software_count != null ? ` · pick ${c.selectable_software_count}` : ''}${c.domain_options?.length ? ` · ${c.domain_options.length} domains${c.selectable_domain_count != null ? ` pick ${c.selectable_domain_count}` : ''}` : ''}`
                      : '—'}
                  </TableCell>
                  <TableCell>
                    <Button size="small" variant="outlined" startIcon={<Visibility />} onClick={() => handleViewSyllabus(c)}>
                      View Syllabus
                    </Button>
                  </TableCell>
                  <TableCell align="right">
                    <Button size="small" color="error" onClick={() => handleDelete(c)}>Delete</Button>
                  </TableCell>
                </TableRow>
              ))}
              {courses.length === 0 && !loading && (
                <TableRow><TableCell colSpan={8} align="center"><Typography color="text.secondary" sx={{ py: 3 }}>No courses yet. Use “Add Course” to create the first one.</Typography></TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </Box>
      </Card>

      {summary.length > 0 && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="caption" color="text.secondary">
            Enrolment summary: {liveBatches} live batches • {totalEnrolments} active enrolments • {summary.filter((s) => summaryFor(s.course_id || s.id)).length} courses tracked.
          </Typography>
        </Box>
      )}

      <AddRecordModal
        open={showModal}
        onClose={() => setShowModal(false)}
        title="Add Course"
        fields={[
          { name: 'code', label: 'Code', required: true },
          { name: 'title', label: 'Title', required: true },
          { name: 'description', label: 'Description', type: 'textarea' },
          { name: 'duration_months', label: 'Duration (months)', type: 'number', required: true },
          { name: 'total_fee', label: 'Total Fee (₹)', type: 'number', required: true },
          {
            name: 'field_of_engineering',
            label: 'Field of Engineering',
            type: 'select',
            required: false,
            options: [
              { value: 'Mechanical CAD/CAM/CAE', label: 'Mechanical CAD/CAM/CAE' },
              { value: 'Civil CAD', label: 'Civil CAD' },
              { value: 'Electrical CAD', label: 'Electrical CAD' },
              { value: 'Design & BIM', label: 'Design & BIM' },
              { value: 'Data Science & AI/ML', label: 'Data Science & AI/ML' },
              { value: 'IT & Software Development', label: 'IT & Software Development' },
              { value: 'Cloud Computing', label: 'Cloud Computing' },
            ],
          },
          { name: 'software_options', label: 'Software options (comma-separated)', required: false },
          { name: 'mandatory_softwares', label: 'Mandatory softwares (comma-separated)', required: false },
          { name: 'selectable_software_count', label: 'Selectable software count', type: 'number', required: false },
          { name: 'domain_options', label: 'Domain options (comma-separated)', required: false },
          { name: 'mandatory_domains', label: 'Mandatory domains (comma-separated)', required: false },
          { name: 'selectable_domain_count', label: 'Selectable domain count', type: 'number', required: false },
        ]}
        onSubmit={handleSubmit}
      />
      <SyllabusViewerDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        course={selectedCourse}
        syllabus={syllabus}
        loading={syllabusLoading}
      />
      {error && (
        <Box sx={{ mt: 2 }}>
          <Chip label={error} color="error" />
          {errorDetail && <Typography variant="caption" display="block">{errorDetail}</Typography>}
          <Button size="small" onClick={fetchCourses}>Retry</Button>
        </Box>
      )}
    </>
  );
};
