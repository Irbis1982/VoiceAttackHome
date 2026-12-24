import sounddevice as sd
import numpy as np
import time

# Получаем индекс дефолтного устройства вывода
default_output_idx = sd.default.device[1]  # [0] = input, [1] = output

print("Устройства вывода:")
for i, d in enumerate(sd.query_devices()):
    if d['max_output_channels'] > 0:
        is_default = " <-- DEFAULT" if i == default_output_idx else ""
        print(f"  [{i}] {d['name']} (каналов: {d['max_output_channels']}, частота: {d['default_samplerate']}){is_default}")

print(f"\nДефолтное устройство вывода: [{default_output_idx}] {sd.query_devices(default_output_idx)['name']}")

print("\nИграю тестовый тон 440 Гц, 2 секунды...")
sr = 22050
t = np.linspace(0, 2, int(sr*2), False)
tone = (np.sin(t*2*np.pi*440) * 0.3).astype(np.float32)

try:
    sd.play(tone, sr)
    time.sleep(2.5)
    sd.stop()
    print("✅ Тон должен был проиграться. Слышно?")
except Exception as e:
    print(f"❌ Ошибка воспроизведения: {e}")