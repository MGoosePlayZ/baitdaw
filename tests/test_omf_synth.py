import numpy as np
import pytest

from baitdaw import omf, synth


def make_song():
    s = omf.Song(bpm=140, offset=-25)
    s.waves = [omf.WAVE_PRESETS["Saw"], [255]]
    t = omf.Track(0.02, 0.1, 128, 0.2, [omf.Filter(0, 0, 0), omf.Filter(1, 1, 512), omf.Filter(2, 0, 2000)])
    t.notes = [omf.Note(8, 4, 64, 100), omf.Note(0, 4, 60, 255)]
    s.tracks = [t, omf.Track()]
    return s


def test_header_size():
    assert omf.Song(waves=[], tracks=[]).to_bytes() == b"OMF2" + bytes([120, 0, 0, 0, 0, 0])


def test_roundtrip():
    s = make_song()
    s2 = omf.Song.from_bytes(s.to_bytes())
    assert (s2.bpm, s2.offset, s2.waves) == (140, -25, s.waves)
    assert [(n.start, n.length, n.semitone, n.velocity) for n in s2.tracks[0].notes] == [(0, 4, 60, 255), (8, 4, 64, 100)]
    assert s2.tracks[0].filters == s.tracks[0].filters
    assert s2.tracks[0].sustain == 128
    assert s2.tracks[0].attack == pytest.approx(0.02, rel=1e-3)


def test_bad_files():
    with pytest.raises(omf.OmfError):
        omf.Song.from_bytes(b"RIFF....")
    with pytest.raises(omf.OmfError):
        omf.Song.from_bytes(make_song().to_bytes()[:-3])


def test_sine_table_is_sine():
    tab = synth.harmonic_table([255])
    ref = np.sin(2 * np.pi * np.arange(synth.TABLE) / synth.TABLE)
    assert np.allclose(tab, ref, atol=1e-6)


def test_render_pitch_and_silence():
    s = omf.Song()
    s.tracks[0].notes = [omf.Note(0, 8, 69, 255)]
    y = synth.render(s)
    assert np.abs(y).max() > 0.2
    seg = y[: int(0.2 * synth.SR)]
    freq = np.argmax(np.abs(np.fft.rfft(seg * np.hanning(len(seg))))) * synth.SR / len(seg)
    assert abs(freq - 440) < 8
    s.tracks[0].notes = [omf.Note(0, 0, 69, 255)]  # zero length plays nothing
    assert np.abs(synth.render(s)).max() == 0


def test_invalid_wave_index_is_silent():
    s = omf.Song()
    s.tracks[0].filters = [omf.Filter(0, 9, 0)]
    s.tracks[0].notes = [omf.Note(0, 4, 60, 255)]
    assert np.abs(synth.render(s)).max() == 0


def test_filters_change_output():
    s = make_song()
    full = synth.render(s)
    s.tracks[0].filters = s.tracks[0].filters[:1]
    assert not np.allclose(full[: len(synth.render(s))], synth.render(s)[: len(full)])
    assert np.isfinite(full).all() and np.abs(full).max() <= 1.0


def test_duration_includes_release():
    s = omf.Song()
    s.tracks[0].notes = [omf.Note(0, 4, 60, 255)]
    assert synth.duration(s) == pytest.approx(4 * s.step_seconds() + s.tracks[0].release, rel=1e-2)
