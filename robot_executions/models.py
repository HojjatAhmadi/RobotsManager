import os
import uuid
from datetime import datetime

from django.conf import settings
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
    inputs = models.JSONField()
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

