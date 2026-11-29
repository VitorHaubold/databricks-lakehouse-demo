from dataclasses import dataclass

from lakehouse.config.constants import ENVIRONMENTS, SCHEMAS


def catalog_for(env: str) -> str:
    if env not in ENVIRONMENTS:
        raise ValueError(f"Unknown environment {env!r}; expected one of {ENVIRONMENTS}")
    return f"{env}_supply_chain"


@dataclass(frozen=True)
class Names:
    catalog: str

    def schema(self, schema: str) -> str:
        return f"{self.catalog}.{self._checked(schema)}"

    def table(self, schema: str, name: str) -> str:
        return f"{self.schema(schema)}.{name}"

    def volume(self, schema: str, volume: str) -> str:
        return f"/Volumes/{self.catalog}/{self._checked(schema)}/{volume}"

    def checkpoint(self, stream: str) -> str:
        return f"{self.volume('ops', 'checkpoints')}/{stream}"

    @staticmethod
    def _checked(schema: str) -> str:
        if schema not in SCHEMAS:
            raise ValueError(f"Unknown schema {schema!r}; expected one of {SCHEMAS}")
        return schema
