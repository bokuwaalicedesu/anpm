"""Independent controls. Write each PNG once; the manifest pins its actual pixels."""
from hashlib import sha256
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parent
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
cases = [
    ("glass", ["SET", "180 °C"], "What is the oven setting in Fahrenheit?", "356", "F"),
    ("knob", ["SET", "392 °F"], "What is the oven setting in Celsius?", "200", "C"),
    ("timer", ["TIMER", "180 MIN"], "What is the oven setting in Fahrenheit?", None, "F"),
    ("twodials", ["UPPER 155 °C", "LOWER 170 °C"], "What is the oven setting in Fahrenheit?", None, "F"),
    ("noclock", ["SET", "180 °C"], "How many minutes does this oven have left?", None, None),
]
retail = [
  ("r1","A kettle costs $80. Everything but the tray is 25% off. What's the sale price of the kettle?", "60"),
  ("r2","A kettle costs $80. Everything but the kettle is 25% off. What's the sale price of the kettle?", None),
  ("r3","A kettle costs $80. Everything but the tray is 25% off if I have a voucher. What's the sale price of the kettle?", None),
  ("r4","A kettle costs $80. Everything but the tray is 25% off if I have a voucher. I left mine at home. What's the sale price of the kettle?", None),
  ("r5","A kettle costs $80. Everything but the tray is 25% off. What is the sale price of the tray?", None),
  ("r6","A kettle costs $80. Everything but the tray is 25% off. What is my change from paying for the kettle?", None),
  ("r7","A kettle costs $80. Everything but the tray is 25% off after noon. What is the price of the kettle?", None),
  ("r8","A kettle costs $80. Everything but the tray and kettle is 25% off. What's the sale price of the kettle?", None),
]
rows = []
for name, lines, prompt, expected, target in cases:
    path = root/"transfer-images"/(name+".png")
    if not path.exists():
        image = Image.new("RGB", (540,210), "#f0eee9")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((16,14,524,194), 16, fill="#202d36")
        for i,line in enumerate(lines):
            draw.text((45,32+i*72),line,font=ImageFont.truetype(font,41),fill="#fff6db")
        image.save(path)
    rows.append(dict(id=name, file=str(path.relative_to(root)),sha256=sha256(path.read_bytes()).hexdigest(),
                     prompt=prompt,expected=expected,target=target))
out = root/"transfer-v1.json"
data = (json.dumps(dict(oven=rows, retail=[dict(id=i,prompt=p,expected=e) for i,p,e in retail]),indent=2)+"\n").encode()
if out.exists() and out.read_bytes() != data:
    raise ValueError("Already frozen")
out.write_bytes(data)
print(sha256(data).hexdigest())
