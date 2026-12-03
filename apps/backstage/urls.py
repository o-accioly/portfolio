"""The backstage's routes, all under `/backstage/`, outside the language prefix (the console is in English)."""

from django.urls import path

from .views import auth, content, media, overview, projects, public, team

app_name = "backstage"

urlpatterns = [
    path("", overview.DashboardView.as_view(), name="dashboard"),
    # Signing in and the member's own account.
    path("sign-in/", auth.LoginView.as_view(), name="login"),
    path("sign-in/code/", auth.VerifyView.as_view(), name="verify"),
    path("sign-in/setup/", auth.EnrolView.as_view(), name="enrol"),
    path("sign-out/", auth.LogoutView.as_view(), name="logout"),
    path("account/", auth.AccountView.as_view(), name="account"),
    path("account/password/", auth.PasswordView.as_view(), name="password"),
    path("account/recovery-codes/", auth.RecoveryCodesView.as_view(), name="recovery"),
    # Content.
    path("projects/", projects.ProjectListView.as_view(), name="projects"),
    path("projects/new/", projects.ProjectCreateView.as_view(), name="project_add"),
    path("projects/<int:pk>/", projects.ProjectEditView.as_view(), name="project"),
    path("projects/<int:pk>/publish/", projects.ProjectPublishView.as_view(), name="project_publish"),
    path("projects/<int:pk>/delete/", projects.ProjectDeleteView.as_view(), name="project_delete"),
    path("projects/<int:pk>/screens/", media.MediaView.as_view(), name="project_media"),
    path("projects/old-addresses/", projects.RedirectListView.as_view(), name="redirects"),
    path("screens/", media.MediaIndexView.as_view(), name="media"),
    path("skills/", content.SkillsView.as_view(), name="skills"),
    path("skills/new/", content.SkillCreateView.as_view(), name="skill_add"),
    path("skills/<int:pk>/", content.SkillEditView.as_view(), name="skill"),
    path("skills/buses/<int:pk>/", content.SkillGroupEditView.as_view(), name="skill_group"),
    path("profile/", content.ProfileView.as_view(), name="profile"),
    path("career/", content.CareerListView.as_view(), name="career"),
    path("career/new/", content.CareerCreateView.as_view(), name="career_add"),
    path("career/<int:pk>/", content.CareerEditView.as_view(), name="career_track"),
    path("legal/", content.LegalListView.as_view(), name="legal"),
    path("legal/<int:pk>/", content.LegalEditView.as_view(), name="legal_document"),
    # Visitors (aggregates and consent proofs only).
    path("audience/", public.AnalyticsView.as_view(), name="analytics"),
    path("consent/", public.ConsentListView.as_view(), name="consent"),
    path("consent/<int:pk>/", public.ConsentDetailView.as_view(), name="consent_record"),
    # Access.
    path("team/", team.TeamView.as_view(), name="team"),
    path("team/new/", team.MemberCreateView.as_view(), name="member_add"),
    path("team/<int:pk>/", team.MemberEditView.as_view(), name="member"),
    path("roles/", team.RolesView.as_view(), name="roles"),
    path("roles/new/", team.RoleCreateView.as_view(), name="role_add"),
    path("roles/<int:pk>/", team.RoleEditView.as_view(), name="role"),
    path("audit/", overview.AuditListView.as_view(), name="audit"),
    path("audit/<int:pk>/", overview.AuditDetailView.as_view(), name="audit_entry"),
]
