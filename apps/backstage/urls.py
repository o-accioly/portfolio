"""The backstage's routes, all under `/backstage/`, outside the language prefix (the console is pt-BR)."""

from django.urls import path

from .views import auth, content, media, overview, projects, public, team

app_name = "backstage"

urlpatterns = [
    path("", overview.DashboardView.as_view(), name="dashboard"),
    # Signing in and the member's own account.
    path("entrar/", auth.LoginView.as_view(), name="login"),
    path("entrar/codigo/", auth.VerifyView.as_view(), name="verify"),
    path("entrar/ativar/", auth.EnrolView.as_view(), name="enrol"),
    path("sair/", auth.LogoutView.as_view(), name="logout"),
    path("conta/", auth.AccountView.as_view(), name="account"),
    path("conta/senha/", auth.PasswordView.as_view(), name="password"),
    path("conta/codigos/", auth.RecoveryCodesView.as_view(), name="recovery"),
    # Content.
    path("projetos/", projects.ProjectListView.as_view(), name="projects"),
    path("projetos/novo/", projects.ProjectCreateView.as_view(), name="project_add"),
    path("projetos/<int:pk>/", projects.ProjectEditView.as_view(), name="project"),
    path("projetos/<int:pk>/publicar/", projects.ProjectPublishView.as_view(), name="project_publish"),
    path("projetos/<int:pk>/apagar/", projects.ProjectDeleteView.as_view(), name="project_delete"),
    path("projetos/<int:pk>/telas/", media.MediaView.as_view(), name="project_media"),
    path("telas/", media.MediaIndexView.as_view(), name="media"),
    path("tecnologias/", content.SkillsView.as_view(), name="skills"),
    path("tecnologias/<int:pk>/", content.SkillEditView.as_view(), name="skill"),
    path("tecnologias/barramentos/<int:pk>/", content.SkillGroupEditView.as_view(), name="skill_group"),
    path("perfil/", content.ProfileView.as_view(), name="profile"),
    path("legal/", content.LegalListView.as_view(), name="legal"),
    path("legal/<int:pk>/", content.LegalEditView.as_view(), name="legal_document"),
    # Visitors (aggregates and consent proofs only).
    path("audiencia/", public.AnalyticsView.as_view(), name="analytics"),
    path("consentimentos/", public.ConsentListView.as_view(), name="consent"),
    # Access.
    path("equipe/", team.TeamView.as_view(), name="team"),
    path("equipe/nova/", team.MemberCreateView.as_view(), name="member_add"),
    path("equipe/<int:pk>/", team.MemberEditView.as_view(), name="member"),
    path("papeis/", team.RolesView.as_view(), name="roles"),
    path("papeis/novo/", team.RoleCreateView.as_view(), name="role_add"),
    path("papeis/<int:pk>/", team.RoleEditView.as_view(), name="role"),
    path("auditoria/", overview.AuditListView.as_view(), name="audit"),
    path("auditoria/<int:pk>/", overview.AuditDetailView.as_view(), name="audit_entry"),
]
