"""The local dev sign-in must be impossible to turn on anywhere but a laptop.

`check_dev_login_is_local` runs when the app starts (app/main.py). If someone sets
DEV_LOGIN_ENABLED=true on a deployed environment by mistake, the process must exit
instead of serving a "sign in as anyone" endpoint. See docs/auth.md.
"""

import pytest

from app.config import Settings, check_dev_login_is_local

LOCAL_FRONTEND = "http://localhost:5173"
DEPLOYED = "https://members.aiesecaustralia.org"


def test_disabled_never_raises_even_when_deployed() -> None:
    settings = Settings(dev_login_enabled=False, app_base_url=DEPLOYED, frontend_origin=DEPLOYED)

    check_dev_login_is_local(settings)


@pytest.mark.parametrize(
    "base_url",
    ["http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000"],
)
def test_enabled_on_localhost_is_allowed(base_url: str) -> None:
    settings = Settings(
        dev_login_enabled=True, app_base_url=base_url, frontend_origin=LOCAL_FRONTEND
    )

    check_dev_login_is_local(settings)


@pytest.mark.parametrize(
    "base_url",
    [
        "https://members-dev.aiesecaustralia.org",
        "http://localhost.evil.com",  # starts with "http://localhost", but isn't
        "http://evil.com/localhost",
        "",
    ],
)
def test_enabled_on_a_non_local_host_refuses_to_start(base_url: str) -> None:
    settings = Settings(
        dev_login_enabled=True, app_base_url=base_url, frontend_origin=LOCAL_FRONTEND
    )

    with pytest.raises(RuntimeError, match="DEV_LOGIN_ENABLED"):
        check_dev_login_is_local(settings)


def test_enabled_with_a_deployed_frontend_origin_refuses_to_start() -> None:
    settings = Settings(
        dev_login_enabled=True, app_base_url="http://localhost:8000", frontend_origin=DEPLOYED
    )

    with pytest.raises(RuntimeError, match="DEV_LOGIN_ENABLED"):
        check_dev_login_is_local(settings)


def test_the_error_does_not_print_the_url() -> None:
    settings = Settings(dev_login_enabled=True, app_base_url=DEPLOYED, frontend_origin=DEPLOYED)

    with pytest.raises(RuntimeError) as error:
        check_dev_login_is_local(settings)

    assert DEPLOYED not in str(error.value)
