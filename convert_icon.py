from PIL import Image

img = Image.open("VCH.png")
# Сохраняем в нескольких размерах для разных мест Windows
img.save("VCH.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("✅ VCH.ico создан!")