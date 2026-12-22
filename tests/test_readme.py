"""The guide's example must work, and its links and names must be right."""
import json
import pathlib
import re

from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import parse_yaml
import pytest
from pytest_homeassistant.common import async_mock_service

from .frames import BAT_A, CHARGER_1, battery_totals, finished, status
from .test_integration import Charger, entry, port  # noqa: F401

ROOT = pathlib.Path(__file__).parents[1]
README = (ROOT / "README.md").read_text()


@pytest.mark.usefixtures("socket_enabled")
async def test_example_automation(hass, entry, port):  # noqa: F811
    example = re.search(r"```yaml\n(.*?)```", README, re.S)[1].replace("_1234_", "_0001_")
    sent = async_mock_service(hass, "notify", "mobile_app_your_phone")
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1))
    assert await async_setup_component(hass, "automation", {"automation": parse_yaml(example)})
    await hass.async_block_till_done()
    await a.send(hass, battery_totals(BAT_A), status(CHARGER_1, BAT_A))
    assert not sent
    await a.send(hass, finished(CHARGER_1, BAT_A, 3.8, steady=900, fading=1470))
    assert [s.data["message"] for s in sent] == ["10.0 Ah BA5600T 3456 is done: 3.8 Ah in 40 minutes."]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(sent) == 1  # a restart is not a charge


def test_links_lead_somewhere():
    for doc in ("README.md", "passthrough/README.md", "mosquitto/README.md"):
        path = ROOT / doc
        for link in re.findall(r"\]\(([^)\s]+)\)", path.read_text()):
            if link.startswith("http"):
                continue
            file, _, anchor = link.partition("#")
            target = path.parent / file if file else path
            assert target.exists(), (doc, link)
            if anchor:
                titles = re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                assert anchor in [re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles], (doc, link)


def test_names_in_the_guide_exist():
    text = json.loads((ROOT / "custom_components/ego_charger/translations/en.json").read_text())
    names = [e["name"] for kind in text["entity"].values() for e in kind.values()]
    for n in ("Charge complete at", "Time remaining", "Battery on charger", "Highest cell voltage", "Charges completed",
              "Charge received", "Equivalent full cycles", "Battery Level (Last Known)", "Activity", "Last report"):
        assert n in names and n in README
    step = text["config"]["step"]
    assert step["user"]["title"] in README and step["direct"]["data"]["id_prefix"] in README
    for label in step["user"]["menu_options"].values():
        assert label.split(" (")[0] in README
