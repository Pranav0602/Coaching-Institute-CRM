import React, { useEffect, useMemo, useState } from 'react';
import {
  Box, Button, Card, CardContent, Chip, Grid, Table, TableBody,
  TableCell, TableContainer, TableHead, TablePagination, TableRow,
  TableSortLabel, TextField, Typography, IconButton, Skeleton,
} from '@mui/material';
import Add from '@mui/icons-material/Add';
import DeleteOutline from '@mui/icons-material/DeleteOutline';

// `actions` renders arbitrary header controls (e.g. Refresh + primary CTA)
// beside the optional single `action` button, so primary actions live in the
// header instead of below tables.
export const PageHeader = ({ title, subtitle, action, onAction, actions }) => (
  <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
    <Box>
      <Typography variant="h4" sx={{ fontWeight: 800 }}>{title}</Typography>
      <Typography color="text.secondary">{subtitle}</Typography>
    </Box>
    {(actions || action) && (
      <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
        {actions}
        {action && <Button variant="contained" startIcon={<Add />} onClick={onAction}>{action}</Button>}
      </Box>
    )}
  </Box>
);

export const MetricCards = ({ items }) => (
  <Grid container spacing={2.5} sx={{ mb: 3 }}>
    {items.map((item) => (
      <Grid item xs={12} sm={6} md={12 / items.length} key={item.label}>
        <Card><CardContent>
          <Typography variant="body2" color="text.secondary" sx={{ fontWeight: 600 }}>{item.label}</Typography>
          <Typography variant="h4" sx={{ fontWeight: 800, my: 0.5 }}>
            {item.value === null || item.value === undefined || item.value === '' ? '—' : item.value}
          </Typography>
          {item.note && <Typography variant="caption" color={item.color || 'text.secondary'}>{item.note}</Typography>}
        </CardContent></Card>
      </Grid>
    ))}
  </Grid>
);

const compareValues = (a, b) => {
  const av = a ?? '';
  const bv = b ?? '';
  if (typeof av === 'number' && typeof bv === 'number') return av - bv;
  const aDate = Date.parse(av);
  const bDate = Date.parse(bv);
  if (!Number.isNaN(aDate) && !Number.isNaN(bDate) && /^\d{4}-\d{2}/.test(String(av))) return aDate - bDate;
  return String(av).localeCompare(String(bv), undefined, { numeric: true, sensitivity: 'base' });
};

// Shared table with horizontal-overflow wrapping, a sticky header, optional
// column sorting (column.sortable + optional column.getSortValue), an
// optional search box, and built-in pagination once rows exceed one page.
export const DataTable = ({
  title, columns, rows = [], actionLabel, onAction, onDelete, loading,
  emptyMessage = 'No records yet.', searchable = false,
}) => {
  const showDelete = typeof onDelete === 'function';
  const [sort, setSort] = useState({ key: null, direction: 'asc' });
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const pageSize = 25;

  useEffect(() => { setPage(0); }, [rows, search, sort]);

  const processedRows = useMemo(() => {
    let result = [...rows];
    const term = search.trim().toLowerCase();
    if (searchable && term) {
      result = result.filter((row) => columns.some((column) => {
        const raw = column.getSortValue ? column.getSortValue(row) : row[column.key];
        return String(raw ?? '').toLowerCase().includes(term)
          || String(row[column.key] ?? '').toLowerCase().includes(term);
      }));
    }
    if (sort.key) {
      const column = columns.find((c) => c.key === sort.key);
      const accessor = column?.getSortValue || ((row) => row[sort.key]);
      const factor = sort.direction === 'asc' ? 1 : -1;
      result.sort((a, b) => factor * compareValues(accessor(a), accessor(b)));
    }
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, search, sort, searchable]);

  const pagedRows = processedRows.slice(page * pageSize, page * pageSize + pageSize);

  const toggleSort = (key) => {
    setSort((prev) => (
      prev.key === key
        ? { key, direction: prev.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' }
    ));
  };

  return (
    <Card sx={{ overflow: 'hidden' }}>
      {(title || actionLabel || searchable) && (
        <Box sx={{ p: 2.5, pb: 1.5, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
          {title && <Typography variant="h6" sx={{ fontWeight: 700 }}>{title}</Typography>}
          <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', ml: 'auto' }}>
            {searchable && (
              <TextField
                size="small"
                label="Search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                sx={{ minWidth: 200 }}
              />
            )}
            {actionLabel && <Button size="small" onClick={onAction}>{actionLabel}</Button>}
          </Box>
        </Box>
      )}
      <TableContainer sx={{ overflowX: 'auto' }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              {columns.map((column) => {
                const sortable = Boolean(column.sortable);
                const active = sort.key === column.key;
                return (
                  <TableCell
                    key={column.key}
                    sx={{ fontWeight: 700, bgcolor: 'background.paper' }}
                    sortDirection={active ? (sort.direction === 'asc' ? 'asc' : 'desc') : false}
                    aria-sort={active ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined}
                  >
                    {sortable ? (
                      <TableSortLabel
                        active={active}
                        direction={active ? sort.direction : 'asc'}
                        onClick={() => toggleSort(column.key)}
                      >
                        {column.label}
                      </TableSortLabel>
                    ) : column.label}
                  </TableCell>
                );
              })}
              {showDelete && <TableCell align="right" sx={{ fontWeight: 700, bgcolor: 'background.paper' }}>Actions</TableCell>}
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              Array.from({ length: 5 }).map((_, rowIndex) => (
                <TableRow key={`skeleton-${rowIndex}`}>
                  {columns.map((column) => (
                    <TableCell key={column.key}><Skeleton height={24} /></TableCell>
                  ))}
                  {showDelete && <TableCell align="right"><Skeleton height={24} width={40} sx={{ ml: 'auto' }} /></TableCell>}
                </TableRow>
              ))
            ) : pagedRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length + (showDelete ? 1 : 0)} align="center">
                  <Typography color="text.secondary" sx={{ py: 3 }}>{emptyMessage}</Typography>
                </TableCell>
              </TableRow>
            ) : (
              pagedRows.map((row, index) => (
                <TableRow key={row.id ?? index} hover>
                  {columns.map((column) => {
                    const value = row[column.key];
                    return (
                      <TableCell key={column.key}>
                        {value === null || value === undefined || value === ''
                          ? '—'
                          : column.chip
                            ? <Chip label={value} size="small" color={column.chip(value)} />
                            : value}
                      </TableCell>
                    );
                  })}
                  {showDelete && (
                    <TableCell align="right">
                      <IconButton size="small" onClick={() => onDelete(row)} aria-label="delete">
                        <DeleteOutline fontSize="small" color="error" />
                      </IconButton>
                    </TableCell>
                  )}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>
      {!loading && processedRows.length > pageSize && (
        <TablePagination
          component="div"
          count={processedRows.length}
          page={page}
          onPageChange={(_, p) => setPage(p)}
          rowsPerPage={pageSize}
          rowsPerPageOptions={[pageSize]}
        />
      )}
    </Card>
  );
};

export const SimplePage = ({
  title, subtitle, metrics, tableTitle, columns, rows, action, onAction,
  loading, onDelete, emptyMessage, error, errorDetail, onRetry, children,
  headerActions, searchable = false,
}) => (
  <Box>
    <PageHeader title={title} subtitle={subtitle} action={action} onAction={onAction} actions={headerActions} />
    {error && (
      <Card sx={{ mb: 2, p: 2, borderLeft: '4px solid', borderLeftColor: 'error.main', bgcolor: 'error.50' }}>
        <Typography color="error" variant="body2" sx={{ fontWeight: 700 }}>
          {typeof error === 'string' ? error : 'Could not load data from the server.'}
        </Typography>
        {errorDetail && (
          <Typography color="error" variant="caption" sx={{ display: 'block', mt: 0.5 }}>
            {errorDetail}
          </Typography>
        )}
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
          Please make sure the API is running at {import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'} and you are logged in.
        </Typography>
        {onRetry && <Button size="small" variant="outlined" color="error" sx={{ mt: 1 }} onClick={onRetry}>Retry</Button>}
      </Card>
    )}
    {metrics && !loading && !error && <MetricCards items={metrics} />}
    {metrics && loading && <MetricCards items={metrics.map((m) => ({ ...m, value: '—' }))} />}
    {children !== undefined ? (
      children
    ) : (
      <DataTable
        title={tableTitle}
        columns={columns || []}
        rows={rows || []}
        actionLabel={typeof action === 'string' && tableTitle ? 'View all' : undefined}
        onAction={onAction}
        onDelete={onDelete}
        loading={loading}
        searchable={searchable}
        emptyMessage={error ? 'No data available due to load error. Fix the error and retry.' : emptyMessage}
      />
    )}
  </Box>
);
