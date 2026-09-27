from unittest.mock import patch

from django.test import TestCase

from robot.models import Robot, Type
from user.models import User

from .models import RobotExecution
from .runner.runner import RobotRunner


class RobotRunnerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.type = Type.objects.create(name="test")
        cls.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        cls.robot = Robot.objects.create(
            name="TestRobot",
            description="Test",
            type=cls.type,
            execute_function="paziresh",
        )

    def _create_execution(self):
        return RobotExecution.objects.create(
            user=self.user,
            robot=self.robot,
            inputs=["test.txt"],
        )

    def test_loads_valid_execution_and_sets_running_status(self):
        execution = self._create_execution()
        runner = RobotRunner()
        with patch(
            "robot_executions.runner.runner.execute_robot"
        ) as mock_execute:
            runner.run(execution.id)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "running")
        mock_execute.assert_called_once()
        called_execution = mock_execute.call_args[0][0]
        self.assertEqual(called_execution.id, execution.id)

    def test_missing_execution_id_raises_does_not_exist(self):
        runner = RobotRunner()
        with self.assertRaises(RobotExecution.DoesNotExist):
            runner.run(99999)

    def test_selenium_isolated_behind_executor(self):
        execution = self._create_execution()
        runner = RobotRunner()
        with patch(
            "robot_executions.runner.runner.execute_robot"
        ) as mock_execute:
            runner.run(execution.id)
        mock_execute.assert_called_once()
        args, _ = mock_execute.call_args
        self.assertEqual(args[0].id, execution.id)

    def test_unknown_execute_function_does_not_call_selenium(self):
        robot = Robot.objects.create(
            name="UnknownRobot",
            description="Test",
            type=self.type,
            execute_function="nonexistent",
        )
        execution = RobotExecution.objects.create(
            user=self.user,
            robot=robot,
            inputs=["test.txt"],
        )

        import selenium.webdriver

        with patch.object(
            selenium.webdriver, "Chrome"
        ) as mock_chrome:
            from robot_executions.runner.executor import execute_robot

            execute_robot(execution)
            mock_chrome.assert_not_called()

    def test_empty_execute_function_does_not_call_selenium(self):
        robot = Robot.objects.create(
            name="EmptyFuncRobot",
            description="Test",
            type=self.type,
            execute_function="",
        )
        execution = RobotExecution.objects.create(
            user=self.user,
            robot=robot,
            inputs=["test.txt"],
        )

        import selenium.webdriver

        with patch.object(
            selenium.webdriver, "Chrome"
        ) as mock_chrome:
            from robot_executions.runner.executor import execute_robot

            execute_robot(execution)
            mock_chrome.assert_not_called()
