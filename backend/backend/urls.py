from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, re_path, include

from ipc import views


def home(request):
    return JsonResponse({"service": "Legal Aid AI API", "status": "ok"})


urlpatterns = [
    path('', home),
    path('admin/', admin.site.urls),
    path('ipc/', include('ipc.urls')),
    re_path(r'^ai-chat/?$', views.ai_chat_assistant, name='ai_chat'),
    re_path(r'^diagnostics/?$', views.system_diagnostics, name='diagnostics'),
]
