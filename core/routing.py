from django.urls import path

from .consumers import NotificacoesTurmasConsumer

websocket_urlpatterns = [
    path('ws/agro/notificacoes/', NotificacoesTurmasConsumer.as_asgi()),
]
