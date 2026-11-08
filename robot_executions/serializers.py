from rest_framework.serializers import ModelSerializer
from .models import RobotExecution


class RobotsExecutionsSerializer(ModelSerializer):
    class Meta:
        model = RobotExecution
        fields = (
            'id',
            'robot',
            'inputs',
            'status',
            'queued_at',
            'started_at',
            'finished_at',
            'console_log',
        )
        read_only_fields = (
            'id',
            'robot',
            'status',
            'queued_at',
            'started_at',
            'finished_at',
            'console_log',
        )
