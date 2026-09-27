from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.
class User(AbstractUser):
    """this model handle user custom information"""
    roles = models.ManyToManyField("role.Role", blank=True)

    REQUIRED_FIELDS = []
