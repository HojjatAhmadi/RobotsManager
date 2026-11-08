from django.contrib import admin
from .models import Type, Form, Robot


@admin.register(Form)
class FormAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "label",
        "type",
        "required",
        "max_length",
        "min_value",
        "max_value",
        "allowed_extensions",
        "max_file_size",
    )
    list_filter = ("type", "required")
    search_fields = ("name", "label")
    ordering = ("name",)


@admin.register(Type)
class TypeAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Robot)
class RobotAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "execute_function")
    list_filter = ("type",)
    search_fields = ("name", "description")
    filter_horizontal = ("form_schema",)
    ordering = ("name",)
