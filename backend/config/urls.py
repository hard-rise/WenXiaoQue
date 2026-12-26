from accounts import api as auth
from core import membership, views
from core.engagement_api import ItemView, ReadingSession
from core.reading_api import AdminFeatured, FeaturedView
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

router = DefaultRouter()
for prefix, view, basename in [
    ("admin/featured", AdminFeatured, "admin-featured"),
    ("topics", views.TopicsView, "topics"),
    ("issues", views.IssuesView, "issues"),
    ("me/subscriptions", views.SubscriptionsView, "subscriptions"),
    ("me/favorites", views.FavoritesView, "favorites"),
    ("admin/sources", views.AdminSources, "sources"),
    ("admin/articles", views.AdminArticles, "articles"),
    ("admin/analyses", views.AdminAnalyses, "analyses"),
    ("admin/runs", views.AdminRuns, "runs"),
    ("admin/issues", views.AdminIssues, "admin-issues"),
    ("admin/deliveries", views.AdminDeliveries, "deliveries"),
]:
    router.register(prefix, view, basename=basename)
urlpatterns = [
    path("api/v1/me/membership/", membership.Mine.as_view()),
    path("api/v1/admin/memberships/", membership.Queue.as_view()),
    path("api/v1/admin/memberships/<int:pk>/", membership.Decide.as_view()),
    path("api/v1/ranking/", membership.Ranking.as_view()),
    path("admin/", admin.site.urls),
    path("api/v1/", include(router.urls)),
    path("api/v1/content-labels/", views.ContentLabelsView.as_view()),
    path("api/v1/featured/", FeaturedView.as_view()),
    path("api/v1/reading-session/", ReadingSession.as_view()),
    path("api/v1/items/<int:item_id>/view/", ItemView.as_view()),
    path("api/v1/auth/csrf/", auth.CSRFView.as_view()),
    path("api/v1/auth/captcha/", auth.CaptchaView.as_view()),
    path("api/v1/auth/register/", auth.RegisterView.as_view()),
    path("api/v1/auth/verify/", auth.VerifyView.as_view()),
    path("api/v1/auth/resend/", auth.ResendView.as_view()),
    path("api/v1/auth/login/", auth.LoginView.as_view()),
    path("api/v1/auth/logout/", auth.LogoutView.as_view()),
    path("api/v1/auth/password-reset/", auth.EmailActionView.as_view()),
    path("api/v1/auth/password-reset/confirm/", auth.ResetConfirmView.as_view()),
    path("api/v1/auth/me/", auth.MeView.as_view()),
    path("api/v1/unsubscribe/", views.UnsubscribeView.as_view()),
    path("api/v1/admin/metrics/", views.MetricsView.as_view()),
    path("api/v1/health/", views.HealthView.as_view()),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
