import React from 'react';
import { useAuth, ROLES } from '../../context/AuthContext';
import { HRPlacementsPage } from './HRPlacementsPage';
import { StudentPlacementsPage } from './StudentPlacementsPage';

// Single /placements route: students get their placement experience; HR and
// admins get job-offer management. Route-level guard still applies in App.jsx.
export const PlacementsPage = () => {
  const { activeRole } = useAuth();
  if (activeRole === ROLES.STUDENT) return <StudentPlacementsPage />;
  return <HRPlacementsPage />;
};

export default PlacementsPage;
