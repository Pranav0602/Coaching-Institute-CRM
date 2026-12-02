// Placements API client. Responses use the standard { success, data } envelope
// unwrapped by the axios interceptor; helpers here normalise list shapes.
import api, { unwrapList } from './api';

const P = '/placements';

export const placementsApi = {
  // job offers
  listOffers: (params) => api.get(`${P}/job-offers/`, { params }).then((r) => unwrapList(r)),
  getOffer: (id) => api.get(`${P}/job-offers/${id}/`).then((r) => r.data ?? r),
  createOffer: (payload) => api.post(`${P}/job-offers/`, payload).then((r) => r.data ?? r),
  updateOffer: (id, payload) => api.patch(`${P}/job-offers/${id}/`, payload).then((r) => r.data ?? r),
  deleteOffer: (id) => api.delete(`${P}/job-offers/${id}/`),
  setOfferStatus: (id, s) => api.post(`${P}/job-offers/${id}/set-status/`, { status: s }).then((r) => r.data ?? r),
  applicants: (id, params) => api.get(`${P}/job-offers/${id}/applicants/`, { params }).then((r) => unwrapList(r)),
  eligibleStudents: (id, params) => api.get(`${P}/job-offers/${id}/eligible-students/`, { params }).then((r) => unwrapList(r)),
  sendAlertForOffer: (id, payload) => api.post(`${P}/job-offers/${id}/send-alert/`, payload).then((r) => r.data ?? r),

  // student-facing
  eligibleOffers: (params) => api.get(`${P}/job-offers/eligible/`, { params }).then((r) => unwrapList(r)),
  interestedOffers: () => api.get(`${P}/job-offers/interested/`).then((r) => unwrapList(r)),
  appliedOffers: () => api.get(`${P}/job-offers/applied/`).then((r) => unwrapList(r)),
  markInterested: (id) => api.post(`${P}/job-offers/${id}/mark-interested/`, {}).then((r) => r.data ?? r),
  unmarkInterested: (id) => api.post(`${P}/job-offers/${id}/unmark-interested/`, {}),
  apply: (id, payload = {}) => api.post(`${P}/job-offers/${id}/apply/`, payload).then((r) => r.data ?? r),
  withdraw: (id) => api.post(`${P}/job-offers/${id}/withdraw/`, {}).then((r) => r.data ?? r),

  // applications
  setApplicationStatus: (id, payload) => api.patch(`${P}/applications/${id}/status/`, payload).then((r) => r.data ?? r),

  // placement profile
  myProfile: () => api.get(`${P}/my-profile/`).then((r) => r.data ?? r),
  updateMyProfile: (payload) => api.patch(`${P}/my-profile/`, payload).then((r) => r.data ?? r),
  mySummary: () => api.get(`${P}/my-summary/`).then((r) => r.data ?? r),
  studentPlacementSummary: (regNo) => api.get(`${P}/students/${encodeURIComponent(regNo)}/placement-summary/`).then((r) => r.data ?? r),
  updateStudentPlacement: (regNo, payload) => api.patch(`${P}/students/${encodeURIComponent(regNo)}/placement-status/`, payload).then((r) => r.data ?? r),

  // students directory
  placementStudents: (params) => api.get(`${P}/students/`, { params }).then((r) => unwrapList(r)),

  // alerts
  listAlerts: (params) => api.get(`${P}/alerts/`, { params }).then((r) => unwrapList(r)),
  sendBatchAlert: (payload) => api.post(`${P}/alerts/send-batch/`, payload).then((r) => r.data ?? r),

  // analytics
  analytics: (params) => api.get(`${P}/analytics/`, { params }).then((r) => r.data ?? r),

  // reference data for targeting
  courses: () => api.get('/academics/courses/').then((r) => unwrapList(r)),
  batches: (params) => api.get('/academics/batches/', { params }).then((r) => unwrapList(r)),
};

export default placementsApi;
