from django.db import models

# Create your models here.
class Form(models.Model):
    """this model handel form fields of robots when it wants to start"""
    name = models.CharField(max_length=100)
    label = models.CharField(max_length=100)
    type = models.CharField(max_length=100)
    description = models.TextField(max_length=200)

    def __str__(self):
        return self.name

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