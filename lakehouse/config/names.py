from dataclasses import dataclass

from lakehouse.config.constants import ENVIRONMENTS, LAYERS, SCHEMA_NAME

KINDS = ("source", "conformed", "mart")
# A table id names the table through the parameter that holds its namespace: `silver.t`,
# `conformed.t` and `ops.t` are shared by the domain; `bronze.<job>.t` and `gold.<job>.t` belong
# to one job.
_DOMAIN_LAYERS = {"silver": "silver", "conformed": "gold", "ops": "ops"}
_JOB_LAYERS = ("bronze", "gold")
# The bundle-template form of the environment and the domain (see `bundle_namespaces`).
_BUNDLE = {"env": "${var.env}", "domain": "${var.domain}"}


def _name(label: str, value: str) -> str:
    if not SCHEMA_NAME.fullmatch(value or ""):
        raise ValueError(f"Invalid {label} {value!r}: use lowercase letters, digits and _")
    return value


def catalog(env: str, layer: str) -> str:
    """The catalog of a layer in an environment: `<env>_<layer>`."""
    if env not in ENVIRONMENTS:
        raise ValueError(f"Unknown environment {env!r}; expected one of {ENVIRONMENTS}")
    if layer not in LAYERS:
        raise ValueError(f"Unknown layer {layer!r}; expected one of {LAYERS}")
    return f"{env}_{layer}"


def _namespaces(env: str, domain: str, job: str, kind: str) -> dict[str, str]:
    """The one builder: `env` and `domain` are plain names or the bundle placeholders."""
    if kind not in KINDS:
        raise ValueError(f"Unknown kind {kind!r}; expected one of {KINDS}")
    layers = {layer: f"{env}_{layer}" for layer in LAYERS}
    silver, conformed = f"{layers['silver']}.{domain}", f"{layers['gold']}.{domain}"
    ops = f"{layers['ops']}.{domain}"
    if kind == "source":
        return {
            "bronze": f"{layers['bronze']}.{job}",
            "silver": silver,
            "ops": ops,
            "landing": f"/Volumes/{layers['bronze']}/{job}/landing",
        }
    spaces = {"silver": silver, "conformed": conformed}
    if kind == "mart":
        spaces["gold"] = f"{layers['gold']}.{job}"
    return {**spaces, "ops": ops}


def namespaces(env: str, domain: str, job: str, kind: str) -> dict[str, str]:
    """The `<catalog>.<schema>` namespaces (and the landing volume path) a job of `kind` gets as
    parameters: `source` gets bronze, silver, ops and landing; `conformed` silver, conformed and
    ops; `mart` silver, conformed, gold and ops."""
    catalog(env, "ops")
    return _namespaces(env, _name("domain", domain), _name("job", job), kind)


def kind_parameters(kind: str) -> tuple[str, ...]:
    """The names of the job parameters a job of `kind` gets (the keys of `namespaces`)."""
    return tuple(_namespaces("env", "domain", "job", kind))


def table_id(parameter: str, job: str, table: str) -> str:
    """The id of `table` named through `parameter` in job `job`: `silver.t`, `conformed.t` and
    `ops.t`, or `bronze.<job>.t` and `gold.<job>.t`. `ValueError` for another parameter."""
    if parameter in _DOMAIN_LAYERS:
        return f"{parameter}.{_name('table', table)}"
    if parameter in _JOB_LAYERS:
        return f"{parameter}.{_name('job', job)}.{_name('table', table)}"
    raise ValueError(f"{parameter!r} does not name a table namespace")


def bundle_namespaces(job: str, kind: str) -> dict[str, str]:
    """`namespaces` with `${var.env}` and `${var.domain}` in place of the environment and domain,
    for the generated bundle files."""
    return _namespaces(_BUNDLE["env"], _BUNDLE["domain"], _name("job", job), kind)


def _resolve(env: str, domain: str, table_id: str) -> str:
    layer, *rest = table_id.split(".")
    if layer in _DOMAIN_LAYERS and len(rest) == 1:
        schema, (table,) = domain, rest
        layer = _DOMAIN_LAYERS[layer]
    elif layer in _JOB_LAYERS and len(rest) == len(("job", "table")):
        schema, table = _name("schema", rest[0]), rest[1]
    else:
        raise ValueError(
            f"Invalid table id {table_id!r}: use silver.t, conformed.t, ops.t, "
            "bronze.<job>.t or gold.<job>.t"
        )
    return f"{env}_{layer}.{schema}.{_name('table', table)}"


def resolve(env: str, domain: str, table_id: str) -> str:
    """The full name of a table id: `silver.t` and `conformed.t` and `ops.t` in the domain's
    schemas, `bronze.<job>.t` and `gold.<job>.t` in the job's schema. `ValueError` otherwise."""
    catalog(env, "ops")
    return _resolve(env, _name("domain", domain), table_id)


def bundle_resolve(table_id: str) -> str:
    """`resolve` with `${var.env}` and `${var.domain}` in place of the environment and domain,
    for the generated bundle files."""
    return _resolve(_BUNDLE["env"], _BUNDLE["domain"], table_id)


@dataclass(frozen=True)
class Names:
    """One namespace, `<catalog>.<schema>`, and the tables and volumes inside it."""

    namespace: str

    def table(self, name: str) -> str:
        return f"{self.namespace}.{_name('table', name)}"

    def volume(self, name: str) -> str:
        catalog_name, schema = self.namespace.split(".")
        return f"/Volumes/{catalog_name}/{schema}/{_name('volume', name)}"

    def checkpoint(self, stream: str) -> str:
        return f"{self.volume('checkpoints')}/{stream}"


def ops_names(env: str, domain: str) -> Names:
    """The `ops.<domain>` namespace of `env`: run bookkeeping, quality results and the graph."""
    return Names(f"{catalog(env, 'ops')}.{_name('domain', domain)}")
