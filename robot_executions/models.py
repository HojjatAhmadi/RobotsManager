import os
import uuid
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


# Create your models here.
class RobotExecution(models.Model):
    """this model handle robots execution resource"""

    STATUS_CHOICES = [
        ("pending", "اماده سازی"),
        ('captcha', 'کد کپچا'),
        ("queued", "صف"),
        ("running", "اجرا"),
        ("finished", "اتمام"),
        ("failed", "خطا"),
        ("cancelled", "لغو"),
    ]

    # Terminal statuses: once an execution reaches one of these it must not
    # be picked up by the queue processor or transitioned again.
    TERMINAL_STATUSES = ("finished", "failed", "cancelled")

    robot = models.ForeignKey("robot.Robot", on_delete=models.CASCADE)
    user = models.ForeignKey("user.User", on_delete=models.CASCADE)
    inputs = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )
    work_dir = models.CharField(max_length=500)
    process_pid = models.UUIDField(default=uuid.uuid4, unique=True)
    # queued_at: when the execution was created and handed to the queue
    # (queue time). started_at: when the runner actually began execution.
    queued_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    console_log = models.TextField(blank=True)

    def __str__(self):
        return self.robot.name + " " + str(self.status)

    def is_terminal(self):
        return self.status in self.TERMINAL_STATUSES

    def append_console_log(self, message: str):
        """Append a timestamped message to console_log without saving."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}\n"
        self.console_log += log_entry

    def save_console_log(self):
        """Persist the current console_log to the database."""
        if self.console_log:
            self.save(update_fields=["console_log"])

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new:
            self.work_dir = os.path.join(
                settings.BASE_DIR,
                'executions',
                str(self.process_pid)
            )
            os.makedirs(self.work_dir, exist_ok=True)
            super().save(update_fields=["work_dir"])

    @property
    def files_dir(self):
        """Private directory for uploaded files belonging to this execution."""
        return os.path.join(self.work_dir, "files")

    def file_path(self, stored_filename: str) -> str:
        """Return the safe, server-controlled path for a stored file.

        The stored_filename is validated to contain no path separators so the
        result can never escape the execution's private files directory.
        """
        if "/" in stored_filename or "\\" in stored_filename:
            raise ValidationError("Stored filename must not contain path separators.")
        return os.path.join(self.files_dir, stored_filename)

    def get_file_url_metadata(self, stored_filename: str) -> dict:
        """Return safe metadata (never absolute filesystem path) for a file."""
        return {
            "stored_name": stored_filename,
        }


class ExecutionFile(models.Model):
    """Tracks an uploaded file belonging to a single RobotExecution.

    Files are never stored inside RobotExecution.inputs JSONField.  This model
    provides database-backed tracking for cleanup, security, and auditing while
    the actual bytes live in the execution's private files directory under a
    server-generated filename.
    """

    execution = models.ForeignKey(
        RobotExecution,
        on_delete=models.CASCADE,
        related_name="execution_files",
    )
    form_name = models.CharField(max_length=100)
    original_filename = models.CharField(max_length=255)
    stored_filename = models.CharField(max_length=255)
    file_size = models.PositiveBigIntegerField()
    content_type = models.CharField(max_length=100, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("execution", "form_name")
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.execution_id}:{self.form_name}={self.original_filename}"

    @property
    def safe_stored_path(self):
        """Server-controlled path to the stored file (relative to BASE_DIR)."""
        return self.execution.file_path(self.stored_filename)

    def delete_stored_file(self):
        """Remove the stored file from disk if it exists."""
        try:
            if os.path.exists(self.safe_stored_path):
                os.remove(self.safe_stored_path)
        except OSError:
            # Best-effort cleanup; never raise from deletion.
            pass

    def delete(self, *args, **kwargs):
        """Delete the stored file from disk before removing the DB record."""
        self.delete_stored_file()
        super().delete(*args, **kwargs)

