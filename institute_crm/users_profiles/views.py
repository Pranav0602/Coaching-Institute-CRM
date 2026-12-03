"""
HTTP controller layer for the users_profiles app.
Views validate incoming requests and delegate business logic to ProfileService.
"""
from __future__ import annotations

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.models import Role
from users_profiles.models import StudentProfile, TeacherProfile, ParentProfile
from users_profiles.serializers import (
    StudentProfileSerializer, TeacherProfileSerializer, ParentProfileSerializer
)
from users_profiles.services import ProfileService
from institute_crm.exceptions import ValidationFailed
from institute_crm.pagination import OptionalPageNumberPagination
from institute_crm.scoping import assert_role, is_global


def _bool_param(raw):
    """Parse an optional tri-state query parameter."""
    if raw is None or raw == '':
        return None
    return raw.lower() in ('1', 'true', 'yes')


def _is_student_deleter(actor):
    """Super admin or branch admin may delete any student."""
    return bool(
        actor and actor.is_authenticated and (
            actor.is_superuser
            or (actor.role and actor.role.code in (Role.SUPER_ADMIN, Role.BRANCH_ADMIN))
        )
    )


def _open_offers_in_scope(actor):
    """All active OPEN job offers (targets prefetched) for placement summary.

    One query total; per-student eligibility is re-checked in memory. Keeps the
    student directory's constant query bound.
    """
    try:
        from placements.models import JobOffer

        return list(
            JobOffer.objects.filter(is_deleted=False, status=JobOffer.STATUS_OPEN)
            .select_related("branch", "created_by")
            .prefetch_related("target_courses", "target_batches")
        )
    except Exception:
        return []

#: Roles allowed to turn a scanned ID into a student record. Students and parents are
#: excluded on purpose: an enrollment number is a lookup key, and letting any
#: authenticated account resolve arbitrary ones turns it into an enumeration oracle.
QR_RESOLVER_ROLES = (
    Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.RECEPTIONIST,
    Role.ADMISSION_COUNSELOR, Role.TEACHER,
)


class StudentProfileViewSet(viewsets.ModelViewSet):
    serializer_class = StudentProfileSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = OptionalPageNumberPagination
    # Registration numbers can contain slashes (for example ENR/BR/2026/001).
    lookup_value_regex = r'.+'

    def get_queryset(self):
        params = self.request.query_params
        # Repeated `branch_ids`, axios-style `branch_ids[]`, or comma-joined.
        branch_ids = params.getlist('branch_ids') + params.getlist('branch_ids[]')
        raw_branch_ids = params.get('branch_ids')
        if raw_branch_ids and raw_branch_ids not in branch_ids:
            branch_ids.append(raw_branch_ids)
        return ProfileService.filter_students(
            self.request.user,
            batch_id=params.get('batch_id'),
            course_id=params.get('course_id'),
            branch_id=params.get('branch_id'),
            branch_ids=branch_ids,
            search=params.get('search'),
            is_active=_bool_param(params.get('is_active')),
            admission_status=params.get('admission_status'),
        )

    # ------------------------------------------------------------ list + metrics
    def list(self, request, *args, **kwargs):
        """Server-paginated directory + bulk-injected fee summaries (O(1) queries)."""
        queryset = self.filter_queryset(self.get_queryset())

        def build_serializer(items):
            from finance.services.finance_service import FinanceService

            context = {
                **self.get_serializer_context(),
                'fee_summaries': FinanceService.bulk_student_fee_summaries(
                    [p.user_id for p in items]
                ),
                'placement_offers': _open_offers_in_scope(self.request.user),
            }
            return self.get_serializer(items, many=True, context=context)

        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(build_serializer(page).data)
        items = list(queryset)
        return Response(build_serializer(items).data)

    @action(detail=False, methods=['get'], url_path='metrics')
    def metrics(self, request):
        """Branch-scoped summary counts from SQL aggregates (not full roster)."""
        from django.db.models import Count, Q
        from django.utils import timezone

        queryset = self.filter_queryset(self.get_queryset())
        recent_cutoff = timezone.now() - timezone.timedelta(days=30)
        agg = queryset.aggregate(
            active_count=Count('reg_no', filter=Q(user__is_active=True, user__is_deleted=False, admission_status__in=['ACTIVE', 'ENROLLED'])),
            recent_count=Count('reg_no', filter=Q(user__date_joined__gte=recent_cutoff)),
            cancelled_count=Count('reg_no', filter=Q(admission_status='CANCELLED')),
            total_count=Count('reg_no'),
        )
        return Response({
            'active_count': agg['active_count'] or 0,
            'recent_count': agg['recent_count'] or 0,
            'cancelled_count': agg['cancelled_count'] or 0,
            'total_count': agg['total_count'] or 0,
        })

    def update(self, request, *args, **kwargs):
        # Unauthorized users are rejected before any object lookup.
        ProfileService.assert_student_profile_editor(request.user)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        profile = serializer.instance
        ProfileService.update_student_profile(
            actor=self.request.user,
            profile=profile,
            data=serializer.validated_data,
        )

    def destroy(self, request, *args, **kwargs):
        """Delete a student from active views (soft delete; history retained).

        Role check first (does not reveal whether the record exists).
        * Super admin + branch admin: delete ANY student (not just cancelled).
        * Receptionist (legacy path): remove an eligible cancelled-admission record.
        Branch scope + explicit confirmation are always re-validated server-side.
        Nothing is hard-erased; history, enrolment, fee-plan and audit retained.
        """
        data = request.data if isinstance(request.data, dict) else {}
        confirm = bool(data.get('confirm') or data.get('confirmed'))
        reason = data.get('reason') or data.get('deletion_reason')

        if _is_student_deleter(request.user):
            # Role check first (does not reveal whether the record exists).
            ProfileService.assert_student_deleter(request.user)
            profile = self.get_object()
            ProfileService.delete_student(
                actor=request.user, profile=profile, reason=reason, confirm=confirm,
            )
        else:
            # Role check first (does not reveal whether the record exists).
            ProfileService.assert_student_admin(request.user)
            profile = self.get_object()
            ProfileService.delete_cancelled_student(
                actor=request.user, profile=profile, reason=reason, confirm=confirm,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    def assign_batch(self, request, pk=None):
        """Assign a valid batch to a student (or clear it)."""
        ProfileService.assert_student_profile_editor(request.user)
        profile = self.get_object()
        data = request.data if isinstance(request.data, dict) else {}
        updated = ProfileService.assign_batch(
            actor=request.user,
            profile=profile,
            batch=data.get('batch'),
        )
        return Response(StudentProfileSerializer(updated, context={'request': request}).data)

    def edit_enrolment(self, request, pk=None, enrolment_id=None):
        """Correct an existing enrolment's batch and/or status (profile staff).

        Server-enforced: authorized profile-editing role + branch scope; target
        batch activity/course/branch/capacity + one-live-enrolment checks; uses
        a transaction + row locks; preserves history; synchronizes
        ``StudentProfile.batch``; returns updated profile + all three groupings.
        Client cannot write computed group fields or ``StudentProfile.batch``.
        """
        from academics.models import CourseEnrolment
        from academics.services.enrolment_service import EnrolmentService
        from institute_crm.audit import client_ip

        ProfileService.assert_student_profile_editor(request.user)
        profile = self.get_object()
        data = request.data if isinstance(request.data, dict) else {}

        enrolment = (
            CourseEnrolment.objects.filter(
                pk=enrolment_id, is_deleted=False, student_id=profile.user_id,
            ).first()
        )
        if enrolment is None:
            from rest_framework import status as _status
            return Response(
                {'detail': 'Enrolment not found.'}, status=_status.HTTP_404_NOT_FOUND,
            )

        batch_provided = 'batch' in data
        status_provided = 'status' in data
        softwares_provided = 'softwares' in data
        updated_enrolment = EnrolmentService.edit_profile_enrolment(
            actor=request.user,
            enrolment=enrolment,
            batch=data.get('batch'),
            status=data.get('status'),
            batch_provided=batch_provided,
            status_provided=status_provided,
            softwares=data.get('softwares'),
            softwares_provided=softwares_provided,
            domains=data.get('domains'),
            ip_address=client_ip(request),
        )

        profile.refresh_from_db()
        return Response(StudentProfileSerializer(profile, context={'request': request}).data)

    def cancel_admission(self, request, pk=None):
        """Mark a student's admission cancelled (with optional reason)."""
        ProfileService.assert_student_admin(request.user)
        profile = self.get_object()
        data = request.data if isinstance(request.data, dict) else {}
        updated = ProfileService.cancel_admission(
            actor=request.user,
            profile=profile,
            reason=data.get('reason') or data.get('cancellation_reason'),
        )
        return Response(StudentProfileSerializer(updated, context={'request': request}).data)

    def deletion_eligibility(self, request, pk=None):
        """Whether this record may currently be removed, and why not."""
        profile = self.get_object()
        blocked = ProfileService.deletion_blocked_reason(profile)
        return Response({
            'eligible': blocked is None,
            'admission_status': profile.admission_status,
            'reason': blocked,
        })

    @action(detail=True, methods=['get'], url_path='id-card')
    def id_card(self, request, pk=None):
        """Everything the app needs to render or print an ID card for one student.

        Returned as its own action rather than derived client-side from the list
        payload so reception staff can open a single card without paging through
        every student in the branch first.
        """
        profile = self.get_queryset().filter(pk=pk).select_related(
            'user', 'batch', 'batch__course', 'batch__branch'
        ).first()
        if profile is None:
            return Response({'detail': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        batch = profile.batch
        course = getattr(batch, 'course', None) if batch else None
        branch = getattr(batch, 'branch', None) if batch else None
        return Response(
            {
                'student_id': str(profile.pk),
                'user_id': str(profile.user_id),
                'full_name': profile.user.get_full_name() or profile.user.username,
                'username': profile.user.username,
                'phone': profile.user.phone,
                'secondary_phone': profile.secondary_phone,
                'email': profile.user.email,
                'reg_no': profile.reg_no,
                # Compatibility alias for clients that still read the old key.
                'enrollment_number': profile.reg_no,
                'qr_payload': profile.qr_payload,
                'dob': profile.dob,
                'gender': profile.gender,
                'blood_group': profile.blood_group,
                'address': profile.address,
                'emergency_contact': profile.emergency_contact,
                'batch': str(batch.pk) if batch else None,
                'batch_name': getattr(batch, 'name', None),
                'batch_code': getattr(batch, 'code', None),
                'course_title': getattr(course, 'title', None),
                'branch_name': getattr(branch, 'name', None),
                'branch_code': getattr(branch, 'code', None),
                'profile_photo_url': profile.user.profile_photo_url,
            }
        )

    @action(detail=False, methods=['post'], url_path='resolve-qr')
    def resolve_qr(self, request):
        """Look up a student from a scanned ``graphix://student/<reg_no>`` code."""
        assert_role(
            request.user,
            QR_RESOLVER_ROLES,
            message='Only staff can scan student ID cards.',
        )
        payload = str(request.data.get('qr_payload') or '').strip()
        if not payload:
            raise ValidationFailed(
                'A QR payload is required.',
                field_errors={'qr_payload': ['This field is required.']},
            )

        profile = StudentProfile.from_qr_payload(payload)
        # Scoped to the resolver's own branch unless they are global, so a scan at
        # one campus cannot confirm the roster of another.
        if profile is not None and not is_global(request.user):
            own_branch = getattr(request.user, 'branch_id', None)
            candidate_branch = getattr(getattr(profile.batch, 'branch', None), 'pk', None)
            if own_branch is None or str(candidate_branch) != str(own_branch):
                profile = None

        if profile is None:
            return Response(
                {
                    'matched': False,
                    'detail': 'No active student matches that code at your campus.',
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'matched': True, 'student': StudentProfileSerializer(profile).data})


class TeacherProfileViewSet(viewsets.ModelViewSet):
    serializer_class = TeacherProfileSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = OptionalPageNumberPagination

    def get_queryset(self):
        params = self.request.query_params
        # Repeated `branch_ids`, axios-style `branch_ids[]`, or comma-joined.
        branch_ids = params.getlist('branch_ids') + params.getlist('branch_ids[]')
        raw_branch_ids = params.get('branch_ids')
        if raw_branch_ids and raw_branch_ids not in branch_ids:
            branch_ids.append(raw_branch_ids)
        return ProfileService.filter_teachers(
            self.request.user,
            branch_id=params.get('branch_id'),
            branch_ids=branch_ids,
            search=params.get('search'),
        )


class ParentProfileViewSet(viewsets.ModelViewSet):
    serializer_class = ParentProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ProfileService.filter_parents(
            self.request.user,
            search=self.request.query_params.get('search'),
        )
