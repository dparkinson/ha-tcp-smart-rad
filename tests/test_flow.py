from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD

from custom_components.tcp_smart_rad.api import AuthenticationError
from custom_components.tcp_smart_rad.config_flow import TcpConfigFlow


async def test_user_flow_success():
    flow = TcpConfigFlow()
    flow._validate = AsyncMock(return_value=("uid", {"radiator": {}}))
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = Mock()
    flow.async_create_entry = Mock(return_value={"type": "create_entry"})
    result = await flow.async_step_user({CONF_EMAIL: " email ", CONF_PASSWORD: "password"})
    assert result["type"] == "create_entry"
    assert flow.async_create_entry.call_args.kwargs["data"][CONF_EMAIL] == "email"
    flow.async_set_unique_id.assert_awaited_once_with("uid")


async def test_login_rejected_shows_form():
    flow = TcpConfigFlow()
    flow._validate = AsyncMock(side_effect=AuthenticationError("Rejected"))
    flow.async_show_form = Mock(return_value={"type": "form"})
    await flow.async_step_user({CONF_EMAIL: "email", CONF_PASSWORD: "password"})
    assert flow.async_show_form.call_args.kwargs["errors"] == {"base": "invalid_auth"}


async def test_reauth_refuses_different_account():
    flow = TcpConfigFlow()
    flow._get_reauth_entry = Mock(return_value=SimpleNamespace(unique_id="original", data={CONF_EMAIL: "email"}))
    flow._validate = AsyncMock(return_value=("different", {}))
    flow.async_show_form = Mock(return_value={"type": "form"})
    await flow.async_step_reauth_confirm({CONF_EMAIL: "other", CONF_PASSWORD: "password"})
    assert flow.async_show_form.call_args.kwargs["errors"] == {"base": "wrong_account"}
