import time

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By


def test_links_robot(driver, url):
    try:
        print(f"Opening: {url}")
        driver.get(url)

        time.sleep(3)

        links = driver.find_elements(By.TAG_NAME, "a")

        print(f"Found {len(links)} links")

        results = []
        for index, link in enumerate(links, start=1):
            text = link.text.strip()
            href = link.get_attribute("href")

            print(f"{index}. {text} -> {href}")
            results.append((text, href))

        return results

    finally:
        driver.quit()


# if __name__ == "__main__":
#     driver = webdriver.Chrome()
#     test_links_robot(driver, "https://en.wikipedia.org/wiki/Data_structure")
