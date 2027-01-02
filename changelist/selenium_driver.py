"""Small, test-only transport for Blood's Selenium operations on a local server.

All application code, test cases and expectations live in Blood. Each invocation
creates its own Chrome session. Drivers and browsers must be preinstalled.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


def execute(driver, origin, commands):
    observations = []
    for index, (operation, *args) in enumerate(commands):
        if operation == "get":
            path, = args
            if (not path.startswith("/") or path.startswith("//") or "\\" in path
                    or any(ord(ch) < 32 for ch in path)):
                raise ValueError("Expected a local application path")
            driver.get(origin + path)
            continue
        if operation == "resize":
            width, height = map(int, args)
            if not (320 <= width <= 2048 and 320 <= height <= 2048):
                raise ValueError("Invalid browser dimensions")
            driver.set_window_size(width, height)
            continue
        if operation == "keys":
            keys = {"tab": Keys.TAB, "return": Keys.RETURN}
            ActionChains(driver).send_keys(*(keys[key] for key in args)).perform()
            continue
        if operation == "refresh":
            driver.refresh()
            continue
        if operation == "back":
            driver.back()
            continue
        if operation in ("local-value", "session-value", "clear-local"):
            key, = args
            if operation == "clear-local":
                driver.execute_script("localStorage.removeItem(arguments[0])", key)
            else:
                script = ("return localStorage.getItem(arguments[0])" if operation == "local-value"
                          else "return sessionStorage.getItem(arguments[0])")
                value = driver.execute_script(script, key)
                observations.append([value if value is not None else "<missing>"])
            continue
        if operation in ("dismiss", "accept"):
            alert = driver.switch_to.alert
            try:
                observations.append([alert.text])
            finally:
                getattr(alert, operation)()
            continue
        if operation == "path":
            if not driver.current_url.startswith(origin + "/"):
                raise ValueError("Browser left test origin")
            observations.append([driver.current_url[len(origin):]])
            continue
        css, *params = args
        if operation == "wait-visible":
            node = WebDriverWait(driver, 12, poll_frequency=0.05).until(
                EC.visibility_of_element_located((By.CSS_SELECTOR, css)))
            observations.append([node.text])
            continue
        nodes = driver.find_elements(By.CSS_SELECTOR, css)
        if operation == "count":
            observations.append([str(len(nodes))])
            continue
        if not nodes:
            raise LookupError(f"Missing element for {operation}: {css}")
        if operation == "focus":
            observations.append([str(driver.switch_to.active_element == node).lower() for node in nodes])
        elif operation == "keys-to":
            keys = {"tab": Keys.TAB, "return": Keys.RETURN}
            nodes[0].send_keys(*(keys[key] for key in params))
        elif operation == "enter-page":
            nodes[0].send_keys(Keys.RETURN)
            WebDriverWait(driver, 12, poll_frequency=0.05).until(EC.staleness_of(nodes[0]))
        elif operation == "font":
            observations.append([node.value_of_css_property("font-family") for node in nodes])
        elif operation == "parent-width":
            observations.append([str(node.get_property("offsetParent").get_property("offsetWidth"))
                                 for node in nodes])
        elif operation == "width":
            observations.append([str(node.rect["width"]) for node in nodes])
        elif operation == "click":
            # Django's admin_login() waits for the old document to be
            # replaced before reading the destination. Chrome may finish a
            # click before the response to a form POST has been committed.
            wait_for_post = (commands[index + 1:index + 2] == [["path"]]
                             and nodes[0].get_property("type") == "submit")
            nodes[0].click()
            if wait_for_post:
                WebDriverWait(driver, 12, poll_frequency=0.05).until(EC.staleness_of(nodes[0]))
        elif operation == "shift":
            ActionChains(driver).key_down(Keys.SHIFT).click(nodes[0]).key_up(Keys.SHIFT).perform()
        elif operation == "type":
            nodes[0].clear()
            nodes[0].send_keys(params[0])
        elif operation == "select":
            Select(nodes[0]).select_by_value(params[0])
        elif operation == "valid":
            observations.append([str(driver.execute_script(
                "return arguments[0].checkValidity()", node)).lower() for node in nodes])
        elif operation == "tag":
            observations.append([node.tag_name for node in nodes])
        elif operation == "text":
            observations.append([node.text for node in nodes])
        elif operation == "displayed":
            observations.append([str(node.is_displayed()).lower() for node in nodes])
        elif operation == "selected":
            observations.append([str(node.is_selected()).lower() for node in nodes])
        elif operation == "attr":
            values = [node.get_attribute(params[0]) for node in nodes]
            observations.append([value if value is not None else "<missing>" for value in values])
        elif operation == "prop":
            values = [node.get_property(params[0]) for node in nodes]
            observations.append([str(value).lower() if isinstance(value, bool) else str(value) for value in values])
        else:
            raise ValueError(f"Unknown operation {operation!r}")
    return observations


def main():
    port = int(sys.argv[1])
    if not 0 < port <= 65535:
        raise ValueError("Invalid local port")
    commands = json.loads(sys.argv[2])
    if not isinstance(commands, list) or not 1 <= len(commands) <= 256:
        raise ValueError("Invalid command count")
    executable = Path(os.environ["SE_BROWSER_PATH"])
    service = Path(os.environ["SE_CHROMEDRIVER"])
    if not all(path.is_absolute() and path.is_file() for path in (executable, service)):
        raise ValueError("Explicit local browser and driver paths required")
    os.environ.update(SE_OFFLINE="true", SE_AVOID_STATS="true",
                      no_proxy="localhost,127.0.0.1,::1", NO_PROXY="localhost,127.0.0.1,::1")
    with tempfile.TemporaryDirectory(prefix="changelist-") as directory:
        os.environ["TMPDIR"] = directory
        options = webdriver.ChromeOptions()
        options.binary_location = str(executable)
        for arg in ("--headless=new", "--disable-background-networking", "--no-first-run",
                    "--disable-dev-shm-usage", "--no-proxy-server",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    "--window-size=1280,920"):
            options.add_argument(arg)
        with webdriver.Chrome(service=Service(str(service)), options=options) as driver:
            driver.set_page_load_timeout(12)
            data = execute(driver, f"http://127.0.0.1:{port}", commands)
            print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
