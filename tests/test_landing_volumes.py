from pipeline_parts import M5_SOURCES, SOURCES


def test_every_source_has_a_volume_from_naming():
    assert {source.volume for source in SOURCES.values()} == {"m5", "open_meteo"}
    assert all(SOURCES[name].volume == "m5" for name in M5_SOURCES)
