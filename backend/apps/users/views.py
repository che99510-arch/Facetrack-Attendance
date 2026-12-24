"""
User management views
"""
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from facetrack.permissions import IsSuperAdmin, IsAuthenticatedUser, HasPermission
from facetrack.tenancy import get_institution_queryset
from apps.audit.services import AuditService
from .models import User
from .serializers import UserSerializer, UserCreateSerializer, UserUpdateSerializer

_CAN_MANAGE_STAFF = HasPermission.require('can_manage_staff')


class UserListCreateView(generics.ListCreateAPIView):
    """List all users or create a new user.

    Stage 4: gated by the ``can_manage_staff`` flag (school_admin,
    department_admin, platform super_admin by default).
    """
    permission_classes = [_CAN_MANAGE_STAFF]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['role', 'is_active']
    search_fields = ['email', 'username', 'first_name', 'last_name']
    ordering_fields = ['created_at', 'email']
    ordering = ['-created_at']

    def get_queryset(self):
        return get_institution_queryset(self.request.user, User)

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return UserCreateSerializer
        return UserSerializer

    def perform_create(self, serializer):
        user = serializer.save()
        AuditService.log(
            user=self.request.user, action='USER_CREATED', resource_type='user',
            resource_id=str(user.id), request=self.request,
            extra_data={'role': user.role})
        # Send welcome email (async)
        try:
            from apps.notifications.tasks import send_welcome_email
            institution_name = (user.institution.name
                                 if user.institution_id else 'FaceTrack')
            send_welcome_email.delay(str(user.id), institution_name)
        except Exception:
            pass  # welcome email is non-critical


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a user (requires can_manage_staff)."""
    permission_classes = [_CAN_MANAGE_STAFF]

    def get_queryset(self):
        return get_institution_queryset(self.request.user, User)

    def get_serializer_class(self):
        if self.request.method in ('PUT', 'PATCH'):
            return UserUpdateSerializer
        return UserSerializer

    def perform_update(self, serializer):
        target = serializer.instance
        actor = self.request.user
        # A non-platform actor must never change their own role or permissions
        # to escalate (role is read-only in UserUpdateSerializer anyway).
        serializer.save()
        AuditService.log(
            user=actor, action='USER_UPDATED', resource_type='user',
            resource_id=str(target.id), request=self.request)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            return Response(
                {'detail': 'Cannot delete your own account.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        user.is_active = False
        user.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    """Get current authenticated user profile."""

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)
