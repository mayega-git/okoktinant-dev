from django.urls import path

from .views import (
    AppKeyDestroyView,
    AppKeyRotateView,
    AppKeysListCreateView,
    JournalActiviteAdminView,
    ChangePasswordView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    InternalUserDetailView,
    InternalVerifyAppKeyView,
    LoginView,
    LogoutView,
    RefreshView,
    RegisterView,
    ResendOtpView,
    StaffDetailView,
    UserDetailView,
    UsersListView,
    UsersMePhotoView,
    UsersMeView,
    UsersStaffView,
    UserStatutView,
    VerifyOtpView,
)

urlpatterns = [
    path("auth/register", RegisterView.as_view(), name="auth-register"),
    path("auth/resend-otp", ResendOtpView.as_view(), name="auth-resend-otp"),
    path("auth/verify-otp", VerifyOtpView.as_view(), name="auth-verify-otp"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/change-password", ChangePasswordView.as_view(), name="auth-change-password"),
    path("auth/password-reset/request", PasswordResetRequestView.as_view(), name="auth-password-reset-request"),
    path("auth/password-reset/confirm", PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
    path("auth/refresh", RefreshView.as_view(), name="auth-refresh"),
    path("auth/logout", LogoutView.as_view(), name="auth-logout"),
    path("users", UsersListView.as_view(), name="users-list"),
    path("users/me", UsersMeView.as_view(), name="users-me"),
    path("users/me/photo", UsersMePhotoView.as_view(), name="users-me-photo"),
    path("users/staff", UsersStaffView.as_view(), name="users-staff"),
    path("users/staff/<uuid:id_utilisateur>", StaffDetailView.as_view(), name="users-staff-detail"),
    path("users/<uuid:id_utilisateur>", UserDetailView.as_view(), name="users-detail"),
    path("users/<uuid:id_utilisateur>/statut", UserStatutView.as_view(), name="users-statut"),
    path("admin/journal", JournalActiviteAdminView.as_view(), name="admin-journal"),
    path("admin/app-keys", AppKeysListCreateView.as_view(), name="admin-app-keys"),
    path("admin/app-keys/<uuid:id_application>/rotate", AppKeyRotateView.as_view(), name="admin-app-keys-rotate"),
    path("admin/app-keys/<uuid:id_application>", AppKeyDestroyView.as_view(), name="admin-app-keys-destroy"),
]

internal_urlpatterns = [
    path("users/<uuid:id_utilisateur>", InternalUserDetailView.as_view(), name="internal-user-detail"),
    path("app-keys/verify", InternalVerifyAppKeyView.as_view(), name="internal-app-key-verify"),
]
