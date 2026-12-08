import io

import numpy as np
import pytest
import soundfile as sf
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from headbop.main import AudioClip, create_app, is_canonical_wav, normalize_audio


@pytest.fixture
def long_audio():
    sr = 22050
    t = np.arange(30 * sr) / sr
    samples = np.concatenate([.3*np.sin(2*np.pi*440*t), .3*np.sin(2*np.pi*880*t)])
    data = io.BytesIO()
    sf.write(data, samples, sr, format='WAV')
    return data.getvalue()


def test_real_ffmpeg_selects_second_half_and_rejects_outside_source(tmp_path, long_audio):
    target = tmp_path / 'audio.wav'
    normalize_audio(long_audio, target, AudioClip(start=30, duration=30))
    data, sr = sf.read(target)
    assert len(data)/sr == pytest.approx(30, abs=.01)
    peak = np.argmax(abs(np.fft.rfft(data[:sr])))
    assert peak == 880
    with pytest.raises(HTTPException) as exc:
        normalize_audio(long_audio, target, AudioClip(start=59, duration=30))
    assert exc.value.detail['code'] == 'audio_clip_invalid'
    assert not (tmp_path / 'upload.audio').exists()
    with pytest.raises(ValueError, match='até 30 segundos'):
        normalize_audio(long_audio, target)


@pytest.mark.parametrize('start,duration', [(-1,30),(0,31),(0,0),(float('nan'),5),(0,float('inf')),(86401,1)])
def test_clip_rejects_invalid_bounds(start,duration):
    with pytest.raises(ValueError):
        AudioClip(start=start,duration=duration)


def test_upload_clip_validation_before_native_processing(tmp_path, monkeypatch, long_audio):
    monkeypatch.setenv('HEADBOP_ENV','development')
    monkeypatch.delenv('HEADBOP_PUBLIC_ORIGIN',raising=False)
    monkeypatch.delenv('SUPABASE_DB_URL',raising=False)
    app=create_app(tmp_path/'data')
    image=io.BytesIO()
    Image.new('RGB',(64,64),'green').save(image,format='PNG')
    files={'image':('image.png',image.getvalue(),'image/png'),'audio':('minute.wav',long_audio,'audio/wav')}
    with TestClient(app) as client:
        client.headers['Origin']='http://testserver'
        session=client.post('/api/auth/guest').json()
        client.headers['X-CSRF-Token']=session['csrf']
        for data in [{'audio_start':'0'}, {'audio_duration':'30'}, {'audio_start':'-1','audio_duration':'30'}, {'audio_start':'nan','audio_duration':'30'}, {'audio_start':'0','audio_duration':'31'}]:
            response=client.post('/api/projects',data=data,files=files)
            assert response.status_code==422, response.text
            assert not app.state.store.active
        response=client.post('/api/projects',data={'audio_start':'30','audio_duration':'5'},files=files)
        assert response.status_code==201, response.text
        assert response.json()['duration']==pytest.approx(5,abs=.01)
        pid=response.json()['id']
        assert sf.info(app.state.store.path(pid)/'audio.wav').duration==pytest.approx(5,abs=.01)
        assert not (app.state.store.path(pid)/'upload.audio').exists()


def test_full_queue_uses_backend_access_for_offer(tmp_path, monkeypatch):
    from headbop.settings import Settings
    monkeypatch.setenv('HEADBOP_ENV','development')
    monkeypatch.setenv('HEADBOP_COMMERCE','1')
    monkeypatch.delenv('HEADBOP_PUBLIC_ORIGIN',raising=False)
    monkeypatch.delenv('SUPABASE_DB_URL',raising=False)
    app=create_app(tmp_path/'data')
    with TestClient(app) as client:
        client.headers['Origin']='http://testserver'
        session=client.post('/api/auth/guest').json()
        client.headers['X-CSRF-Token']=session['csrf']
        pid,_=app.state.store.create(session['user']['id'])
        app.state.store.write({'id':pid,'settings':Settings(bpm=120).model_dump(),'render':{'status':'idle'}})
        app.state.store.building.discard(pid)
        app.state.store.active.update({'busy1','busy2','busy3','busy4'})
        try:
            result=client.post(f'/api/projects/{pid}/render?premium=true')
            assert result.status_code==429
            assert result.json()['code']=='queue_full'
            assert result.json()['params']['premium'] is False
            assert client.get('/api/access').json()['remaining']==2
        finally:
            app.state.store.active.clear()


def test_canonical_pcm_bypasses_ffmpeg_and_preserves_samples(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    sf.write(buffer, np.zeros(22050), 22050, format="WAV", subtype="PCM_16")
    wav = buffer.getvalue()
    assert is_canonical_wav(wav)
    target = tmp_path / "audio.wav"

    def no_ffmpeg(*args, **kwargs):
        raise AssertionError("Canonical WAV must not invoke FFmpeg")

    monkeypatch.setattr("headbop.main.subprocess.run", no_ffmpeg)
    normalize_audio(wav, target)
    assert target.read_bytes() == wav
    assert sf.info(target).duration == 1
    for malformed in (
        wav[:-2],
        wav + b"extra!",
        wav[:22] + b"\x02\x00" + wav[24:],
        wav[:36] + b"JUNK" + wav[40:],
    ):
        assert not is_canonical_wav(malformed)


@pytest.mark.parametrize("duration", [0.4, 30.1])
def test_canonical_pcm_rejects_out_of_bounds_duration(duration):
    buffer = io.BytesIO()
    sf.write(buffer, np.zeros(round(22050 * duration)), 22050, format="WAV", subtype="PCM_16")
    assert not is_canonical_wav(buffer.getvalue())
