import os
import uuid

from django.conf import settings
from django.db import models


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
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    console_log = models.TextField(blank=True)

    def __str__(self):
        return self.robot.name + " " + str(self.status)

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

