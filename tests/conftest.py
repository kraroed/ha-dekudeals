"""Test-only package stubs for modules that do not need a live HA instance."""

from datetime import datetime, timezone
from pathlib import Path
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
CUSTOM_COMPONENTS = ModuleType("custom_components")
CUSTOM_COMPONENTS.__path__ = [str(ROOT / "custom_components")]
DEKUDEALS = ModuleType("custom_components.dekudeals")
DEKUDEALS.__path__ = [str(ROOT / "custom_components" / "dekudeals")]
sys.modules.setdefault("custom_components", CUSTOM_COMPONENTS)
sys.modules.setdefault("custom_components.dekudeals", DEKUDEALS)

homeassistant = ModuleType("homeassistant")
homeassistant.__path__ = []
core = ModuleType("homeassistant.core")
core.HomeAssistant = type("HomeAssistant", (), {})
helpers = ModuleType("homeassistant.helpers")
helpers.__path__ = []
storage = ModuleType("homeassistant.helpers.storage")
storage.Store = type("Store", (), {})
util = ModuleType("homeassistant.util")
util.__path__ = []
dt = ModuleType("homeassistant.util.dt")
dt.utcnow = lambda: datetime.now(timezone.utc)
sys.modules.setdefault("homeassistant", homeassistant)
sys.modules.setdefault("homeassistant.core", core)

components = ModuleType("homeassistant.components")
components.__path__ = []
http = ModuleType("homeassistant.components.http")
http.HomeAssistantView = type("HomeAssistantView", (), {})
components_http_helpers = ModuleType("homeassistant.helpers.aiohttp_client")
components_http_helpers.async_get_clientsession = lambda hass: None
sys.modules.setdefault("homeassistant.components", components)
sys.modules.setdefault("homeassistant.components.http", http)
sys.modules.setdefault("homeassistant.helpers.aiohttp_client", components_http_helpers)
sys.modules.setdefault("homeassistant.helpers", helpers)
sys.modules.setdefault("homeassistant.helpers.storage", storage)

update_coordinator = ModuleType("homeassistant.helpers.update_coordinator")


class DataUpdateCoordinator:
    """Minimal generic base for testing coordinator fetch logic without HA."""

    def __class_getitem__(cls, item):
        return cls


class UpdateFailed(Exception):
    """Stub matching Home Assistant's coordinator update exception."""


update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
update_coordinator.UpdateFailed = UpdateFailed
sys.modules.setdefault(
    "homeassistant.helpers.update_coordinator", update_coordinator
)
sys.modules.setdefault("homeassistant.util", util)
sys.modules.setdefault("homeassistant.util.dt", dt)

# Lightweight sensor-platform stubs for focused entity-property tests.
sensor_component = ModuleType("homeassistant.components.sensor")


class SensorEntity:
    """Minimal sensor base for testing entity properties."""


class SensorEntityDescription:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class SensorStateClass:
    MEASUREMENT = "measurement"


sensor_component.SensorEntity = SensorEntity
sensor_component.SensorEntityDescription = SensorEntityDescription
sensor_component.SensorStateClass = SensorStateClass
sys.modules.setdefault("homeassistant.components.sensor", sensor_component)
core.callback = lambda func: func

device_registry = ModuleType("homeassistant.helpers.device_registry")
device_registry.DeviceInfo = dict
dispatcher = ModuleType("homeassistant.helpers.dispatcher")
dispatcher.async_dispatcher_connect = lambda *args, **kwargs: None
sys.modules.setdefault("homeassistant.helpers.device_registry", device_registry)
sys.modules.setdefault("homeassistant.helpers.dispatcher", dispatcher)

class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


update_coordinator.CoordinatorEntity = CoordinatorEntity
dt.now = lambda: datetime.now(timezone.utc)
