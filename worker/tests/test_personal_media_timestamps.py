"""Real source timestamps survive frame capping; no sampling-index reconstruction."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.pipeline_orchestrator import split_media


def test_real_pts_survive_uniform_cap_and_missing_timestamp_is_not_invented(tmp_path, monkeypatch):
    monkeypatch.setenv('VISION_MAX_FRAMES', '60')
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        target = Path(command[-1]); target.parent.mkdir(parents=True, exist_ok=True)
        for index in range(100):
            target.with_name(f'frame_{index+1:05d}.jpg').write_bytes(b'jpeg')
        lines = '\n'.join(f'[Parsed_showinfo] n: {index} pts: {index} pts_time:{index * .713}' for index in range(100) if index != 0)
        return SimpleNamespace(returncode=0, stderr=lines)
    monkeypatch.setattr('core.pipeline_orchestrator.subprocess.run', run)
    _, frames = split_media('synthetic.webm', str(tmp_path), extract_audio=False, personal_body=True)
    timestamps = json.loads((tmp_path / 'frame_timestamps_ms.json').read_text())
    assert len(frames) == 60
    assert 'frame_00001.jpg' not in timestamps
    assert timestamps['frame_00100.jpg'] == round(99 * .713 * 1000)
    assert 'select=' in commands[0][commands[0].index('-vf') + 1]
    assert '-fps_mode' in commands[0]


def test_source_timestamps_with_real_ffmpeg(tmp_path):
    import shutil
    import subprocess
    import pytest
    if not shutil.which('ffmpeg'):
        pytest.skip('Local FFmpeg required')
    video = tmp_path / 'sample.mkv'
    subprocess.run(['ffmpeg', '-nostdin', '-y', '-f', 'lavfi', '-i', 'color=size=1280x720:rate=10:duration=6',
                    '-vf', "setpts=PTS+0.03/TB", '-c:v', 'ffv1', str(video)], capture_output=True, check=True)
    _, frames = split_media(str(video), str(tmp_path / 'output'), extract_audio=False, personal_body=True)
    timestamps = json.loads((tmp_path / 'output' / 'frame_timestamps_ms.json').read_text())
    assert len(timestamps) == len(frames) and len(frames) >= 10
    values = list(timestamps.values())
    assert all(b > a for a, b in zip(values, values[1:]))
    assert all(Path(frame).stat().st_size < 65536 for frame in frames)


def test_source_resolution_change_is_not_hidden_by_transport_resize(tmp_path, monkeypatch):
    def run(command, **kwargs):
        target = Path(command[-1]); target.parent.mkdir(parents=True, exist_ok=True)
        for index in range(2):
            target.with_name(f'frame_{index+1:05d}.jpg').write_bytes(b'jpeg')
        return SimpleNamespace(returncode=0, stderr='n:0 pts_time:0 s:1280x720\nn:1 pts_time:1 s:1920x1080')
    monkeypatch.setattr('core.pipeline_orchestrator.subprocess.run', run)
    split_media('synthetic.webm', str(tmp_path), extract_audio=False, personal_body=True)
    assert json.loads((tmp_path / 'frame_timestamps_ms.json').read_text()) == {}
