from django.urls import include, path
from okok_common.media import restore_media
from okok_common.openapi import build_openapi_urlpatterns
from okok_common.settings_helper import health_live, health_ready

from accounts.urls import internal_urlpatterns

urlpatterns = [
    path("health/live", health_live),
    path("media/profils/<str:name>", restore_media),
    path("health/ready", health_ready),
    path("api/v1/", include("accounts.urls")),
    path("internal/", include(internal_urlpatterns)),
    *build_openapi_urlpatterns(),
]
