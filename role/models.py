from django.db import models

# Create your models here.
class Role(models.Model):
    """this model handle name role"""
    name = models.CharField(max_length=255)

    def __str__(self):
        return self.name

class RobotPermission(models.Model):
    """this model handle robot permission for each role"""
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    robot = models.ForeignKey("robot.Robot", on_delete=models.CASCADE)
    can_execute = models.BooleanField(default=True)

    def __str__(self):
        return self.role.name