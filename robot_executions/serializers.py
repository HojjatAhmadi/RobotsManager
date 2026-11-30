import json
import math

from rest_framework import serializers
from rest_framework.serializers import ModelSerializer, SerializerMethodField
from robot.models import Form, Robot
from .models import RobotExecution
from .validation import InputValidationError, SUPPORTED_TYPES, validate_form_values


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


class ExecutionFormValueSerializer(serializers.Serializer):
    """Validate the structure of one submitted dynamic form value."""

    name = serializers.CharField(max_length=100)
    type = serializers.ChoiceField(choices=SUPPORTED_TYPES)
    value = serializers.JSONField(required=False, allow_null=True)

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError("Each form value must be an object.")
        unknown_keys = set(data) - {"name", "type", "value"}
        if unknown_keys:
            name = data.get("name", "unknown")
            keys = ", ".join(sorted(unknown_keys))
            raise serializers.ValidationError(
                {"non_field_errors": f"Form '{name}' has unexpected key(s): {keys}."}
            )
        value = data.get("value")
        if isinstance(value, float) and not math.isfinite(value):
            name = data.get("name", "unknown")
            raise serializers.ValidationError(
                {"value": f"Form '{name}' must contain a finite JSON number."}
            )
        return super().to_internal_value(data)


class ExecutionFormsField(serializers.Field):
    """Accept a forms array, JSON-encoded only for multipart requests."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            request = self.parent.context.get("request")
            content_type = (
                (request.content_type or "") if request is not None else ""
            )
            if "multipart/form-data" not in content_type:
                raise serializers.ValidationError("Expected a list of form values.")
            try:
                data = json.loads(data)
            except (json.JSONDecodeError, ValueError) as exc:
                raise serializers.ValidationError(
                    f"forms is not valid JSON: {exc}"
                ) from exc
        if not isinstance(data, list):
            raise serializers.ValidationError("Expected a list of form values.")
        values = ExecutionFormValueSerializer(data=data, many=True)
        values.is_valid(raise_exception=True)
        return values.validated_data


class ExecutionStartSerializer(serializers.Serializer):
    """Validate execution-start request fields and normalize schema values."""

    rid = serializers.IntegerField(min_value=1)
    forms = ExecutionFormsField(required=False, default=list)

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            request = self.context.get("request")
            uploaded_names = set(request.FILES) if request is not None else set()
            unknown_keys = set(data.keys()) - {"rid", "forms"} - uploaded_names
            if unknown_keys:
                errors = {
                    key: ["Unexpected request field."]
                    for key in sorted(unknown_keys)
                }
                raise serializers.ValidationError(errors)
        return super().to_internal_value(data)

    def validate_rid(self, rid):
        try:
            self.robot = Robot.objects.get(pk=rid)
        except Robot.DoesNotExist as exc:
            raise serializers.ValidationError(
                "Robot not found.", code="not_found"
            ) from exc
        return rid

    def validate_form_values(self):
        """Validate submitted values against the selected robot's schema."""
        request = self.context["request"]
        try:
            return validate_form_values(
                self.robot,
                self.validated_data["forms"],
                request.FILES,
            )
        except InputValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc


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
