from unittest.mock import patch, MagicMock
import sys

from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status as http_status

from robot.models import Robot, Type
from role.models import Role, RobotPermission
from user.models import User

from .models import RobotExecution
from .runner.runner import RobotRunner
from .runner.console_logger import ConsoleLogHandler, capture_output, get_captured_output
from .runner.logging_utils import setup_execution_logging, log_exception
from .queue_processor import QueueProcessor


def _make_role(name):
    return Role.objects.create(name=name)


def _make_user(username, role):
    return User.objects.create_user(
        username=username, password="testpass123", roles=role
    )


def _make_robot(name, execute_function, type_obj):
    return Robot.objects.create(
        name=name,
        description="Test",
        type=type_obj,
        execute_function=execute_function,
    )


def _make_execution(user, robot, status="queued", inputs=None, queued_at=None):
    execution = RobotExecution.objects.create(
        user=user,
        robot=robot,
        inputs=inputs if inputs is not None else ["test.txt"],
        status=status,
    )
    if queued_at is not None:
        RobotExecution.objects.filter(pk=execution.pk).update(queued_at=queued_at)
    return execution


class RobotRunnerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot("TestRobot", "paziresh", cls.type)

    def _create_execution(self):
        return RobotExecution.objects.create(
            user=self.user,
            robot=self.robot,
            inputs=["test.txt"],
            status='queued',
        )

    def test_runner_queued_to_running_to_finished(self):
        """Successful execution transitions queued -> running -> finished."""
        execution = self._create_execution()
        runner = RobotRunner()
        with patch(
            "robot_executions.runner.runner.execute_robot"
        ) as mock_execute:
            runner.run(execution.id)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "finished")
        self.assertIsNotNone(execution.started_at)
        self.assertIsNotNone(execution.finished_at)
        mock_execute.assert_called_once()

    def test_runner_sets_started_at_on_start(self):
        """started_at must represent actual start time, not queue time."""
        execution = self._create_execution()
        self.assertIsNone(execution.started_at)
        runner = RobotRunner()
        with patch("robot_executions.runner.runner.execute_robot"):
            runner.run(execution.id)
        execution.refresh_from_db()
        self.assertIsNotNone(execution.started_at)
        self.assertGreaterEqual(execution.started_at, execution.queued_at)

    def test_runner_sets_failed_status_on_exception(self):
        """When execute_robot raises, status is failed with finished_at."""
        execution = self._create_execution()
        runner = RobotRunner()
        with self.assertRaises(Exception), patch(
            "robot_executions.runner.runner.execute_robot",
            side_effect=Exception("test error"),
        ):
            runner.run(execution.id)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIsNotNone(execution.finished_at)

    def test_runner_does_not_overwrite_captcha_waiting_state(self):
        """paziresh leaves execution in captcha; runner must not finish it."""
        execution = self._create_execution()
        execution.status = "captcha"
        execution.save(update_fields=["status"])
        runner = RobotRunner()
        with patch("robot_executions.runner.runner.execute_robot"):
            runner.run(execution.id)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "captcha")

    def test_runner_ignores_terminal_executions(self):
        """Already-finished executions are not re-run."""
        execution = self._create_execution()
        execution.status = "finished"
        execution.save(update_fields=["status"])
        runner = RobotRunner()
        with patch(
            "robot_executions.runner.runner.execute_robot"
        ) as mock_execute:
            runner.run(execution.id)
        mock_execute.assert_not_called()
        execution.refresh_from_db()
        self.assertEqual(execution.status, "finished")

    def test_missing_execution_id_raises_does_not_exist(self):
        runner = RobotRunner()
        with self.assertRaises(RobotExecution.DoesNotExist):
            runner.run(99999)

    def test_none_execute_function_sets_failed_status(self):
        robot = _make_robot("NoneFuncRobot", None, self.type)
        execution = RobotExecution.objects.create(
            user=self.user, robot=robot, inputs=["test.txt"]
        )
        from robot_executions.runner.executor import execute_robot
        execute_robot(execution)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIsNotNone(execution.finished_at)

    def test_unimplemented_execute_function_sets_failed_status(self):
        robot = _make_robot("UnknownFuncRobot", "nonexistent", self.type)
        execution = RobotExecution.objects.create(
            user=self.user, robot=robot, inputs=["test.txt"]
        )
        from robot_executions.runner.executor import execute_robot
        execute_robot(execution)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIsNotNone(execution.finished_at)


class ConsoleLogTests(TestCase):
    """Tests for console_log logging functionality."""

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot("TestRobot", "paziresh", cls.type)

    def _create_execution(self):
        return RobotExecution.objects.create(
            user=self.user,
            robot=self.robot,
            inputs=["test.txt"],
        )

    def test_append_console_log_adds_timestamp(self):
        execution = self._create_execution()
        execution.append_console_log("Test message")
        execution.save_console_log()
        execution.refresh_from_db()
        self.assertIn("Test message", execution.console_log)
        self.assertIn("[", execution.console_log)
        self.assertIn("]", execution.console_log)

    def test_append_console_log_preserves_existing_logs(self):
        execution = self._create_execution()
        execution.console_log = "[2024-01-01 00:00:00] Existing log\n"
        execution.save()
        execution.append_console_log("New message")
        execution.save_console_log()
        execution.refresh_from_db()
        self.assertIn("Existing log", execution.console_log)
        self.assertIn("New message", execution.console_log)

    def test_console_log_handler_writes_to_database(self):
        execution = self._create_execution()
        handler = ConsoleLogHandler(execution)
        handler.setLevel(0)

        # Create a log record
        import logging
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="Test log message",
            args=(),
            exc_info=None,
        )

        handler.emit(record)
        handler.flush()  # Flush the buffer
        execution.refresh_from_db()
        self.assertIn("Test log message", execution.console_log)
        handler.close()

    def test_log_exception_writes_traceback(self):
        execution = self._create_execution()
        try:
            raise ValueError("Test exception")
        except Exception as e:
            log_exception(execution, e)
        execution.refresh_from_db()
        self.assertIn("ValueError", execution.console_log)
        self.assertIn("Test exception", execution.console_log)
        self.assertIn("Traceback", execution.console_log)

    def test_execute_robot_logs_start_message(self):
        robot = _make_robot("LogTestRobot", "", self.type)
        execution = RobotExecution.objects.create(
            user=self.user, robot=robot, inputs=["test.txt"],
        )
        from robot_executions.runner.executor import execute_robot
        execute_robot(execution)
        execution.refresh_from_db()
        self.assertIn("Starting execution", execution.console_log)
        self.assertIn("LogTestRobot", execution.console_log)

    def test_execute_robot_logs_failure_for_unknown_function(self):
        robot = _make_robot("UnknownFuncRobot", "nonexistent", self.type)
        execution = RobotExecution.objects.create(
            user=self.user, robot=robot, inputs=["test.txt"],
        )
        from robot_executions.runner.executor import execute_robot
        execute_robot(execution)
        execution.refresh_from_db()
        self.assertIn("FAILED", execution.console_log)
        self.assertIn("nonexistent", execution.console_log)

    def test_capture_output_captures_stdout(self):
        with capture_output() as (stdout, stderr):
            print("Test stdout output")
        output = get_captured_output(stdout, stderr)
        self.assertIn("Test stdout output", output)

    def test_capture_output_captures_stderr(self):
        with capture_output() as (stdout, stderr):
            print("Test stderr output", file=sys.stderr)
        output = get_captured_output(stdout, stderr)
        self.assertIn("Test stderr output", output)

    def test_get_captured_output_returns_none_when_empty(self):
        with capture_output() as (stdout, stderr):
            pass
        output = get_captured_output(stdout, stderr)
        self.assertIsNone(output)


class ExecutionLoggingIntegrationTests(TestCase):
    """Integration tests for execution logging."""

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot("IntegrationTestRobot", "paziresh", cls.type)

    def _create_execution(self):
        return RobotExecution.objects.create(
            user=self.user,
            robot=self.robot,
            inputs=["test.txt"],
            status='queued',
        )

    def test_runner_logs_exception_to_console(self):
        execution = self._create_execution()
        runner = RobotRunner()
        with patch(
            "robot_executions.runner.runner.execute_robot",
            side_effect=Exception("Integration test error"),
        ):
            try:
                runner.run(execution.id)
            except Exception:
                pass
        execution.refresh_from_db()
        self.assertIn("Integration test error", execution.console_log)
        self.assertIn("Traceback", execution.console_log)


class TestRobotIntegrationTests(TestCase):
    """Integration tests for test_links_robot execution."""

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot(
            "TestLinksRobot", "test_links_robot", cls.type
        )

    def _create_execution(self, inputs=None):
        return RobotExecution.objects.create(
            user=self.user,
            robot=self.robot,
            inputs=inputs if inputs is not None else ["https://example.com"],
        )

    @patch("selenium.webdriver.Chrome")
    @patch("robots_function.test.test_links_robot")
    def test_dispatch_to_test_links_robot(self, mock_test, mock_chrome):
        """Successful test_links_robot reaches finished terminal state."""
        mock_driver = MagicMock()
        mock_chrome.return_value = mock_driver
        mock_test.return_value = [("Link 1", "http://example.com/1")]
        execution = self._create_execution()
        from robot_executions.runner.executor import execute_robot
        execute_robot(execution)
        mock_test.assert_called_once()
        self.assertEqual(
            mock_test.call_args[0][1],
            "https://fa.wikipedia.org/wiki/%D8%B5%D9%81%D8%AD%D9%87%D9%94_%D8%A7%D8%B5%D9%84%DB%8C",
        )
        execution.refresh_from_db()
        self.assertEqual(execution.status, "finished")
        self.assertIsNotNone(execution.finished_at)

    @patch("selenium.webdriver.Chrome")
    def test_test_robot_with_missing_url(self, mock_chrome):
        """Chrome failure is handled as a failed execution."""
        mock_chrome.side_effect = Exception("Chrome not found")
        execution = self._create_execution(inputs=[])
        from robot_executions.runner.executor import execute_robot
        with self.assertRaises(Exception):
            execute_robot(execution)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIn("Failed to start Chrome driver", execution.console_log)

    @patch("selenium.webdriver.Chrome")
    def test_test_robot_chrome_failure_logs_error(self, mock_chrome):
        mock_chrome.side_effect = Exception("Chrome not found")
        execution = self._create_execution()
        from robot_executions.runner.executor import execute_robot
        with self.assertRaises(Exception):
            execute_robot(execution)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIn("Failed to start Chrome driver", execution.console_log)

    @patch("selenium.webdriver.Chrome")
    def test_test_robot_navigation_failure_logs_error(self, mock_chrome):
        mock_driver = MagicMock()
        mock_chrome.return_value = mock_driver
        mock_driver.get.side_effect = Exception("Page not found")
        execution = self._create_execution()
        from robot_executions.runner.executor import execute_robot
        with self.assertRaises(Exception):
            execute_robot(execution)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "failed")
        self.assertIn("Failed during test robot execution", execution.console_log)


class QueueProcessorTests(TestCase):
    """Tests for the queue processor."""

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot("TestRobot", "test_links_robot", cls.type)

    def test_process_next_returns_none_when_no_queue(self):
        processor = QueueProcessor()
        result = processor.process_next()
        self.assertIsNone(result)

    def test_fifo_ordering_by_queued_at(self):
        """The oldest queued execution (by queued_at) is processed first."""
        now = timezone.now()
        e_new = _make_execution(self.user, self.robot, queued_at=now)
        e_mid = _make_execution(self.user, self.robot, queued_at=now - timezone.timedelta(minutes=2))
        e_old = _make_execution(self.user, self.robot, queued_at=now - timezone.timedelta(minutes=5))

        with patch("robot_executions.queue_processor.RobotRunner"):
            processor = QueueProcessor()
            first = processor.process_next()
            self.assertEqual(first.id, e_old.id)
            second = processor.process_next()
            self.assertEqual(second.id, e_mid.id)
            third = processor.process_next()
            self.assertEqual(third.id, e_new.id)
            self.assertIsNone(processor.process_next())

    def test_process_next_processes_queued_execution(self):
        execution = _make_execution(self.user, self.robot)
        with patch("robot_executions.queue_processor.RobotRunner") as mock_runner:
            processor = QueueProcessor()
            result = processor.process_next()
            self.assertEqual(result.id, execution.id)
            mock_runner.assert_called_once()

    def test_process_next_sets_started_at_on_claim(self):
        execution = _make_execution(self.user, self.robot)
        self.assertIsNone(execution.started_at)
        with patch("robot_executions.queue_processor.RobotRunner"):
            processor = QueueProcessor()
            processor.process_next()
        execution.refresh_from_db()
        self.assertEqual(execution.status, "running")
        self.assertIsNotNone(execution.started_at)

    def test_process_next_skips_non_queued(self):
        RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='running'
        )
        RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='finished'
        )
        processor = QueueProcessor()
        result = processor.process_next()
        self.assertIsNone(result)

    def test_run_once_processes_all_queued(self):
        for i in range(3):
            _make_execution(self.user, self.robot)
        with patch("robot_executions.queue_processor.RobotRunner") as mock_runner:
            processor = QueueProcessor()
            processed = processor.run_once()
        self.assertEqual(processed, 3)
        self.assertEqual(mock_runner.call_count, 3)


class AsyncExecutionTests(TestCase):
    """Tests for async queue-based execution via the API."""

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("test_role")
        cls.type = Type.objects.create(name="test")
        cls.user = _make_user("testuser", cls.role)
        cls.robot = _make_robot("TestRobot", "paziresh", cls.type)
        RobotPermission.objects.create(role=cls.role, robot=cls.robot, can_execute=True)

    def _auth_client(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def test_start_execution_creates_queued_record(self):
        client = self._auth_client(self.user)
        response = client.post(
            '/api/robots/execution/start/',
            {'rid': self.robot.pk},
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data['status'], 'queued')
        execution = RobotExecution.objects.get(pk=response.data['id'])
        self.assertEqual(execution.status, 'queued')
        self.assertEqual(execution.user, self.user)
        self.assertIsNotNone(execution.queued_at)
        self.assertIsNone(execution.started_at)

    def test_start_execution_requires_execute_permission(self):
        """Frontend can_use is not authorization: missing permission -> 403."""
        no_perm_role = _make_role("no_perm_role")
        no_perm_user = _make_user("noperm", no_perm_role)
        client = self._auth_client(no_perm_user)
        response = client.post(
            '/api/robots/execution/start/',
            {'rid': self.robot.pk},
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)
        self.assertEqual(RobotExecution.objects.count(), 0)

    def test_start_execution_does_not_run_robot(self):
        with patch("robot_executions.runner.runner.execute_robot") as mock_execute:
            client = self._auth_client(self.user)
            response = client.post(
                '/api/robots/execution/start/',
                {'rid': self.robot.pk},
                format='json'
            )
            self.assertEqual(response.status_code, http_status.HTTP_202_ACCEPTED)
            mock_execute.assert_not_called()

    def test_duplicate_queued_execution_returns_429(self):
        RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='queued'
        )
        client = self._auth_client(self.user)
        response = client.post(
            '/api/robots/execution/start/', {'rid': self.robot.pk}, format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_429_TOO_MANY_REQUESTS)

    def test_different_user_can_queue_same_robot(self):
        RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='queued'
        )
        role2 = _make_role("role2")
        user2 = _make_user("user2", role2)
        RobotPermission.objects.create(role=role2, robot=self.robot, can_execute=True)
        client = self._auth_client(user2)
        response = client.post(
            '/api/robots/execution/start/', {'rid': self.robot.pk}, format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_202_ACCEPTED)

    def test_user_cannot_access_another_users_execution(self):
        """Security: user B cannot read/submit captcha for user A's execution."""
        other_role = _make_role("other_role")
        other_user = _make_user("other", other_role)
        RobotPermission.objects.create(
            role=other_role, robot=self.robot, can_execute=True
        )
        execution = RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='captcha'
        )
        client = self._auth_client(other_user)

        # GET detail of another user's execution -> 404
        response = client.get(
            '/api/robots/execution/', {'pk': execution.pk}, format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

        # captcha submit on another user's execution -> 404
        response = client.post(
            '/api/robots/execution/captcha/',
            {'rid': execution.pk, 'captcha': '1234'},
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

        # credential submit on another user's execution -> 404
        response = client.patch(
            '/api/robots/execution/',
            {'pk': execution.pk, 'captcha': '1234', 'username': 'u', 'password': 'p'},
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

    def test_get_list_returns_only_own_executions(self):
        RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["a"], status='queued'
        )
        other_role = _make_role("other_role")
        other_user = _make_user("other", other_role)
        RobotExecution.objects.create(
            user=other_user, robot=self.robot, inputs=["b"], status='queued'
        )
        client = self._auth_client(self.user)
        response = client.get('/api/robots/execution/', format='json')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['inputs'], ["a"])

    def test_captcha_submission_moves_to_finished(self):
        """Valid credential submission finishes a captcha-waiting execution."""
        execution = RobotExecution.objects.create(
            user=self.user, robot=self.robot, inputs=["test.txt"], status='captcha'
        )
        from robot_executions.robots_runtime import RobotDriverRegistry
        mock_driver = MagicMock()
        RobotDriverRegistry.set(execution.id, mock_driver)

        # robots_function.paziresh does not exist as a module; inject a fake
        # so `enter_date` can import it without touching Selenium.
        import sys
        from types import ModuleType
        fake_paziresh = ModuleType("robots_function.paziresh")
        fake_paziresh.enter_date = MagicMock()
        sys.modules["robots_function.paziresh"] = fake_paziresh

        client = self._auth_client(self.user)
        response = client.patch(
            '/api/robots/execution/',
            {
                'pk': execution.pk,
                'captcha': '1234',
                'username': 'u',
                'password': 'p',
            },
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        fake_paziresh.enter_date.assert_called_once()
        execution.refresh_from_db()
        self.assertEqual(execution.status, "finished")
        self.assertIsNotNone(execution.finished_at)
        mock_driver.quit.assert_not_called()
        RobotDriverRegistry.remove(execution.id)

    def test_missing_rid_returns_400(self):
        client = self._auth_client(self.user)
        response = client.post(
            '/api/robots/execution/start/', {}, format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_400_BAD_REQUEST)

    def test_invalid_robot_returns_404(self):
        client = self._auth_client(self.user)
        response = client.post(
            '/api/robots/execution/start/', {'rid': 99999}, format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

    def test_inputs_are_passed_to_execution(self):
        client = self._auth_client(self.user)
        response = client.post(
            '/api/robots/execution/start/',
            {'rid': self.robot.pk, 'inputs': ['url1', 'url2']},
            format='json'
        )
        self.assertEqual(response.status_code, http_status.HTTP_202_ACCEPTED)
        execution = RobotExecution.objects.get(pk=response.data['id'])
        self.assertEqual(execution.inputs, ['url1', 'url2'])


class ConcurrencyClaimingTests(TestCase):
    """Atomic claiming must prevent an execution from being picked up twice.

    The queue processor claims an execution with a conditional UPDATE
    (``WHERE pk = ? AND status = 'queued'``).  Under concurrency only one
    worker can affect a row; a second attempt against the same row affects
    zero rows and moves on.  These tests prove that mechanism directly,
    avoiding SQLite's unreliable multi-threaded write locking in the test DB.
    """

    @classmethod
    def setUpTestData(cls):
        cls.role = _make_role("conc_role")
        cls.type = Type.objects.create(name="conc_type")
        cls.user = _make_user("concuser", cls.role)
        cls.robot = _make_robot("ConcRobot", "test_links_robot", cls.type)

    def test_sequential_claiming_returns_each_execution_once(self):
        """Claiming queued executions one at a time never returns a duplicate."""
        executions = [_make_execution(self.user, self.robot) for _ in range(5)]
        ids = {e.id for e in executions}
        processor = QueueProcessor()
        claimed = []
        with patch("robot_executions.queue_processor.RobotRunner"):
            while True:
                execution = processor.process_next()
                if execution is None:
                    break
                claimed.append(execution.id)

        self.assertEqual(set(claimed), ids)
        self.assertEqual(len(claimed), len(ids))
        # Every claimed execution moved off "queued" (started_at set).
        self.assertEqual(
            RobotExecution.objects.filter(status="queued").count(), 0
        )
        for eid in ids:
            execution = RobotExecution.objects.get(pk=eid)
            self.assertNotEqual(execution.status, "queued")
            self.assertIsNotNone(execution.started_at)

    def test_conditional_update_prevents_double_claim(self):
        """The conditional UPDATE affects zero rows once status is no longer queued."""
        execution = _make_execution(self.user, self.robot)
        updated_first = RobotExecution.objects.filter(
            pk=execution.pk, status="queued"
        ).update(status="running", started_at=timezone.now())
        updated_second = RobotExecution.objects.filter(
            pk=execution.pk, status="queued"
        ).update(status="running")
        self.assertEqual(updated_first, 1)
        self.assertEqual(updated_second, 0)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "running")

    def test_process_next_claims_only_queued(self):
        """process_next never claims an execution that is not queued."""
        running = _make_execution(self.user, self.robot, status="running")
        finished = _make_execution(self.user, self.robot, status="finished")
        captcha = _make_execution(self.user, self.robot, status="captcha")
        processor = QueueProcessor()
        with patch("robot_executions.queue_processor.RobotRunner"):
            self.assertIsNone(processor.process_next())
        # None of the non-queued executions changed status.
        running.refresh_from_db()
        finished.refresh_from_db()
        captcha.refresh_from_db()
        self.assertEqual(running.status, "running")
        self.assertEqual(finished.status, "finished")
        self.assertEqual(captcha.status, "captcha")

