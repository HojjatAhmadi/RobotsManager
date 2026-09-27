import logging
import os
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..models import RobotExecution
from ..robots_runtime import RobotDriverRegistry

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
    """
    function = execution.robot.execute_function
    work_dir = execution.work_dir
    robot_name = execution.robot.name

    robot_logger = setup_robot_logger(robot_name, work_dir)

    if function is None:
        logger.warning(
            f"Robot {robot_name} has no execute_function; skipping."
        )
        robot_logger.warning(
            f"Robot {robot_name} has no execute_function; skipping."
        )
        return

    if function == "paziresh":
        _start_paziresh(execution, robot_logger)
    else:
        logger.warning(
            f"execute_function '{function}' for robot {robot_name} "
            f"is not implemented; skipping."
        )


def _start_paziresh(execution: RobotExecution, robot_logger):
    from selenium import webdriver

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
    driver = webdriver.Chrome(options=options)
    robot_logger.info("Chrome driver started successfully")
    driver.get("https://paziresh.azmoon.iau.ir/dashboard")
    RobotDriverRegistry.set(execution.id, driver)
    robot_logger.info("Paziresh page open successfully")


def enter_date(rid, username, password, captcha, download_dir, target_dir, mid_year):
    """
    Submit credentials for a paziresh execution.  The driver is resolved
    from ``RobotDriverRegistry`` using the execution ID.

    Kept as a thin wrapper so tests can mock it independently.
    """
    from robots_function.paziresh import enter_date as paziresh_enter_date

    driver = RobotDriverRegistry.get(rid)
    if not driver:
        raise RuntimeError("Driver not found or expired")

    paziresh_enter_date(
        driver=driver,
        _username=username,
        _password=password,
        _captcha=captcha,
        download_dir=download_dir,
        target_dir=target_dir,
        mid_year=mid_year,
    )


def save_captcha(rid, execution: RobotExecution):
    """
    Capture the captcha image using the driver stored in
    ``RobotDriverRegistry`` for this execution.
    """
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    base_path = Path(execution.work_dir)
    captcha_path = base_path / "captcha.png"
    driver = RobotDriverRegistry.get(rid)
    if not driver:
        raise RuntimeError("Driver not found or expired")

    image = WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.XPATH, "//img[@alt='captcha']"))
    )
    image.screenshot(str(captcha_path))
