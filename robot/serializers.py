from rest_framework.serializers import ModelSerializer
from .models import Robot, Form

class FormSerializer(ModelSerializer):
    class Meta:
        model = Form
        fields = '__all__'

class RobotSerializer(ModelSerializer):
    class Meta:
        model = Robot
        fields = (
            'name', 'description', 'execute_function',
        )