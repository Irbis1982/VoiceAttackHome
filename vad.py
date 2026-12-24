# vad.py - VAD всегда чувствительный
import numpy as np


class VADFilter:
    FRAME_SIZE = 512
    SAMPLE_RATE = 16000
    
    def __init__(self, threshold=0.45, sample_rate=SAMPLE_RATE):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._buffer = np.array([], dtype=np.float32)
        self._energy_threshold = 0.001  # Всегда низкий
    
    def set_threshold(self, threshold):
        # Игнорируем динамическое переключение
        pass
    
    def reset(self):
        self._buffer = np.array([], dtype=np.float32)
    
    def process(self, audio_chunk):
        if audio_chunk.dtype == np.int16:
            audio_float = audio_chunk.astype(np.float32) / 32768.0
        else:
            audio_float = audio_chunk.astype(np.float32)
        
        self._buffer = np.concatenate([self._buffer, audio_float])
        
        speech_detected = False
        while len(self._buffer) >= self.FRAME_SIZE:
            frame = self._buffer[:self.FRAME_SIZE]
            self._buffer = self._buffer[self.FRAME_SIZE:]
            
            energy = np.sqrt(np.mean(frame ** 2))
            
            if energy > self._energy_threshold:
                speech_detected = True
        
        return speech_detected
    
    def is_loaded(self):
        return True