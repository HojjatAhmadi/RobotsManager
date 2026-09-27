from unittest.mock import MagicMock

from django.test import TestCase

from robots_function.test import test_links_robot


class TestLinksRobotTests(TestCase):
    def test_opens_url_with_driver(self):
        driver = MagicMock()
        url = "https://example.com"
        test_links_robot(driver, url)
        driver.get.assert_called_once_with(url)

    def test_finds_all_links_on_page(self):
        driver = MagicMock()
        link1 = MagicMock()
        link1.text = "Link One"
        link1.get_attribute.return_value = "https://example.com/1"
        link2 = MagicMock()
        link2.text = "Link Two"
        link2.get_attribute.return_value = "https://example.com/2"
        driver.find_elements.return_value = [link1, link2]

        test_links_robot(driver, "https://example.com")

        driver.find_elements.assert_called_once()
        call_args = driver.find_elements.call_args
        from selenium.webdriver.common.by import By
        self.assertEqual(call_args[0][0], By.TAG_NAME)
        self.assertEqual(call_args[0][1], "a")

    def test_returns_link_data(self):
        driver = MagicMock()
        link1 = MagicMock()
        link1.text = "Home "
        link1.get_attribute.return_value = "https://example.com/home"
        link2 = MagicMock()
        link2.text = "About "
        link2.get_attribute.return_value = "https://example.com/about"
        driver.find_elements.return_value = [link1, link2]

        results = test_links_robot(driver, "https://example.com")

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], ("Home", "https://example.com/home"))
        self.assertEqual(results[1], ("About", "https://example.com/about"))

    def test_calls_driver_quit_on_completion(self):
        driver = MagicMock()
        driver.find_elements.return_value = []
        test_links_robot(driver, "https://example.com")
        driver.quit.assert_called_once()

    def test_calls_driver_quit_on_error(self):
        driver = MagicMock()
        driver.get.side_effect = Exception("boom")
        with self.assertRaises(Exception):
            test_links_robot(driver, "https://example.com")
        driver.quit.assert_called_once()

    def test_no_links_returns_empty_list(self):
        driver = MagicMock()
        driver.find_elements.return_value = []
        results = test_links_robot(driver, "https://example.com")
        self.assertEqual(results, [])

    def test_strips_whitespace_from_link_text(self):
        driver = MagicMock()
        link = MagicMock()
        link.text = "  Spaced Link  "
        link.get_attribute.return_value = "https://example.com/spaced"
        driver.find_elements.return_value = [link]

        results = test_links_robot(driver, "https://example.com")

        self.assertEqual(results[0], ("Spaced Link", "https://example.com/spaced"))
