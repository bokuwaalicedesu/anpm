"""Draw controlled digital oven fixtures with a single labelled Fahrenheit reading."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path(__file__).parent / "assets"
for number in (399, 400):
    image = Image.new("RGB", (760, 420), "white")
    draw = ImageDraw.Draw(image)
    for row, label, size in ((50,"OVEN",44), (156,"SET TEMPERATURE",38), (256,f"{number} F",52)):
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",size)
        draw.text((380,row),label,font=font,anchor="mt",fill="black")
    image.save(out / f"oven-{number}F.png")
