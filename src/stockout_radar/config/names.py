from dataclasses import dataclass

from stockout_radar.config.constants import ENVIRONMENTS, LAYERS, PROJECT


def catalog_for(env: str) -> str:
    if env not in ENVIRONMENTS:
        raise ValueError(f"Unknown environment {env!r}; expected one of {ENVIRONMENTS}")
    return f"{env}_supply_chain"


@dataclass(frozen=True)
class Names:
    catalog: str

    def schema(self, layer: str) -> str:
        return f"{self.catalog}.{self._schema_name(layer)}"

    def table(self, layer: str, name: str) -> str:
        return f"{self.schema(layer)}.{name}"

    def volume(self, layer: str, volume: str) -> str:
        return f"/Volumes/{self.catalog}/{self._schema_name(layer)}/{volume}"

    def checkpoint(self, stream: str) -> str:
        return f"{self.volume('ops', 'checkpoints')}/{stream}"

    @staticmethod
    def _schema_name(layer: str) -> str:
        if layer not in LAYERS:
            raise ValueError(f"Unknown layer {layer!r}; expected one of {LAYERS}")
        return f"{PROJECT}_{layer}"
