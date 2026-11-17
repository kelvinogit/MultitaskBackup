from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from django.conf import settings
from django.contrib.auth import get_user_model


class NotificacoesTurmasConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        usuario = self.scope['user']
        if not usuario.is_authenticated:
            await self.close(code=4401)
            return
        if not await self.usuario_area_com_turmas(usuario.pk):
            await self.close(code=4403)
            return
        if not settings.REALTIME_NOTIFICATIONS_ENABLED:
            # O ambiente publicado pode operar sem Redis enquanto ele não for
            # configurado; nesse caso a interface não abre uma conexão inútil.
            await self.close(code=1013)
            return

        camada = self.channel_layer
        if camada is None:
            await self.close(code=1013)
            return

        self.grupo_usuario = f'notificacoes_usuario_{usuario.pk}'
        await camada.group_add(self.grupo_usuario, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        grupo = getattr(self, 'grupo_usuario', None)
        if grupo and self.channel_layer is not None:
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if content.get('type') == 'keepalive':
            await self.send_json({'type': 'keepalive_ack'})

    async def notificacao_nova(self, event):
        await self.send_json(event['payload'])

    @database_sync_to_async
    def usuario_area_com_turmas(self, usuario_id):
        User = get_user_model()
        return User.objects.filter(
            pk=usuario_id,
            curso__slug__in=('agro', 'admin', 'contabeis'),
            is_active=True,
        ).exists()
