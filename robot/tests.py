from django.test import TestCase
from rest_framework.test import APIClient

from role.models import Role, RobotPermission
from user.models import User

from .models import Robot, Type


class RobotsViewPermissionTests(TestCase):
    def setUp(self):
        self.role = Role.objects.create(name="admin")
        self.user = User.objects.create_user(
            username="permission-user",
            password="testpass123",
            roles=self.role,
        )
        robot_type = Type.objects.create(name="test")
        self.robot = Robot.objects.create(
            name="Test",
            description="Test robot",
            type=robot_type,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def get_robot_permission(self):
        response = self.client.get("/api/robots/manage/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        return response.data[0]["can_use"]

    def test_role_robot_permission_returns_robot_access(self):
        RobotPermission.objects.create(
            pk=self.robot.pk + 1000,
            role=self.role,
            robot=self.robot,
            can_execute=True,
        )

        self.assertEqual(self.get_robot_permission(), 1)

    def test_robot_permission_for_same_named_other_role_is_not_granted(self):
        other_role = Role.objects.create(name=self.role.name)
        self.user.roles = other_role
        self.user.save(update_fields=["roles"])
        RobotPermission.objects.create(
            pk=self.robot.pk,
            role=self.role,
            robot=self.robot,
            can_execute=True,
        )

        self.assertEqual(self.get_robot_permission(), 0)

    def test_non_executable_robot_permission_is_not_granted(self):
        RobotPermission.objects.create(
            pk=self.robot.pk,
            role=self.role,
            robot=self.robot,
            can_execute=False,
        )

        self.assertEqual(self.get_robot_permission(), 0)
