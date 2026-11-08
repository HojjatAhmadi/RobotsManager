class RobotDriverRegistry:
    """
    In-memory registry of live Selenium WebDriver instances keyed by
    execution id.

    The registry maps an execution id to the Chrome driver started for that
    execution so the captcha/credential submission endpoints
    (``save_captcha``, ``enter_date``) can reuse the same browser session.

    IMPORTANT LIMITATION: this registry lives in process memory.  It only
    works when the Django API and the queue worker run in the same process
    (e.g. the worker is started as a thread inside the Django process).  If
    the API and the worker run in separate processes, the worker's registry
    is empty and ``save_captcha``/``enter_date`` will fail with
    "Driver not found or expired".

    A live WebDriver object cannot be serialized or shared across processes.
    To run API and worker in separate processes you must either:
      * run them in a single OS process, or
      * replace this in-memory registry with an out-of-process store
        (e.g. Redis) keyed by execution id and re-open/reattach the driver
        in the worker process.

    Until then, deploy the API and the queue processor together.
    """

    _drivers = {}

    @classmethod
    def set(cls, rid, driver):
        cls._drivers[rid] = driver

    @classmethod
    def get(cls, rid):
        return cls._drivers.get(rid)

    @classmethod
    def remove(cls, rid):
        driver = cls._drivers.pop(rid, None)
        if driver:
            driver.quit()
