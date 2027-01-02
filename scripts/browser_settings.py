"""Selenium navigation synchronization for live Django POST forms and sortable columns.

Use only in the isolated comparison subprocess. Keep Django tests, site code,
assertions, database connections and the browser's default actions unchanged.
"""
from selenium.webdriver.chrome import webdriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as conditions
from selenium.webdriver.support.ui import WebDriverWait

from replay_settings import DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, TEST_RUNNER, USE_TZ


class NavigationElement(WebElement):
    """Wait for sortable column navigation and same-tab form submissions."""

    def click(self):
        driver = self.parent
        navigation = driver.execute_script("""
            const el = arguments[0], form = el.form;
            if (!window.opener && el.matches("th.sortable") && el.querySelector("a[href]")) {
                document[Symbol.for('django.replay.sort')] = true;
                return 'sort';
            }
            // Popup responses close their own window. The caller waits for closure.
            if (window.opener || el.tagName !== 'INPUT' || el.type !== 'submit' || !form ||
                form.method !== 'post' || (form.target && form.target !== '_self') ||
                el.hasAttribute('formtarget')) return false;
            const key = Symbol.for('django.replay.submit');
            const state = {event: null, form};
            state.observe = e => { state.event = e; };
            window[key] = state;
            form.addEventListener('submit', state.observe, {capture: true, once: true});
            return true;
        """, self)
        super().click()
        # A dialog belongs to the test. Do not send a DOM command that
        # would trigger ChromeDriver's unhandled prompt policy.
        if not navigation or conditions.alert_is_present()(driver):
            return
        if navigation == "sort":
            WebDriverWait(driver, 10, poll_frequency=0.05).until(
                lambda browser: browser.execute_script("""
                    return !document[Symbol.for('django.replay.sort')] &&
                        document.readyState === 'complete';
                """)
            )
            return
        # Avoid accessing a previous document's elements during a pending
        # navigation. Only a submitted, uncanceled form requires a new page.
        WebDriverWait(driver, 10, poll_frequency=0.05).until(
            lambda browser: browser.execute_script("""
                const key = Symbol.for('django.replay.submit');
                const state = window[key];
                if (!state) return document.readyState !== 'loading';
                if (state.event && !state.event.defaultPrevented) return false;
                state.form.removeEventListener('submit', state.observe, true);
                delete window[key];
                return true;
            """)
        )


class NavigationChrome(webdriver.WebDriver):
    def create_web_element(self, element_id):
        return NavigationElement(self, element_id)


# Django's Selenium runner imports this provider by its dotted path.
webdriver.WebDriver = NavigationChrome
