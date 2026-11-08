from django.core.exceptions import ValidationError
from django.db import models


class Form(models.Model):
    """this model handel form fields of robots when it wants to start"""

    FORM_TYPE_CHOICES = [
        ("text", "Text"),
        ("number", "Number"),
        ("file", "File"),
    ]

    name = models.CharField(max_length=100, unique=True)
    label = models.CharField(max_length=100)
    type = models.CharField(max_length=20, choices=FORM_TYPE_CHOICES)
    description = models.TextField(max_length=200, blank=True)

    # Validation metadata
    required = models.BooleanField(default=False)
    max_length = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Maximum length for text inputs",
    )
    min_value = models.DecimalField(
        max_digits=20,
        decimal_places=10,
        null=True,
        blank=True,
        help_text="Minimum value for number inputs",
    )
    max_value = models.DecimalField(
        max_digits=20,
        decimal_places=10,
        null=True,
        blank=True,
        help_text="Maximum value for number inputs",
    )
    allowed_extensions = models.CharField(
        max_length=200,
        null=True,
        blank=True,
        help_text="Comma-separated allowed file extensions, e.g. xlsx,pdf,jpg",
    )
    max_file_size = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        help_text="Maximum file size in bytes for file inputs",
    )

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.type not in dict(self.FORM_TYPE_CHOICES):
            raise ValidationError(
                {"type": f"Invalid form type '{self.type}'. Must be one of: text, number, file."}
            )
        if self.type != "text" and self.max_length is not None:
            raise ValidationError(
                {"max_length": "max_length only applies to text inputs."}
            )
        if self.type != "number" and (
            self.min_value is not None or self.max_value is not None
        ):
            raise ValidationError(
                {
                    "min_value": "min_value/max_value only apply to number inputs.",
                    "max_value": "min_value/max_value only apply to number inputs.",
                }
            )
        if self.type != "file" and (
            self.allowed_extensions is not None or self.max_file_size is not None
        ):
            raise ValidationError(
                {
                    "allowed_extensions": "allowed_extensions/max_file_size only apply to file inputs.",
                    "max_file_size": "allowed_extensions/max_file_size only apply to file inputs.",
                }
            )

    def get_allowed_extensions(self):
        """Return the list of allowed extensions (lowercased, without dots)."""
        if not self.allowed_extensions:
            return []
        return [
            ext.strip().lower().lstrip(".")
            for ext in self.allowed_extensions.split(",")
            if ext.strip()
        ]


class Type(models.Model):
    """this model handel type of robots for group by"""
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Robot(models.Model):
    """this model handel robots information"""
    name = models.CharField(max_length=255)
    description = models.TextField()
    type = models.ForeignKey(Type, on_delete=models.CASCADE)
    form_schema = models.ManyToManyField(Form, blank=True)
    execute_function = models.CharField(max_length=255, blank=True, default="", null=True)


    def __str__(self):
        return self.name
