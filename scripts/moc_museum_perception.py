"""Experimental right-arrow reader for printed museum tab specifications."""
from dataclasses import replace
import re

from moc_grounded_vision import read_ocr_word_rows


def right_arrow(pixels):
    """Require a horizontal shaft and two wings on the right of the ink box."""
    if not pixels:
        return False
    x0, x1 = min(x for x,y in pixels), max(x for x,y in pixels)
    y0, y1 = min(y for x,y in pixels), max(y for x,y in pixels)
    width, height = x1-x0+1, y1-y0+1
    if not (8 <= width <= 60 and 5 <= height <= width):
        return False
    rows = [[x-x0 for x, py in pixels if py == y] for y in range(y0, y1+1)]
    shaft = max(range(height), key=lambda i: len(rows[i]))
    if not 0.28 <= shaft/(height-1) <= 0.72 or len(rows[shaft])/width < 0.80:
        return False
    # The arrow tip projects past the top and bottom of its head.
    for edge in (rows[0], rows[-1]):
        if min(edge) < width*0.35 or max(edge) >= width*0.94:
            return False
    for i, row in enumerate(rows):
        if not row or (abs(i-shaft) > height*0.22 and min(row) < width*0.35):
            return False
    return True


def spatial_ocr(image, picture, diagnostics):
    """The OCR words and original PNG supply all serving data. Only note delimiters are changed."""
    rows = read_ocr_word_rows(image)
    seen_header = False
    output = []
    for line, words in rows:
        if not seen_header:
            seen_header = line.text.casefold() == "interaction notes"
            output.append(line)
            continue
        tab = [i for i,w in enumerate(words) if w.text.casefold() == "tab"]
        if len(tab) != 1 or tab[0] == 0:
            raise ValueError("Missing a unique tab label in the interaction notes")
        i = tab[0]
        j = next((k for k in range(i+1,len(words)) if re.search(r"\w", words[k].text)),None)
        if j is None:
            raise ValueError("Missing panel heading")
        # Crop the space between 'tab' and its heading using word boxes from the PNG.
        left, right = words[i].right+1, words[j].left-1
        if not 0 < right-left <= 90:
            raise ValueError("Unresolved tab-to-panel spacing")
        points = {(x,y) for y in range(max(line.top-2,0),min(line.bottom+2,picture.height()))
                  for x in range(max(0,left),min(picture.width(),right)) if sum(picture.get(x,y)[:3]) < 410}
        recognized = right_arrow(points)
        diagnostics.append({"ocr_delimiter":" ".join(w.text for w in words[i+1:j]),
                            "ink_pixels":len(points),"right_arrow":recognized})
        if not recognized:
            raise ValueError("No right-pointing arrow in the tab-to-panel gap")
        text = " ".join([w.text for w in words[:i+1]] + ["→"] + [w.text for w in words[j:]])
        output.append(replace(line,text=text))
    return output
