from rest_framework.serializers import ModelSerializer
from .models import RobotExecution


class RobotsExecutionsSerializer(ModelSerializer):
    class Meta:
        model = RobotExecution
        fields = (
            'inputs',
            'status',
            'console_log',
        )
