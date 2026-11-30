from pipeline_parts import PACKAGES, SOURCES


def test_every_source_has_the_volume_of_its_source_system():
    """NAMING.md: the landing volume of a source is `landing.<source_system>`, its folder name."""
    for package in PACKAGES:
        folder = package.__name__.rsplit(".", 1)[-1]
        for name in getattr(package, "SOURCES", {}):
            assert SOURCES[name].volume == folder, name
