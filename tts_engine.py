"""TTS-движки: Silero / Piper / XTTS (выделено из main.py)."""
import os
import queue
import random
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from app_paths import BASE_DIR, DATA_DIR
from tts_text import _split_text_for_tts, normalize_for_tts


# ============================================================
# TTS МЕНЕДЖЕР (Silero)
# ============================================================
class TTSManager(threading.Thread):
    AVAILABLE_VOICES = {
        "kseniya": "Ксения (женский, чёткий)", "baya": "Бая (женский, тёплый)",
        "xenia": "Ксения-2 (женский, спокойный)", "aidar": "Айдар (мужской)",
        "eugene": "Евгений (мужской, низкий)", "random": "🎲 Случайный голос",
    }
    SAMPLE_RATE = 48000

    ENGINES = ("silero", "piper", "xtts")
    XTTS_MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"

    def __init__(self, initial_voice="kseniya", engine="silero", piper_model="",
                 xtts_speaker=""):
        super().__init__()
        self.q = queue.Queue()
        self.daemon = True
        self._model = None
        self._piper_voice = None
        self._xtts = None
        self._xtts_speaker_path = None
        self._current_voice = initial_voice
        self._engine = engine if engine in self.ENGINES else "silero"
        self._piper_model = piper_model or ""
        self._xtts_speaker = xtts_speaker or ""
        self._started_event = threading.Event()
        self._finished_event = threading.Event()
        self._interrupted = False
        self.start()

    def is_speaking(self):
        return self._started_event.is_set() and not self._finished_event.is_set()

    def stop_speaking(self):
        """Немедленно прервать текущую речь: остановить звук, сбросить очередь."""
        self._interrupted = True
        try:
            sd.stop()
        except Exception:
            pass
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self._started_event.set()
        self._finished_event.set()

    def _is_loaded(self):
        return self._model is not None or self._piper_voice is not None or self._xtts is not None

    def set_engine(self, engine, piper_model=None, xtts_speaker=None):
        """Переключить TTS-движок (silero|piper|xtts). Загрузка — лениво, в потоке озвучки."""
        if engine not in self.ENGINES:
            return False
        if piper_model is not None:
            self._piper_model = piper_model or ""
        if xtts_speaker is not None:
            self._xtts_speaker = xtts_speaker or ""
        if engine == self._engine and self._is_loaded():
            return True
        self._engine = engine
        self._model = None
        self._piper_voice = None
        self._xtts = None
        self._xtts_speaker_path = None
        print(f"TTS-движок переключён на {engine} (загрузится при следующей фразе)")
        return True

    def get_engine(self):
        return self._engine

    def _resolve_piper_model(self):
        candidates = []
        if self._piper_model:
            raw = str(self._piper_model).strip()
            p = Path(os.path.expandvars(os.path.expanduser(raw)))
            if not p.is_absolute():
                p = BASE_DIR / p
            candidates.append(p)
        piper_dir = BASE_DIR / "piper"
        if piper_dir.is_dir():
            candidates.extend(sorted(piper_dir.glob("*.onnx")))
        for p in candidates:
            if p.is_file():
                return p
        return None

    def _load_piper(self):
        try:
            try:
                from piper_tts import PiperVoice
            except ImportError:
                from piper import PiperVoice  # имя до версии 2.0
        except ImportError:
            print("Piper не найден. Установка: pip install piper-tts")
            return False
        model_path = self._resolve_piper_model()
        if model_path is None:
            print("Не найден голос Piper (.onnx). Положите голос в папку piper/ рядом с main.py "
                  "или укажите путь в настройках (tts_piper_model).")
            return False
        config_path = Path(str(model_path) + ".json")
        if not config_path.is_file():
            alt = model_path.with_suffix(".onnx.json")
            config_path = alt if alt.is_file() else config_path
        try:
            print(f"Загружаю Piper: {model_path.name}...")
            try:
                self._piper_voice = PiperVoice.load(
                    str(model_path),
                    config_path=str(config_path) if config_path.is_file() else None)
            except TypeError:
                self._piper_voice = PiperVoice.load(str(model_path))
            print(f"Piper загружен (голос: {model_path.stem})")
            return True
        except Exception as e:
            print(f"Ошибка загрузки Piper: {e}")
            self._piper_voice = None
            return False

    def _synth_piper_chunk(self, text):
        """Синтез одного куска Piper в (float32 np.ndarray, sample_rate).

        Поддерживает оба API: новый piper-tts/piper_tts (synthesize(text)
        возвращает чанки с audio_float_array) и старый (synthesize(text, wav)).
        """
        voice = self._piper_voice
        # Новый API
        try:
            result = voice.synthesize(text)
        except TypeError:
            result = None
        if result is not None:
            parts = []
            sample_rate = voice.config.sample_rate
            for chunk in result:
                arr = getattr(chunk, "audio_float_array", None)
                if arr is None:
                    arr = getattr(chunk, "audio", None)
                if arr is not None:
                    parts.append(np.asarray(arr, dtype=np.float32).flatten())
                    sample_rate = getattr(chunk, "sample_rate", sample_rate) or sample_rate
            if parts:
                return np.concatenate(parts), sample_rate
        # Старый API: запись в wav
        import io
        import wave as wavemod
        buf = io.BytesIO()
        with wavemod.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(voice.config.sample_rate)
            voice.synthesize(text, wf)
        buf.seek(0)
        with wavemod.open(buf, "rb") as rf:
            frames = rf.readframes(rf.getnframes())
            sample_rate = rf.getframerate()
        audio_np = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        return audio_np, sample_rate

    def _resolve_xtts_speaker(self):
        """Путь к образцу голоса для клонирования XTTS."""
        candidates = []
        if self._xtts_speaker:
            p = Path(os.path.expandvars(os.path.expanduser(str(self._xtts_speaker).strip())))
            if not p.is_absolute():
                p = BASE_DIR / p
            candidates.append(p)
        candidates.append(DATA_DIR / "tts_voices" / "default.wav")
        candidates.append(BASE_DIR / "voice_sample.wav")
        for p in candidates:
            if p.is_file():
                return p
        return None

    def _load_xtts(self):
        """Загрузить XTTS-v2 (Coqui). Модель (~2 ГБ) скачивается при первом запуске.
        GPU (CUDA) сильно ускоряет синтез; на CPU работает, но заметно медленнее."""
        try:
            from TTS.api import TTS as CoquiTTS
        except Exception as e:
            print(f"Пакет Coqui TTS не найден (pip install coqui-tts): {e}")
            return False
        speaker = self._resolve_xtts_speaker()
        if speaker is None:
            print("Не найден образец голоса для XTTS (.wav, 3-10 сек чистой речи). "
                  "Укажите файл в Настройках -> Голос или положите в "
                  f"{DATA_DIR / 'tts_voices' / 'default.wav'}")
            return False
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"Загружаю XTTS ({device})... первый запуск качает модель (~2 ГБ)")
            model = CoquiTTS(self.XTTS_MODEL)
            try:
                model = model.to(device)
            except Exception:
                pass
            self._xtts = model
            self._xtts_speaker_path = str(speaker)
            self._patch_xtts_audio_loader()
            print(f"XTTS загружен, образец голоса: {speaker.name}")
            return True
        except Exception as e:
            print(f"Ошибка загрузки XTTS: {e}")
            self._xtts = None
            return False

    @staticmethod
    def _patch_xtts_audio_loader():
        """Замена загрузки образца в XTTS: torchaudio.load в новых версиях
        требует FFmpeg shared (torchcodec), которого может не быть.
        Читаем образец через soundfile + librosa-resample — без FFmpeg."""
        try:
            import librosa
            import soundfile as sf
            import torch as _torch
            import TTS.tts.models.xtts as xtts_mod

            def _load_audio(audiopath, sampling_rate):
                audio, sr = sf.read(str(audiopath), dtype="float32")
                audio = np.asarray(audio, dtype=np.float32)
                if audio.ndim > 1:
                    audio = audio.mean(axis=1)
                if sr != sampling_rate:
                    audio = librosa.resample(audio, orig_sr=sr, target_sr=sampling_rate)
                tensor = _torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
                tensor.clip_(-1, 1)
                return tensor

            xtts_mod.load_audio = _load_audio
            return True
        except Exception as e:
            print(f"Не удалось подменить загрузку аудио XTTS (работаем через torchaudio): {e}")
            return False

    def _synth_xtts_chunk(self, text):
        """Синтез одного куска XTTS с клонированием голоса образца."""
        wav = self._xtts.tts(text=text, speaker_wav=self._xtts_speaker_path, language="ru")
        audio_np = np.asarray(wav, dtype=np.float32).flatten()
        sample_rate = 24000
        try:
            sample_rate = int(self._xtts.synthesizer.output_sample_rate)
        except Exception:
            pass
        return audio_np, sample_rate

    def _load_model(self):
        """Загрузить активный движок с откатом по цепочке xtts -> piper -> silero."""
        chains = {"xtts": ("xtts", "piper", "silero"),
                  "piper": ("piper", "silero"),
                  "silero": ("silero",)}
        for engine in chains.get(self._engine, ("silero",)):
            try:
                if engine == "xtts":
                    ok = self._load_xtts()
                elif engine == "piper":
                    ok = self._load_piper()
                else:
                    ok = self._load_silero()
            except Exception as e:
                print(f"TTS-движок {engine} упал с ошибкой: {e}")
                ok = False
            if ok:
                self._engine = engine
                return True
            print(f"TTS-движок {engine} недоступен, пробую следующий...")
        return False

    def _load_silero(self):
        if self._model is not None:
            return True
        try:
            import torch
            try:
                torch.set_num_threads(2)
                torch.set_num_interop_threads(1)
            except Exception:
                pass
            print("⏳ Загружаю модель Silero TTS (первый раз 1-2 минуты)...")
            model, _ = torch.hub.load(
                repo_or_dir="snakers4/silero-models", model="silero_tts",
                language="ru", speaker="v3_1_ru", trust_repo=True)
            self._model = model
            print(f"✅ Silero TTS загружен. Активный голос: {self._current_voice}")
            return True
        except Exception as e:
            print(f"❌ Ошибка загрузки Silero: {e}")
            return False

    def set_voice(self, voice_name):
        if voice_name in self.AVAILABLE_VOICES:
            self._current_voice = voice_name
            return True
        return False

    def get_current_voice(self):
        return self._current_voice

    def run(self):
        self._load_model()
        while True:
            try:
                text = self.q.get(timeout=1.0)
            except queue.Empty:
                continue
            if text is None:
                break
            if not self._is_loaded():
                if not self._load_model():
                    continue
            try:
                self._started_event.clear()
                self._finished_event.clear()
                self._interrupted = False
                voice = self._current_voice
                if voice == "random":
                    voices = [v for v in self.AVAILABLE_VOICES if v != "random"]
                    voice = random.choice(voices)
                text = normalize_for_tts(text)
                chunks = _split_text_for_tts(text, max_len=900)
                self._started_event.set()
                print(f"🔊 TTS НАЧИНАЕТ ГОВОРИТЬ ({len(chunks)} частей, движок {self._engine})")
                for chunk in chunks:
                    if self._interrupted:
                        break
                    if self._engine == "xtts" and self._xtts is not None:
                        audio_np, sample_rate = self._synth_xtts_chunk(chunk)
                    elif self._engine == "piper" and self._piper_voice is not None:
                        audio_np, sample_rate = self._synth_piper_chunk(chunk)
                    else:
                        audio_tensor = self._model.apply_tts(
                            text=chunk, speaker=voice, sample_rate=self.SAMPLE_RATE)
                        audio_np = audio_tensor.numpy().astype(np.float32)
                        sample_rate = self.SAMPLE_RATE
                    sd.play(audio_np, sample_rate, blocking=True)
                    if self._interrupted:
                        break
                    time.sleep(0.15)
                if self._interrupted:
                    print("🔇 TTS прервана пользователем")
                    time.sleep(0.1)
                else:
                    time.sleep(0.2)
                self._finished_event.set()
                print(f"🔊 TTS ЗАКОНЧИЛА ГОВОРИТЬ")
            except Exception as e:
                print(f"❌ TTS ошибка: {e}")
                self._started_event.set()
                self._finished_event.set()

    def say(self, text):
        if text is not None:
            self._interrupted = False
            self._started_event.clear()
            self._finished_event.clear()
        self.q.put(text)

    def wait_until_done(self, timeout=180):
        started = self._started_event.wait(timeout=10.0)
        if not started:
            print("⚠️ TTS не начала говорить за 10 секунд, продолжаем")
            return
        finished = self._finished_event.wait(timeout=timeout)
        if not finished:
            print("⚠️ TTS не закончила говорить вовремя")
        time.sleep(0.25)


