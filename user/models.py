from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.
class User(AbstractUser):
    """this model handle user custom information"""
    roles = models.OneToOneField("role.Role", null=True, blank=True, on_delete=models.CASCADE)

    REQUIRED_FIELDS = []
