class RobotDriverRegistry:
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
