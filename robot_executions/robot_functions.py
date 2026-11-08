"""
Allowlisted robot function registry.

This module is the single, explicit place where robot implementations are
registered for execution.  Keys are the ``Robot.execute_function`` values;
values are callables with signature ``(execution, validated_inputs)``.

No dynamic import of user-supplied strings is performed.  Only names present
in this registry may be executed, which closes the arbitrary-function
invocation vector that an untrusted ``execute_function`` field would
otherwise open.
"""

import logging
import os
import uuid
from django.utils import timezone

logger = logging.getLogger("robots")

ROBOT_FUNCTION_REGISTRY = {}


def register(name):
    """Register a robot function implementation under ``name``."""

    def decorator(fn):
        ROBOT_FUNCTION_REGISTRY[name] = fn
        return fn

    return decorator


def get_robot_function(name):
    """Return the allowlisted callable for a robot execute_function name.

    Raises ``ValueError`` when the name is not allowlisted, preventing
    arbitrary function invocation from untrusted data.
    """
    if name not in ROBOT_FUNCTION_REGISTRY:
        raise ValueError(f"Robot function '{name}' is not allowlisted.")
    return ROBOT_FUNCTION_REGISTRY[name]


def _extract_url(validated_inputs):
    """Best-effort extraction of a URL string from validated inputs.

    Accepts both a dict (new contract) and a list (legacy) of values.
    """
    if isinstance(validated_inputs, dict):
        candidates = [validated_inputs.get(k) for k in ("url", "website", "target_url", "link")]
        candidates.extend(validated_inputs.values())
    elif isinstance(validated_inputs, (list, tuple)):
        candidates = list(validated_inputs)
    else:
        return None
    for value in candidates:
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value
    return None


@register("test_links_robot")
def run_test_links_robot(execution, validated_inputs):
    """Run the test_links_robot implementation with validated inputs."""
    from selenium import webdriver

    from robots_function.test import test_links_robot

    url = _extract_url(validated_inputs)
    if not url:
        error_msg = "No URL found in validated inputs for test_links_robot"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
        return

    work_dir = execution.work_dir
    execution.append_console_log(
        f"Initializing Chrome WebDriver for URL: {url}..."
    )
    execution.save_console_log()
    robot_logger = logging.getLogger(f"robot.{execution.robot.name}")
    robot_logger.info(f"Initializing Chrome WebDriver for URL: {url}")

    try:
        driver = webdriver.Chrome()
    except Exception as e:
        error_msg = f"Failed to start Chrome driver: {e}"
        execution.append_console_log(f"FAILED: {error_msg}")
        execution.save_console_log()
        robot_logger.error(error_msg)
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
        raise

    try:
        execution.append_console_log(f"Navigating to {url}...")
        execution.save_console_log()
        robot_logger.info(f"Navigating to {url}")

        results = test_links_robot(driver, url)

        execution.append_console_log(f"Found {len(results)} links on page")
        execution.save_console_log()
        robot_logger.info(f"Found {len(results)} links on page")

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
            pass
        execution.status = "failed"
        execution.save(update_fields=["status"])
        raise


@register("paziresh")
def run_paziresh(execution, validated_inputs):
    """Run the paziresh implementation.

    paziresh is a captcha-waiting flow: it starts Chrome, navigates to the
    target page, registers the driver, and leaves the execution in the
    ``captcha`` state awaiting credential submission via the API.  The
    validated inputs are not used to complete the execution here.
    """
    from selenium import webdriver

    execution.append_console_log("Initializing Chrome WebDriver...")
    execution.save_console_log()
    robot_logger = logging.getLogger(f"robot.{execution.robot.name}")
    robot_logger.info("Initializing Chrome WebDriver")

    download_dir = os.path.join(execution.work_dir, "downloads")
    os.makedirs(download_dir, exist_ok=True)
    chrome_profile_dir = os.path.join(
        execution.work_dir, "chrome_profiles", str(uuid.uuid4())
    )
    os.makedirs(chrome_profile_dir, exist_ok=True)

    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={chrome_profile_dir}")
    prefs = {
        "download.default_directory": download_dir,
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
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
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
        execution.status = "failed"
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "finished_at"])
        raise

    from ..robots_runtime import RobotDriverRegistry

    RobotDriverRegistry.set(execution.id, driver)
    execution.append_console_log("Driver registered for future captcha/credential submission")
    execution.save_console_log()

    execution.status = "captcha"
    execution.save(update_fields=["status"])
