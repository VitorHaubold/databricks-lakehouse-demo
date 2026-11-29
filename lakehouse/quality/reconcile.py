from dataclasses import dataclass


@dataclass(frozen=True)
class ReconResult:
    check_name: str
    legacy_value: int
    lakehouse_value: int

    @property
    def matches(self) -> bool:
        return self.legacy_value == self.lakehouse_value
