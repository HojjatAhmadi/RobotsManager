import logging
import os
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from django.utils import timezone

from ..models import RobotExecution
from ..robots_runtime import RobotDriverRegistry
from ..robot_functions import get_robot_function
from .console_logger import ConsoleLogHandler, capture_output, get_captured_output
from .logging_utils import setup_execution_logging, log_exception

logger = logging.getLogger("robots")


def setup_robot_logger(robot_name: str, work_dir: str):
    os.makedirs(work_dir, exist_ok=True)

    log_file = os.path.join(work_dir, "robot.log")

    robot_logger = logging.getLogger(f"robot.{robot_name}")
    robot_logger.setLevel(logging.INFO)

    if robot_logger.handlers:
        return robot_logger

    handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )
    handler.setFormatter(formatter)
    robot_logger.addHandler(handler)

    return robot_logger


def execute_robot(execution: RobotExecution):
    """
    Isolated entry point for executing a single robot.

    Resolves the robot's ``execute_function`` and dispatches to the
    appropriate Selenium implementation.  This is the only function
    that imports Selenium-dependent modules so tests can mock it
    without requiring a browser.
    
    Logs all execution steps to RobotExecution.console_log.
    """
    function = execution.robot.execute_function
    work_dir = execution.work_dir
    robot_name = execution.robot.name

    # Set up logging that writes to both console_log and file
    robot_logger = setup_execution_logging(execution)
    
    # Log execution start
    execution.append_console_log(
        f"Starting execution for robot '{robot_name}' "
        f"(function: {function or 'none'})"
    )
    execution.save_console_log()
    robot_logger.info(f"Starting execution for robot '{robot_name}'")

    if function is None or function == "":
        error_msg = f"Robot {robot_name} has no execute_function; cannot proceed."
        logger.warning(error_msg)
        robot_logger.warning(error_msg)
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
        return

    # Resolve the robot function through the allowlisted registry.  This
    # prevents arbitrary function invocation from an untrusted
    # execute_function value.
    try:
        robot_func = get_robot_function(function)
    except ValueError as e:
        error_msg = str(e)
        logger.warning(error_msg)
        robot_logger.warning(error_msg)
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
        return

    # Delegates to the allowlisted implementation, passing the validated
    # inputs stored on the execution.
    robot_func(execution, execution.inputs or {})


def enter_date(rid, username, password, captcha, download_dir, target_dir, mid_year):
    """
    Submit credentials for a paziresh execution.  The driver is resolved
    from ``RobotDriverRegistry`` using the execution ID.

    Kept as a thin wrapper so tests can mock it independently.
    """
    from robots_function.paziresh import enter_date as paziresh_enter_date

    # Load execution to get logger
    execution = RobotExecution.objects.get(pk=rid)
    
    execution.append_console_log("Submitting credentials and captcha...")
    execution.save_console_log()

    driver = RobotDriverRegistry.get(rid)
    if not driver:
        error_msg = "Driver not found or expired"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        raise RuntimeError(error_msg)

    try:
        paziresh_enter_date(
            driver=driver,
            _username=username,
            _password=password,
            _captcha=captcha,
            download_dir=download_dir,
            target_dir=target_dir,
            mid_year=mid_year,
        )
        execution.append_console_log("Credentials submitted successfully")
        execution.save_console_log()

        execution.status = "finished"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
    except Exception as e:
        error_msg = f"Failed to submit credentials: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        raise


def save_captcha(rid, execution: RobotExecution):
    """
    Capture the captcha image using the driver stored in
    ``RobotDriverRegistry`` for this execution.
    """
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    execution.append_console_log("Capturing captcha image...")
    execution.save_console_log()

    base_path = Path(execution.work_dir)
    captcha_path = base_path / "captcha.png"
    driver = RobotDriverRegistry.get(rid)
    if not driver:
        error_msg = "Driver not found or expired"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        raise RuntimeError(error_msg)

    try:
        image = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, "//img[@alt='captcha']"))
        )
        image.screenshot(str(captcha_path))
        execution.append_console_log(f"Captcha captured successfully: {captcha_path}")
        execution.save_console_log()
    except Exception as e:
        error_msg = f"Failed to capture captcha: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        raise
