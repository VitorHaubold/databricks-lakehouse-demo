from dataclasses import dataclass

from lakehouse.config.constants import ENVIRONMENTS, SCHEMA_NAME


def catalog_for(env: str, domain: str) -> str:
    """The catalog of `env` in `domain`: `<env>_<domain>`. Both are required."""
    if env not in ENVIRONMENTS:
        raise ValueError(f"Unknown environment {env!r}; expected one of {ENVIRONMENTS}")
    if not SCHEMA_NAME.fullmatch(domain or ""):
        raise ValueError(f"Invalid domain {domain!r}: use lowercase letters, digits and _")
    return f"{env}_{domain}"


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
        if not SCHEMA_NAME.fullmatch(schema):
            raise ValueError(f"Invalid schema {schema!r}: use lowercase letters, digits and _")
        return schema
