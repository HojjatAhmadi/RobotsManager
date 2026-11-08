import logging
import os
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from django.utils import timezone

from ..models import RobotExecution
from ..robots_runtime import RobotDriverRegistry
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

    if function == "paziresh":
        _start_paziresh(execution, robot_logger)
    elif function == "test_links_robot":
        _start_test(execution, robot_logger)
    else:
        error_msg = (
            f"execute_function '{function}' for robot {robot_name} "
            f"is not implemented; skipping."
        )
        logger.warning(error_msg)
        robot_logger.warning(error_msg)
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])


def _start_paziresh(execution: RobotExecution, robot_logger):
    """
    Start the Paziresh robot execution.
    
    Initializes Chrome WebDriver, navigates to the target URL,
    and stores the driver in the registry for later use.
    All output is logged to console_log.
    """
    from selenium import webdriver

    execution.append_console_log("Initializing Chrome WebDriver...")
    execution.save_console_log()
    robot_logger.info("Initializing Chrome WebDriver")

    download_dir = Path(execution.work_dir) / "downloads"
    download_dir.mkdir(parents=True, exist_ok=True)
    chrome_profile_dir = (
        Path(execution.work_dir) / "chrome_profiles" / str(uuid.uuid4())
    )
    chrome_profile_dir.mkdir(parents=True, exist_ok=True)

    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={str(chrome_profile_dir)}")
    prefs = {
        "download.default_directory": str(download_dir),
        "download.prompt_for_download": False,
        "directory_upgrade": True,
        "safebrowsing.enabled": True,
    }
    options.add_experimental_option("prefs", prefs)
    
    try:
        driver = webdriver.Chrome(options=options)
        execution.append_console_log("Chrome driver started successfully")
        execution.save_console_log()
        robot_logger.info("Chrome driver started successfully")
    except Exception as e:
        error_msg = f"Failed to start Chrome driver: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        raise

    target_url = "https://paziresh.azmoon.iau.ir/dashboard"
    execution.append_console_log(f"Navigating to {target_url}...")
    execution.save_console_log()
    robot_logger.info(f"Navigating to {target_url}")
    
    try:
        driver.get(target_url)
        execution.append_console_log("Paziresh page loaded successfully")
        execution.save_console_log()
        robot_logger.info("Paziresh page open successfully")
    except Exception as e:
        error_msg = f"Failed to navigate to page: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        driver.quit()
        raise

    RobotDriverRegistry.set(execution.id, driver)
    execution.append_console_log("Driver registered for future captcha/credential submission")
    execution.save_console_log()

    # paziresh waits for the frontend to submit the captcha and credentials,
    # so the execution enters a waiting state instead of completing here.
    execution.status = "captcha"
    execution.save(update_fields=["status"])

def _start_test(execution: RobotExecution, robot_logger):
    """
    Start the test_links_robot execution.
    
    Initializes Chrome WebDriver, navigates to the target URL from execution
    inputs, extracts links from the page, and logs results to console_log.
    """
    from selenium import webdriver

    # Get the target URL from execution inputs
    inputs = execution.inputs or []
    target_url = 'https://fa.wikipedia.org/wiki/%D8%B5%D9%81%D8%AD%D9%87%D9%94_%D8%A7%D8%B5%D9%84%DB%8C'
    
    if not target_url:
        error_msg = "No URL provided in execution inputs for test robot"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        execution.status = "failed"
        execution.save(update_fields=["status"])
        return

    execution.append_console_log(f"Initializing Chrome WebDriver for URL: {target_url}...")
    execution.save_console_log()
    robot_logger.info(f"Initializing Chrome WebDriver for URL: {target_url}")

    
    try:
        driver = webdriver.Chrome()
        execution.append_console_log("Chrome driver started successfully")
        execution.save_console_log()
        robot_logger.info("Chrome driver started successfully")
    except Exception as e:
        error_msg = f"Failed to start Chrome driver: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        execution.status = "failed"
        execution.save(update_fields=["status"])
        raise

    try:
        execution.append_console_log(f"Navigating to {target_url}...")
        execution.save_console_log()
        robot_logger.info(f"Navigating to {target_url}")
        
        # Import and call the actual test robot function
        from robots_function.test import test_links_robot
        results = test_links_robot(driver, target_url)
        
        execution.append_console_log(f"Found {len(results)} links on page")
        execution.save_console_log()
        robot_logger.info(f"Found {len(results)} links on page")
        
        # Log each link found
        for idx, (text, href) in enumerate(results, 1):
            safe_text = text[:50] if text else "(no text)"
            execution.append_console_log(f"  {idx}. {safe_text} -> {href}")
            execution.save_console_log()
        
        execution.append_console_log("Test robot completed successfully")
        execution.save_console_log()
        robot_logger.info("Test robot completed successfully")

        execution.status = "finished"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])

    except Exception as e:
        error_msg = f"Failed during test robot execution: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        try:
            driver.quit()
        except Exception:
            pass  # Driver may already be closed
        execution.status = "failed"
        execution.save(update_fields=["status"])
        raise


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
