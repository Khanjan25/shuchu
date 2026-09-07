"""Render the Shuchu attention-ring mark as a multi-resolution Windows icon."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

root=Path(__file__).resolve().parents[1]/'focus_timer'/'ui'
size=512
image=Image.new('RGBA',(size,size))
draw=ImageDraw.Draw(image)
draw.rounded_rectangle((12,12,500,500),radius=116,fill='#111d35')
glow=Image.new('RGBA',image.size)
g=ImageDraw.Draw(glow)
g.ellipse((100,65,400,365),fill=(103,123,255,110))
image=Image.alpha_composite(image,glow.filter(ImageFilter.GaussianBlur(65)))
draw=ImageDraw.Draw(image)
draw.arc((103,103,409,409),-70,245,fill='#90a4ff',width=27)
draw.arc((133,133,379,379),110,290,fill='#536ce8',width=8)
draw.ellipse((220,220,292,292),fill='#f4f5ff')
draw.ellipse((355,86,400,131),fill='#b6c2ff')
mask=Image.new('L',image.size);ImageDraw.Draw(mask).rounded_rectangle((12,12,500,500),radius=116,fill=255)
image.putalpha(mask)
image.save(root/'shuchu.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
image.save(root/'shuchu.png')
