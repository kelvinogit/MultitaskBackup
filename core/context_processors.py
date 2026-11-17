from django.conf import settings


def realtime_notifications(request):
    return {
        'realtime_notifications_enabled': settings.REALTIME_NOTIFICATIONS_ENABLED,
    }
