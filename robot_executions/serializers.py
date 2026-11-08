from rest_framework.serializers import ModelSerializer, SerializerMethodField
from robot.models import Form, Robot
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


class FormInputFieldSerializer(ModelSerializer):
    """Serialize a single form field for the robot input schema."""

    class Meta:
        model = Form
        fields = (
            'name',
            'label',
            'type',
            'description',
            'required',
            'max_length',
            'min_value',
            'max_value',
            'allowed_extensions',
            'max_file_size',
        )
        read_only_fields = fields


class RobotInputSchemaSerializer(ModelSerializer):
    """Serialize a robot's dynamic input schema for the frontend."""

    id = SerializerMethodField()
    name = SerializerMethodField()
    inputs = SerializerMethodField()

    class Meta:
        model = Robot
        fields = ('id', 'name', 'inputs')

    def get_id(self, obj):
        return obj.id

    def get_name(self, obj):
        return obj.name

    def get_inputs(self, obj):
        forms = obj.form_schema.all().order_by('name')
        return FormInputFieldSerializer(forms, many=True).data
